"""
Automated tests for RAG generation resilience, retry/backoff, safe Gemini
response parsing, diagnostic log safety, conversational memory, and
no-duplicate message persistence.

All HTTP calls are mocked — zero live API calls or database writes required.
"""

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.api.intelligence import query_rag
from app.rag import llm_client, pipeline
from app.schemas.dashboard import RagQueryRequest


def _make_settings(provider: str = "gemini", model: str = "gemini-3.6-flash", api_key: str = "SECRET-KEY-DO-NOT-LOG"):
    return SimpleNamespace(
        LLM_PROVIDER=provider,
        LLM_MODEL=model,
        LLM_API_KEY=api_key,
    )


def _mock_response(status_code: int = 200, json_body=None, headers=None, text: str = ""):
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    # Real httpx.Response.headers is case-insensitive (httpx.Headers)
    resp.headers = httpx.Headers(headers or {})
    if json_body is not None:
        resp.json.return_value = json_body
    else:
        resp.json.side_effect = ValueError("No JSON")
    resp.text = text
    return resp


def _gemini_ok_body(parts: list[dict], finish_reason: str = "STOP", prompt_feedback=None):
    body = {
        "candidates": [
            {
                "content": {"role": "model", "parts": parts},
                "finishReason": finish_reason,
            }
        ],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 12},
    }
    if prompt_feedback is not None:
        body["promptFeedback"] = prompt_feedback
    return body


def _patch_httpx_sequence(outcomes: list):
    """Return a context manager patching httpx.Client so consecutive .post() calls return/raise outcomes."""
    calls = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.timeout = kwargs.get("timeout")

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, headers=None, json=None):
            idx = len(calls)
            calls.append({"url": url, "headers": headers, "json": json, "timeout": self.timeout})
            outcome = outcomes[idx]
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

    return patch.object(llm_client.httpx, "Client", FakeClient), calls


# ---------------------------------------------------------------------------
# 1. Gemini response parsing (multi-part, thought filtering, edge cases)
# ---------------------------------------------------------------------------

def test_parse_gemini_concatenates_non_thought_parts_and_skips_thinking():
    data = _gemini_ok_body(
        parts=[
            {"text": "internal chain of thought", "thought": True},
            {"text": "Cooling pump ", "thoughtSignature": "sig-1"},
            {"text": "failed on line 2 [1]."},
        ]
    )
    res = llm_client._parse_gemini_response(data, 200)
    assert res.text == "Cooling pump failed on line 2 [1]."
    assert res.fallback_reason is None
    assert res.finish_reason == "STOP"
    assert res.truncated is False


def test_parse_gemini_empty_candidates_and_blocked():
    empty_res = llm_client._parse_gemini_response({"candidates": []}, 200)
    assert empty_res.text is None
    assert empty_res.fallback_reason == "empty_candidates"

    prompt_blocked = llm_client._parse_gemini_response(
        {"candidates": [], "promptFeedback": {"blockReason": "SAFETY"}}, 200
    )
    assert prompt_blocked.text is None
    assert prompt_blocked.fallback_reason == "blocked"

    finish_blocked = llm_client._parse_gemini_response(
        _gemini_ok_body([{"text": "should not return"}], finish_reason="SAFETY"), 200
    )
    assert finish_blocked.text is None
    assert finish_blocked.fallback_reason == "blocked"
    assert finish_blocked.finish_reason == "SAFETY"

    recitation_blocked = llm_client._parse_gemini_response(
        _gemini_ok_body([{"text": "copied"}], finish_reason="RECITATION"), 200
    )
    assert recitation_blocked.text is None
    assert recitation_blocked.fallback_reason == "blocked"


def test_parse_gemini_thinking_only_and_incomplete_and_max_tokens():
    thinking_only = llm_client._parse_gemini_response(
        _gemini_ok_body([{"text": "hidden reasoning", "thought": True}], finish_reason="STOP"), 200
    )
    assert thinking_only.text is None
    assert thinking_only.fallback_reason == "empty_response"

    incomplete = llm_client._parse_gemini_response(
        _gemini_ok_body([], finish_reason="OTHER"), 200
    )
    assert incomplete.text is None
    assert incomplete.fallback_reason == "incomplete_response"
    assert incomplete.finish_reason == "OTHER"

    truncated = llm_client._parse_gemini_response(
        _gemini_ok_body([{"text": "Partial answer about delay"}], finish_reason="MAX_TOKENS"), 200
    )
    assert truncated.text is not None
    assert truncated.text.startswith("Partial answer about delay")
    assert "cut short" in truncated.text
    assert truncated.truncated is True
    assert truncated.finish_reason == "MAX_TOKENS"

    bad_root = llm_client._parse_gemini_response(["unexpected"], 200)
    assert bad_root.text is None
    assert bad_root.fallback_reason == "parse_error"


# ---------------------------------------------------------------------------
# 2. Successful generation & conversational memory forwarding
# ---------------------------------------------------------------------------

def test_generate_grounded_result_gemini_success_preserves_history():
    ok_resp = _mock_response(200, _gemini_ok_body([{"text": "Verified delay from [1]."}]))
    client_patch, calls = _patch_httpx_sequence([ok_resp])
    history = [
        {"role": "user", "content": "Tell me about Pacific Wafer Corp."},
        {"role": "assistant", "content": "SUP-001 is a high-risk Tier 1 supplier."},
    ]

    with patch.object(llm_client, "get_settings", return_value=_make_settings()), client_patch:
        res = llm_client.generate_grounded_result("Why is that supplier risky?", history=history)

    assert res.text == "Verified delay from [1]."
    assert res.attempts == 1
    assert res.fallback_reason is None
    assert len(calls) == 1
    sent_contents = calls[0]["json"]["contents"]
    assert [c["role"] for c in sent_contents] == ["user", "model", "user"]
    assert calls[0]["headers"]["x-goog-api-key"] == "SECRET-KEY-DO-NOT-LOG"
    assert "generationConfig" in calls[0]["json"]


# ---------------------------------------------------------------------------
# 3. Retries, exponential backoff, jitter, Retry-After & overall deadline
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("status_code", [429, 500, 502, 503, 504])
def test_retries_transient_http_statuses_and_succeeds(status_code):
    outcomes = [
        _mock_response(status_code, {"error": {"code": status_code, "message": "temporary issue"}}),
        _mock_response(200, _gemini_ok_body([{"text": "Recovered answer [1]."}])),
    ]
    client_patch, calls = _patch_httpx_sequence(outcomes)

    with (
        patch.object(llm_client, "get_settings", return_value=_make_settings()),
        patch.object(llm_client.time, "sleep") as mock_sleep,
        client_patch,
    ):
        res = llm_client.generate_grounded_result("Test prompt")

    assert res.text == "Recovered answer [1]."
    assert res.attempts == 2
    assert len(calls) == 2
    assert mock_sleep.call_count == 1
    assert 0.5 <= mock_sleep.call_args[0][0] <= 1.0  # attempt 1 equal jitter on base=1.0


def test_respects_numeric_and_http_date_retry_after():
    assert llm_client._parse_retry_after("3.5") == 3.5
    future_date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=5), usegmt=True)
    parsed_date = llm_client._parse_retry_after(future_date)
    assert parsed_date is not None and 2.0 <= parsed_date <= 7.0
    assert llm_client._parse_retry_after("invalid-value") is None

    outcomes = [
        _mock_response(429, {"error": {"code": 429, "message": "rate limit"}}, headers={"Retry-After": "2"}),
        _mock_response(200, _gemini_ok_body([{"text": "OK after Retry-After"}])),
    ]
    client_patch, _calls = _patch_httpx_sequence(outcomes)

    with (
        patch.object(llm_client, "get_settings", return_value=_make_settings()),
        patch.object(llm_client.time, "sleep") as mock_sleep,
        client_patch,
    ):
        res = llm_client.generate_grounded_result("Test prompt")

    assert res.text == "OK after Retry-After"
    assert res.attempts == 2
    mock_sleep.assert_called_once_with(2.0)


def test_retry_after_exceeding_deadline_stops_without_sleeping():
    outcomes = [
        _mock_response(429, {"error": {"code": 429, "message": "quota"}}, headers={"Retry-After": "120"}),
    ]
    client_patch, calls = _patch_httpx_sequence(outcomes)

    with (
        patch.object(llm_client, "get_settings", return_value=_make_settings()),
        patch.object(llm_client.time, "sleep") as mock_sleep,
        client_patch,
    ):
        res = llm_client.generate_grounded_result("Test prompt")

    assert res.text is None
    assert res.fallback_reason == "rate_limited"
    assert res.attempts == 1
    assert len(calls) == 1
    mock_sleep.assert_not_called()


def test_non_retryable_400_fails_immediately():
    outcomes = [
        _mock_response(400, {"error": {"code": 400, "message": "bad request"}}),
    ]
    client_patch, calls = _patch_httpx_sequence(outcomes)

    with (
        patch.object(llm_client, "get_settings", return_value=_make_settings()),
        patch.object(llm_client.time, "sleep") as mock_sleep,
        client_patch,
    ):
        res = llm_client.generate_grounded_result("Test prompt")

    assert res.text is None
    assert res.fallback_reason == "http_error"
    assert res.status_code == 400
    assert res.attempts == 1
    assert len(calls) == 1
    mock_sleep.assert_not_called()


def test_retries_connection_error_and_timeout_then_exhausts_at_3():
    outcomes = [
        httpx.ConnectError("connection reset"),
        httpx.ReadTimeout("timed out"),
        httpx.ReadTimeout("timed out again"),
    ]
    client_patch, calls = _patch_httpx_sequence(outcomes)

    with (
        patch.object(llm_client, "get_settings", return_value=_make_settings()),
        patch.object(llm_client.time, "sleep") as mock_sleep,
        client_patch,
    ):
        res = llm_client.generate_grounded_result("Test prompt")

    assert res.text is None
    assert res.fallback_reason == "timeout"
    assert res.attempts == 3
    assert len(calls) == 3
    assert mock_sleep.call_count == 2
    assert 0.5 <= mock_sleep.call_args_list[0][0][0] <= 1.0
    assert 1.0 <= mock_sleep.call_args_list[1][0][0] <= 2.0


def test_overall_deadline_stops_before_second_attempt():
    fake_now = [100.0]

    def fake_monotonic():
        return fake_now[0]

    def slow_timeout_post(*args, **kwargs):
        fake_now[0] += 89.5
        raise httpx.ReadTimeout("slow timeout")

    class SlowClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        post = slow_timeout_post

    with (
        patch.object(llm_client.time, "monotonic", side_effect=fake_monotonic),
        patch.object(llm_client.time, "sleep") as mock_sleep,
        patch.object(llm_client.httpx, "Client", SlowClient),
    ):
        res = llm_client._post_with_retries(
            provider="gemini",
            model="gemini-3.6-flash",
            url="https://example.invalid",
            headers={},
            payload={},
            parser=llm_client._parse_gemini_response,
            deadline_seconds=90.0,
        )

    assert res.text is None
    assert res.fallback_reason == "timeout"
    assert res.attempts == 1
    mock_sleep.assert_not_called()


def test_safe_logging_never_exposes_api_key_or_prompt_or_excerpt(caplog):
    secret_key = "AIzaSY-SUPER-SECRET-TOKEN-12345"
    secret_prompt = "CONFIDENTIAL-SUPPLIER-EXCERPT-XYZ"
    outcomes = [
        _mock_response(503, {"error": {"code": 503, "message": "overloaded"}}),
        _mock_response(503, {"error": {"code": 503, "message": "still overloaded"}}),
        _mock_response(503, {"error": {"code": 503, "message": "exhausted"}}),
    ]
    client_patch, _calls = _patch_httpx_sequence(outcomes)

    with (
        caplog.at_level(logging.INFO, logger=llm_client.logger.name),
        patch.object(llm_client, "get_settings", return_value=_make_settings(api_key=secret_key)),
        patch.object(llm_client.time, "sleep"),
        client_patch,
    ):
        res = llm_client.generate_grounded_result(secret_prompt)

    assert res.text is None
    assert res.fallback_reason == "service_unavailable"
    assert res.attempts == 3
    joined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert secret_key not in joined_logs
    assert secret_prompt not in joined_logs
    assert "x-goog-api-key" not in joined_logs
    assert "503" in joined_logs


# ---------------------------------------------------------------------------
# 4. Pipeline fallback explanation, no duplicate DB writes & user isolation
# ---------------------------------------------------------------------------

def test_pipeline_returns_retrieval_only_with_clear_reason_after_exhaustion():
    fake_citations = [
        {
            "document_id": 4,
            "document_title": "Test file",
            "source_name": "test.md",
            "chunk_index": 0,
            "similarity_score": 0.91,
            "excerpt": "Cooling system failure halted line B.",
        }
    ]
    fake_sup_ctx = {
        "supplier_id": 1,
        "code": "SUP-001",
        "name": "Pacific Wafer Corp",
        "region": "APAC",
        "avg_delivery_delay_days": 8.4,
        "lead_time_days": 48.0,
        "historical_disruptions": 5,
        "ml_prediction": None,
        "verified_disruptions": [],
    }
    exhausted = llm_client.LLMGenerationResult(
        text=None, fallback_reason="rate_limited", status_code=429, attempts=3
    )

    with (
        patch.object(pipeline, "_resolve_supplier_context", return_value=fake_sup_ctx),
        patch.object(pipeline, "hybrid_search", return_value=fake_citations),
        patch.object(pipeline, "generate_grounded_result", return_value=exhausted),
    ):
        out = pipeline.answer_rag_query(
            db=MagicMock(),
            question="What caused the cooling system failure?",
            fallback_supplier_id=1,
            history=[{"role": "user", "content": "Pacific Wafer Corp overview"}],
        )

    assert out["generation_mode"] == "retrieval_only"
    assert "rate-limited after multiple retries" in out["answer"]
    assert out["citations"] == fake_citations
    assert out["supplier_context"] == fake_sup_ctx


def test_query_rag_persists_exactly_one_turn_pair_even_after_llm_retries():
    fake_conv = SimpleNamespace(
        id=42,
        user_id=7,
        title="New Chat",
        supplier_id=1,
        updated_at=datetime.now(timezone.utc),
    )
    added_objects = []

    fake_db = MagicMock()
    fake_db.add.side_effect = added_objects.append
    fake_db.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []

    outcomes = [
        _mock_response(503, {"error": {"code": 503, "message": "temp"}}),
        _mock_response(200, _gemini_ok_body([{"text": "Cooling valve fault [1]."}])),
    ]
    client_patch, calls = _patch_httpx_sequence(outcomes)

    with (
        patch("app.api.intelligence._get_user_conversation", return_value=fake_conv),
        patch.object(pipeline, "_resolve_supplier_context", return_value=None),
        patch.object(pipeline, "hybrid_search", return_value=[]),
        patch.object(llm_client, "get_settings", return_value=_make_settings()),
        patch.object(llm_client.time, "sleep"),
        client_patch,
    ):
        resp = query_rag(
            RagQueryRequest(question="What caused the failure?", conversation_id=42),
            db=fake_db,
            current_user=SimpleNamespace(id=7),
        )

    assert len(calls) == 2
    assert resp.generation_mode == "llm_grounded"
    assert resp.answer == "Cooling valve fault [1]."
    roles = [obj.role for obj in added_objects]
    assert roles == ["user", "assistant"]


def test_get_user_conversation_blocks_other_users():
    from app.api.intelligence import _get_user_conversation

    fake_db = MagicMock()
    fake_db.query.return_value.filter.return_value.first.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        _get_user_conversation(fake_db, conversation_id=99, user_id=2)

    assert exc_info.value.status_code == 404
