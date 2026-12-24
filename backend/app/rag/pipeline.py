"""
End-to-end RAG orchestration:
1. Background document ingestion (clean -> chunk -> embed -> pgvector store).
2. Evidence-backed query answering that combines:
   - Structured supplier record + latest ML prediction & SHAP factors (if matched)
   - Verified disruption events from PostgreSQL
   - Hybrid-retrieved document chunks from pgvector
"""

import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models.disruption import DisruptionEvent, Document, DocumentChunk
from app.models.supplier import RiskPrediction, Supplier
from app.rag.chunker import chunk_document
from app.rag.cleaner import clean_text
from app.rag.embeddings import embedding_service
from app.rag.llm_client import generate_grounded_result
from app.rag.vector_store import hybrid_search

logger = logging.getLogger(__name__)


def ingest_document_background(document_id: int, raw_text: str) -> None:
    """
    Intended to run inside FastAPI `BackgroundTasks` so document upload returns
    immediately while chunking + embedding run asynchronously.
    """
    db = SessionLocal()
    try:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            return
        doc.status = "processing"
        db.commit()

        cleaned = clean_text(raw_text)
        chunks = chunk_document(
            cleaned,
            metadata={"title": doc.title, "source_type": doc.source_type,
                      "source_name": doc.source_name},
        )
        if not chunks:
            raise ValueError(
                "Document contained no extractable text after cleaning.")

        vectors = embedding_service.embed_texts([c["content"] for c in chunks])
        for c, vec in zip(chunks, vectors):
            db.add(
                DocumentChunk(
                    document_id=doc.id,
                    chunk_index=c["chunk_index"],
                    content=c["content"],
                    token_estimate=c["token_estimate"],
                    metadata_json=c["metadata_json"],
                    embedding=vec,
                )
            )
        doc.chunk_count = len(chunks)
        doc.status = "indexed"
        doc.error_message = None
        db.commit()
        logger.info("Indexed document #%d (%s) into %d chunks.",
                    doc.id, doc.title, len(chunks))
    except Exception as exc:
        logger.exception("Failed to ingest document #%d", document_id)
        db.rollback()
        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc:
            doc.status = "failed"
            doc.error_message = str(exc)
            db.commit()
    finally:
        db.close()


def _resolve_supplier_context(
    db: Session,
    question: str,
    supplier_id: Optional[int],
    fallback_supplier_id: Optional[int] = None,
    history: Optional[list[dict]] = None,
) -> Optional[dict]:
    """
    Resolve which supplier the user is asking about in priority order:
    1. Explicit supplier dropdown selection (`supplier_id`)
    2. Supplier name/code mentioned in the current question
    3. Last discussed supplier remembered on the Conversation (`fallback_supplier_id`)
    4. Most recent supplier mentioned inside prior chat history turns
    """
    supplier = None
    active_suppliers = db.query(Supplier).filter(
        Supplier.is_active.is_(True)).all()

    if supplier_id is not None:
        supplier = db.query(Supplier).filter(
            Supplier.id == supplier_id).first()
    else:
        q_lower = question.lower()
        for candidate in active_suppliers:
            if candidate.code.lower() in q_lower or candidate.name.lower() in q_lower:
                supplier = candidate
                break

        if not supplier and fallback_supplier_id is not None:
            supplier = db.query(Supplier).filter(
                Supplier.id == fallback_supplier_id).first()

        if not supplier and history:
            for prev in reversed(history):
                text = (prev.get("content") or "").lower()
                for candidate in active_suppliers:
                    if candidate.code.lower() in text or candidate.name.lower() in text:
                        supplier = candidate
                        break
                if supplier:
                    break

    if not supplier:
        return None

    latest_pred = (
        db.query(RiskPrediction)
        .filter(RiskPrediction.supplier_id == supplier.id)
        .order_by(RiskPrediction.predicted_at.desc())
        .first()
    )
    events = (
        db.query(DisruptionEvent)
        .filter(DisruptionEvent.supplier_id == supplier.id)
        .order_by(DisruptionEvent.occurred_at.desc())
        .limit(5)
        .all()
    )

    return {
        "supplier_id": supplier.id,
        "code": supplier.code,
        "name": supplier.name,
        "region": supplier.region,
        "country": supplier.country,
        "lead_time_days": supplier.lead_time_days,
        "avg_delivery_delay_days": supplier.avg_delivery_delay_days,
        "on_time_delivery_rate": supplier.on_time_delivery_rate,
        "historical_disruptions": supplier.historical_disruptions,
        "single_source": supplier.single_source,
        "ml_prediction": {
            "is_model_prediction": True,
            "risk_probability": latest_pred.risk_probability,
            "risk_category": latest_pred.risk_category,
            "model_version": latest_pred.model_version,
            "top_factors": latest_pred.top_factors[:5],
        }
        if latest_pred
        else None,
        "verified_disruptions": [
            {
                "title": e.title,
                "severity": e.severity,
                "event_type": e.event_type,
                "occurred_at": e.occurred_at.strftime("%Y-%m-%d"),
                "source_name": e.source_name,
            }
            for e in events
        ],
    }


FALLBACK_MESSAGES = {
    "not_configured": "Configure `LLM_PROVIDER` and `LLM_API_KEY` in `backend/.env` for natural-language synthesis.",
    "unsupported_provider": "The configured `LLM_PROVIDER` is not supported, so only retrieved evidence is shown.",
    "rate_limited": "The AI synthesis service is temporarily rate-limited after multiple retries. Showing retrieved evidence instead — please try again shortly.",
    "service_unavailable": "The AI synthesis service is temporarily unavailable after multiple retries. Showing retrieved evidence instead — please try again shortly.",
    "timeout": "The AI synthesis service timed out before completing a response. Showing retrieved evidence instead — please try again shortly.",
    "connection_error": "Could not reach the AI synthesis service due to a temporary network error. Showing retrieved evidence instead.",
    "blocked": "The AI model withheld a generated answer due to safety or policy filters. Showing retrieved evidence instead.",
    "empty_candidates": "The AI model returned no candidate response. Showing retrieved evidence instead.",
    "empty_response": "The AI model returned an empty response. Showing retrieved evidence instead.",
    "incomplete_response": "The AI model did not complete a usable response. Showing retrieved evidence instead.",
    "parse_error": "The AI model returned an unexpected response format. Showing retrieved evidence instead.",
    "http_error": "The AI synthesis service rejected the request. Showing retrieved evidence instead — check backend logs for safe status diagnostics.",
    "unexpected_error": "An unexpected error occurred during AI synthesis. Showing retrieved evidence instead.",
}


def _build_retrieval_only_summary(
    supplier_ctx: Optional[dict],
    citations: list[dict],
    fallback_reason: Optional[str] = None,
) -> str:
    parts = []
    reason_note = FALLBACK_MESSAGES.get(
        fallback_reason or "not_configured",
        FALLBACK_MESSAGES["unexpected_error"],
    )
    if supplier_ctx:
        parts.append(
            f"**Structured Supplier Record ({supplier_ctx['code']} — {supplier_ctx['name']}):** "
            f"Region: {supplier_ctx['region']}, Avg Delay: {supplier_ctx['avg_delivery_delay_days']} days, "
            f"Lead Time: {supplier_ctx['lead_time_days']} days, "
            f"Historical Disruptions: {supplier_ctx['historical_disruptions']}."
        )
        pred = supplier_ctx.get("ml_prediction")
        if pred:
            factors = ", ".join(
                f"{f['display_name']} ({'+' if f['shap_value'] >= 0 else ''}{f['shap_value']})"
                for f in pred.get("top_factors", [])[:3]
            )
            parts.append(
                f"**ML Model Prediction (statistical estimate):** "
                f"{pred['risk_probability']*100:.1f}% risk ({pred['risk_category'].upper()}). "
                f"Top SHAP drivers: {factors or 'run /explain for details'}."
            )
        events = supplier_ctx.get("verified_disruptions", [])
        if events:
            ev_text = "; ".join(
                f"{e['title']} ({e['occurred_at']}, {e['severity']})" for e in events[:3])
            parts.append(f"**Verified Historical Disruptions:** {ev_text}.")

    if citations:
        parts.append(
            f"**Retrieved Documentary Evidence ({len(citations)} matching excerpt(s)):** "
            f"Top match is [{1}] *{citations[0]['document_title']}* "
            f"(similarity {citations[0]['similarity_score']:.2f}). "
            "Review the cited excerpts below."
        )
    else:
        parts.append(
            "No indexed document excerpts matched this query yet. Upload or ingest supply-chain reports "
            "in Disruption Intelligence to enable semantic evidence retrieval."
        )
    parts.append(f"**Why retrieval-only mode was used:** {reason_note}")
    return "\n\n".join(parts)


def answer_rag_query(
    db: Session,
    question: str,
        *,
    user_id: int,
    supplier_id: Optional[int] = None,
    top_k: int = 5,
    history: Optional[list[dict]] = None,
    fallback_supplier_id: Optional[int] = None,
) -> dict:
    supplier_ctx = _resolve_supplier_context(
        db,
        question,
        supplier_id,
        fallback_supplier_id=fallback_supplier_id,
        history=history,
    )

    # Enrich pgvector query when the user asks a follow-up referencing "that supplier" / "it"
    search_query = question
    if supplier_ctx:
        q_lower = question.lower()
        mentions_supplier = (
            supplier_ctx["name"].lower(
            ) in q_lower or supplier_ctx["code"].lower() in q_lower
        )
        if not mentions_supplier:
            search_query = f"{question} {supplier_ctx['name']} {supplier_ctx['code']}"

    citations = hybrid_search(db, search_query, user_id=user_id, top_k=top_k)

    # Build grounded prompt combining structured DB + ML + documentary excerpts
    prompt_sections = [f"User Question: {question}"]
    if supplier_ctx:
        prompt_sections.append(
            f"\nStructured Supplier & ML Context:\n{supplier_ctx}")
    if citations:
        excerpt_block = "\n\n".join(
            f"[{idx+1}] Title: {c['document_title']} | Source: {c['source_name']} | "
            f"Score: {c['similarity_score']}\n{c['excerpt']}"
            for idx, c in enumerate(citations)
        )
        prompt_sections.append(
            f"\nRetrieved Documentary Excerpts:\n{excerpt_block}")
    else:
        prompt_sections.append(
            "\nRetrieved Documentary Excerpts: None available.")

    llm_result = generate_grounded_result(
        "\n".join(prompt_sections), history=history)
    if llm_result.text:
        logger.info(
            "RAG generation_mode=llm_grounded supplier_resolved=%s citations=%d history_turns=%d "
            "attempts=%d finish_reason=%s truncated=%s answer_chars=%d",
            supplier_ctx["code"] if supplier_ctx else None,
            len(citations),
            len(history) if history else 0,
            llm_result.attempts,
            llm_result.finish_reason,
            llm_result.truncated,
            len(llm_result.text),
        )
        return {
            "question": question,
            "answer": llm_result.text,
            "generation_mode": "llm_grounded",
            "supplier_context": supplier_ctx,
            "citations": citations,
        }

    logger.warning(
        "RAG generation_mode=retrieval_only reason=%s status_code=%s attempts=%d "
        "finish_reason=%s supplier_resolved=%s citations=%d history_turns=%d",
        llm_result.fallback_reason,
        llm_result.status_code,
        llm_result.attempts,
        llm_result.finish_reason,
        supplier_ctx["code"] if supplier_ctx else None,
        len(citations),
        len(history) if history else 0,
    )
    return {
        "question": question,
        "answer": _build_retrieval_only_summary(
            supplier_ctx, citations, fallback_reason=llm_result.fallback_reason
        ),
        "generation_mode": "retrieval_only",
        "supplier_context": supplier_ctx,
        "citations": citations,
    }
