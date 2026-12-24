"""
Provider-agnostic API LLM client (supports OpenAI, Gemini, Anthropic, or 'none').

Production-readiness design:
- Uses `httpx` directly so we don't bloat requirements with 3 separate SDKs.
- Bounded exponential backoff with equal jitter (max 3 total attempts) for
  transient HTTP 429/500/502/503/504, connection errors, and timeouts.
- Respects `Retry-After` header (numeric seconds or HTTP-date) within the
  overall wall-clock request deadline.
- Safely extracts and concatenates all non-thinking text parts from Gemini
  responses instead of assuming `parts[0]["text"]`.
- Never logs API keys, authorization headers, prompts, or document excerpts.
- Retries live strictly inside this client so callers never create duplicate
  database chat messages on retry.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
import random
import time
from typing import Optional

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are SupplyChain Sentinel, an analytical supply-chain risk assistant. "
    "Answer STRICTLY using the provided structured supplier data, ML risk prediction "
    "(clearly labelled as a model prediction), numbered document excerpts [1], [2], etc., "
    "and prior conversation turns for resolving follow-up references (like 'that supplier' or 'it'). "
    "Cite sources inline using [n]. Clearly distinguish verified historical facts from "
    "statistical model predictions. If evidence is insufficient, state that explicitly."
)

MAX_ATTEMPTS = 3
OVERALL_DEADLINE_SECONDS = 90.0
PER_ATTEMPT_TIMEOUT_SECONDS = 45.0
BASE_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 8.0
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
BLOCKED_FINISH_REASONS = {
    "SAFETY",
    "RECITATION",
    "PROHIBITED_CONTENT",
    "BLOCKLIST",
    "SPII",
    "IMAGE_SAFETY",
}


@dataclass
class LLMGenerationResult:
    """Structured result returned to the RAG pipeline for honest user fallbacks."""

    text: Optional[str]
    fallback_reason: Optional[str] = None
    status_code: Optional[int] = None
    finish_reason: Optional[str] = None
    attempts: int = 0
    truncated: bool = False


def _format_history_messages(history: Optional[list[dict]], gemini_roles: bool = False) -> list[dict]:
    """Convert stored chat history into provider-specific turn objects."""
    if not history:
        return []
    formatted = []
    for msg in history[-10:]:
        role = msg.get("role", "user")
        content = (msg.get("content") or "").strip()
        if not content or role not in ("user", "assistant"):
            continue
        if gemini_roles:
            formatted.append(
                {
                    "role": "model" if role == "assistant" else "user",
                    "parts": [{"text": content}],
                }
            )
        else:
            formatted.append({"role": role, "content": content})
    return formatted


def _extract_safe_http_error(resp: httpx.Response) -> dict:
    """Extract only safe error metadata from an HTTP error response (no headers/keys/prompts)."""
    info = {"status_code": resp.status_code}
    try:
        payload = resp.json()
        err = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(err, dict):
            info["error_code"] = err.get("code")
            info["error_status"] = err.get("status")
            msg = err.get("message")
            if isinstance(msg, str):
                info["error_message"] = msg[:240]
        else:
            info["body_keys"] = list(payload.keys()) if isinstance(payload, dict) else type(payload).__name__
    except ValueError:
        info["content_type"] = resp.headers.get("content-type", "")
    return info


def _parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    """Parse HTTP Retry-After header (seconds or IMF-fixdate)."""
    if not header_value:
        return None
    raw = header_value.strip()
    if not raw:
        return None
    try:
        seconds = float(raw)
        return max(0.0, seconds) if seconds >= 0 else None
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, delta)
    except (TypeError, ValueError):
        return None


def _compute_backoff_delay(
    attempt: int,
    retry_after: Optional[float],
    remaining_seconds: float,
) -> Optional[float]:
    """
    Compute wait time before the next retry attempt.
    Returns `None` if waiting would consume the remaining request deadline.
    """
    min_attempt_headroom = 1.0
    if retry_after is not None:
        if retry_after >= remaining_seconds - min_attempt_headroom:
            return None
        return retry_after

    exp_cap = min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)))
    # Equal jitter spreads concurrent retries while guaranteeing a nonzero backoff
    delay = exp_cap * (0.5 + 0.5 * random.random())
    if delay >= remaining_seconds - min_attempt_headroom:
        return None
    return delay


def _parse_gemini_response(data: dict, status_code: int) -> LLMGenerationResult:
    """Safely extract and join all non-thinking text parts from a Gemini response."""
    if not isinstance(data, dict):
        logger.warning(
            "Gemini unexpected JSON root type=%s (status=%d); falling back to retrieval_only.",
            type(data).__name__, status_code,
        )
        return LLMGenerationResult(text=None, fallback_reason="parse_error", status_code=status_code)

    prompt_feedback = data.get("promptFeedback")
    block_reason = prompt_feedback.get("blockReason") if isinstance(prompt_feedback, dict) else None
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        logger.warning(
            "Gemini returned no candidates (status=%d, blockReason=%s, top_keys=%s); "
            "falling back to retrieval_only.",
            status_code, block_reason, list(data.keys()),
        )
        reason = "blocked" if block_reason else "empty_candidates"
        return LLMGenerationResult(text=None, fallback_reason=reason, status_code=status_code)

    cand0 = candidates[0] if isinstance(candidates[0], dict) else {}
    finish_reason = cand0.get("finishReason")
    content_obj = cand0.get("content") if isinstance(cand0.get("content"), dict) else {}
    parts = content_obj.get("parts") if isinstance(content_obj.get("parts"), list) else []

    part_meta = [
        {
            "keys": sorted(p.keys()) if isinstance(p, dict) else [type(p).__name__],
            "has_thought": bool(p.get("thought")) if isinstance(p, dict) else False,
            "text_len": len(p.get("text", "")) if isinstance(p, dict) and isinstance(p.get("text"), str) else None,
        }
        for p in parts
    ]
    logger.info(
        "Gemini candidate[0] diagnostics: num_candidates=%d finishReason=%s blockReason=%s "
        "num_parts=%d part_meta=%s usage_keys=%s",
        len(candidates),
        finish_reason,
        block_reason,
        len(parts),
        part_meta,
        list(data.get("usageMetadata", {}).keys()) if isinstance(data.get("usageMetadata"), dict) else [],
    )

    if block_reason or finish_reason in BLOCKED_FINISH_REASONS:
        logger.warning(
            "Gemini response blocked (finishReason=%s, blockReason=%s); falling back to retrieval_only.",
            finish_reason, block_reason,
        )
        return LLMGenerationResult(
            text=None,
            fallback_reason="blocked",
            status_code=status_code,
            finish_reason=finish_reason,
        )

    # Concatenate ALL non-thinking text parts instead of assuming parts[0] holds the answer
    non_thought_texts = [
        p["text"]
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)
    ]
    combined = "".join(non_thought_texts).strip()

    if not combined:
        reason = (
            "incomplete_response"
            if finish_reason and finish_reason != "STOP"
            else "empty_response"
        )
        logger.warning(
            "Gemini produced no usable non-thinking text (reason=%s, finishReason=%s, part_meta=%s); "
            "falling back to retrieval_only.",
            reason, finish_reason, part_meta,
        )
        return LLMGenerationResult(
            text=None,
            fallback_reason=reason,
            status_code=status_code,
            finish_reason=finish_reason,
        )

    if finish_reason == "MAX_TOKENS":
        logger.warning("Gemini response truncated by MAX_TOKENS (text_chars=%d).", len(combined))
        note = "\n\n*(Note: This response was cut short because it reached the model output token limit.)*"
        return LLMGenerationResult(
            text=f"{combined}{note}",
            status_code=status_code,
            finish_reason=finish_reason,
            truncated=True,
        )

    return LLMGenerationResult(
        text=combined,
        status_code=status_code,
        finish_reason=finish_reason,
    )


def _parse_openai_response(data: dict, status_code: int) -> LLMGenerationResult:
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices:
        return LLMGenerationResult(text=None, fallback_reason="empty_candidates", status_code=status_code)
    finish_reason = choices[0].get("finish_reason") if isinstance(choices[0], dict) else None
    content = (
        choices[0].get("message", {}).get("content", "")
        if isinstance(choices[0], dict) and isinstance(choices[0].get("message"), dict)
        else ""
    )
    text = content.strip() if isinstance(content, str) else ""
    logger.info(
        "LLM provider=openai status=%d finish_reason=%s text_chars=%d",
        status_code, finish_reason, len(text),
    )
    if not text:
        return LLMGenerationResult(text=None, fallback_reason="empty_response", status_code=status_code, finish_reason=finish_reason)
    if finish_reason == "length":
        text = f"{text}\n\n*(Note: This response was cut short because it reached the model output token limit.)*"
        return LLMGenerationResult(text=text, status_code=status_code, finish_reason=finish_reason, truncated=True)
    return LLMGenerationResult(text=text, status_code=status_code, finish_reason=finish_reason)


def _parse_anthropic_response(data: dict, status_code: int) -> LLMGenerationResult:
    content_blocks = data.get("content") if isinstance(data, dict) else None
    if not isinstance(content_blocks, list) or not content_blocks:
        return LLMGenerationResult(text=None, fallback_reason="empty_candidates", status_code=status_code)
    stop_reason = data.get("stop_reason")
    text = "".join(
        b["text"]
        for b in content_blocks
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
    ).strip()
    logger.info(
        "LLM provider=anthropic status=%d stop_reason=%s text_chars=%d",
        status_code, stop_reason, len(text),
    )
    if not text:
        return LLMGenerationResult(text=None, fallback_reason="empty_response", status_code=status_code, finish_reason=stop_reason)
    if stop_reason == "max_tokens":
        text = f"{text}\n\n*(Note: This response was cut short because it reached the model output token limit.)*"
        return LLMGenerationResult(text=text, status_code=status_code, finish_reason=stop_reason, truncated=True)
    return LLMGenerationResult(text=text, status_code=status_code, finish_reason=stop_reason)


def _post_with_retries(
    *,
    provider: str,
    model: str,
    url: str,
    headers: dict,
    payload: dict,
    parser,
    max_attempts: int = MAX_ATTEMPTS,
    deadline_seconds: float = OVERALL_DEADLINE_SECONDS,
    per_attempt_timeout: float = PER_ATTEMPT_TIMEOUT_SECONDS,
) -> LLMGenerationResult:
    """Execute HTTP POST with bounded exponential backoff + jitter and an overall deadline."""
    deadline = time.monotonic() + deadline_seconds
    last_reason = "http_error"
    last_status: Optional[int] = None

    for attempt in range(1, max_attempts + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0.1:
            logger.warning(
                "LLM request deadline exhausted before attempt %d/%d provider=%s model=%s; falling back to retrieval_only.",
                attempt, max_attempts, provider, model,
            )
            return LLMGenerationResult(text=None, fallback_reason="timeout", status_code=last_status, attempts=attempt - 1)

        attempt_timeout = min(per_attempt_timeout, max(1.0, remaining))
        try:
            with httpx.Client(timeout=attempt_timeout) as client:
                resp = client.post(url, headers=headers, json=payload)

            last_status = resp.status_code
            logger.info(
                "LLM HTTP response provider=%s model=%s attempt=%d/%d status=%d",
                provider, model, attempt, max_attempts, resp.status_code,
            )

            if resp.status_code in RETRYABLE_STATUS_CODES:
                last_reason = "rate_limited" if resp.status_code == 429 else "service_unavailable"
                retry_after = _parse_retry_after(resp.headers.get("retry-after"))
                safe_err = _extract_safe_http_error(resp)
                if attempt < max_attempts:
                    wait_s = _compute_backoff_delay(attempt, retry_after, deadline - time.monotonic())
                    if wait_s is not None:
                        logger.warning(
                            "LLM transient HTTP error provider=%s attempt=%d/%d detail=%s retry_after=%s; retrying in %.2fs.",
                            provider, attempt, max_attempts, safe_err, retry_after, wait_s,
                        )
                        time.sleep(wait_s)
                        continue
                    logger.warning(
                        "LLM retry skipped (insufficient deadline budget) provider=%s attempt=%d/%d detail=%s retry_after=%s.",
                        provider, attempt, max_attempts, safe_err, retry_after,
                    )
                    return LLMGenerationResult(text=None, fallback_reason=last_reason, status_code=last_status, attempts=attempt)

                logger.warning(
                    "LLM retries exhausted provider=%s attempts=%d/%d detail=%s; falling back to retrieval_only.",
                    provider, attempt, max_attempts, safe_err,
                )
                return LLMGenerationResult(text=None, fallback_reason=last_reason, status_code=last_status, attempts=attempt)

            if resp.status_code >= 400:
                safe_err = _extract_safe_http_error(resp)
                logger.warning(
                    "LLM non-retryable HTTP error provider=%s attempt=%d/%d detail=%s; falling back to retrieval_only.",
                    provider, attempt, max_attempts, safe_err,
                )
                return LLMGenerationResult(text=None, fallback_reason="http_error", status_code=last_status, attempts=attempt)

            try:
                data = resp.json()
            except ValueError as exc:
                logger.warning(
                    "LLM JSON decode failed provider=%s status=%d exc=%s; falling back to retrieval_only.",
                    provider, resp.status_code, type(exc).__name__,
                )
                return LLMGenerationResult(text=None, fallback_reason="parse_error", status_code=resp.status_code, attempts=attempt)

            parsed = parser(data, resp.status_code)
            parsed.attempts = attempt
            return parsed

        except httpx.TimeoutException as exc:
            last_reason = "timeout"
            if attempt < max_attempts:
                wait_s = _compute_backoff_delay(attempt, None, deadline - time.monotonic())
                if wait_s is not None:
                    logger.warning(
                        "LLM TimeoutException provider=%s attempt=%d/%d type=%s; retrying in %.2fs.",
                        provider, attempt, max_attempts, type(exc).__name__, wait_s,
                    )
                    time.sleep(wait_s)
                    continue
            logger.warning(
                "LLM TimeoutException exhausted provider=%s attempts=%d/%d type=%s; falling back to retrieval_only.",
                provider, attempt, max_attempts, type(exc).__name__,
            )
            return LLMGenerationResult(text=None, fallback_reason="timeout", status_code=last_status, attempts=attempt)

        except httpx.RequestError as exc:
            last_reason = "connection_error"
            if attempt < max_attempts:
                wait_s = _compute_backoff_delay(attempt, None, deadline - time.monotonic())
                if wait_s is not None:
                    logger.warning(
                        "LLM connection error provider=%s attempt=%d/%d type=%s; retrying in %.2fs.",
                        provider, attempt, max_attempts, type(exc).__name__, wait_s,
                    )
                    time.sleep(wait_s)
                    continue
            logger.warning(
                "LLM connection error exhausted provider=%s attempts=%d/%d type=%s; falling back to retrieval_only.",
                provider, attempt, max_attempts, type(exc).__name__,
            )
            return LLMGenerationResult(text=None, fallback_reason="connection_error", status_code=last_status, attempts=attempt)

        except (KeyError, IndexError, TypeError) as exc:
            logger.warning(
                "LLM response parsing failed provider=%s attempt=%d/%d type=%s; falling back to retrieval_only.",
                provider, attempt, max_attempts, type(exc).__name__,
            )
            return LLMGenerationResult(text=None, fallback_reason="parse_error", status_code=last_status, attempts=attempt)

        except Exception as exc:
            logger.warning(
                "LLM unexpected error provider=%s attempt=%d/%d type=%s; falling back to retrieval_only.",
                provider, attempt, max_attempts, type(exc).__name__,
            )
            return LLMGenerationResult(text=None, fallback_reason="unexpected_error", status_code=last_status, attempts=attempt)

    return LLMGenerationResult(text=None, fallback_reason=last_reason, status_code=last_status, attempts=max_attempts)


def generate_grounded_result(prompt: str, history: Optional[list[dict]] = None) -> LLMGenerationResult:
    """Call the configured LLM provider with bounded retries and return structured diagnostics."""
    settings = get_settings()
    provider = settings.LLM_PROVIDER.lower().strip()
    api_key = settings.LLM_API_KEY.strip()
    history_count = len(history) if history else 0

    if provider == "none":
        logger.info("LLM skipped: LLM_PROVIDER='none'; triggering retrieval_only fallback.")
        return LLMGenerationResult(text=None, fallback_reason="not_configured", attempts=0)
    if not api_key:
        logger.warning(
            "LLM skipped: LLM_API_KEY is empty for provider='%s'; triggering retrieval_only fallback.",
            provider,
        )
        return LLMGenerationResult(text=None, fallback_reason="not_configured", attempts=0)

    if provider == "openai":
        model = settings.LLM_MODEL or "gpt-4o-mini"
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages.extend(_format_history_messages(history, gemini_roles=False))
        messages.append({"role": "user", "content": prompt})
        logger.info(
            "Calling LLM provider=openai model=%s history_turns=%d prompt_chars=%d",
            model, history_count, len(prompt),
        )
        return _post_with_retries(
            provider=provider,
            model=model,
            url="https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            payload={"model": model, "temperature": 0.2, "messages": messages},
            parser=_parse_openai_response,
        )

    if provider == "gemini":
        model = settings.LLM_MODEL or "gemini-2.0-flash"
        # Gemini expects alternating turns with roles "user" and "model"
        contents = _format_history_messages(history, gemini_roles=True)
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        logger.info(
            "Calling LLM provider=gemini model=%s history_turns=%d content_roles=%s prompt_chars=%d",
            model, history_count, [c["role"] for c in contents], len(prompt),
        )
        return _post_with_retries(
            provider=provider,
            model=model,
            url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": api_key},
            payload={
                "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.2},
            },
            parser=_parse_gemini_response,
        )

    if provider == "anthropic":
        model = settings.LLM_MODEL or "claude-3-5-haiku-latest"
        messages = _format_history_messages(history, gemini_roles=False)
        messages.append({"role": "user", "content": prompt})
        logger.info(
            "Calling LLM provider=anthropic model=%s history_turns=%d prompt_chars=%d",
            model, history_count, len(prompt),
        )
        return _post_with_retries(
            provider=provider,
            model=model,
            url="https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            payload={
                "model": model,
                "max_tokens": 700,
                "system": SYSTEM_PROMPT,
                "messages": messages,
            },
            parser=_parse_anthropic_response,
        )

    logger.warning("Unsupported LLM_PROVIDER='%s'; falling back to retrieval_only.", provider)
    return LLMGenerationResult(text=None, fallback_reason="unsupported_provider", attempts=0)


def generate_grounded_answer(prompt: str, history: Optional[list[dict]] = None) -> Optional[str]:
    """Backward-compatible wrapper returning only the generated text or None."""
    return generate_grounded_result(prompt, history=history).text
