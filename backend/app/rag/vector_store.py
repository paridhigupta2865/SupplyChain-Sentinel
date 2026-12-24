"""
Hybrid retrieval over PostgreSQL pgvector (semantic cosine distance + keyword boost).

Why hybrid scoring?
- Pure vector search excels at semantic paraphrases ("shipping bottleneck" ~ "port delay").
- Pure keyword matching excels at exact supplier names/codes ("SUP-001", "Shenzhen").
- Blending 0.80 * cosine_similarity + 0.20 * keyword_overlap gives markedly
  better precision on supply-chain queries without extra infrastructure.

EXPLORE / EXTEND:
- Replace the Python keyword overlap bonus with PostgreSQL `tsvector` /
  `ts_rank` for large document corpora (> 50k chunks).
"""

import re
from typing import List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.disruption import Document, DocumentChunk
from app.rag.embeddings import embedding_service


def _keyword_score(query: str, text: str) -> float:
    stop = {"the", "and", "for", "with", "what", "why",
            "how", "are", "is", "this", "that", "from"}
    tokens = {t for t in re.findall(
        r"[a-z0-9\-]+", query.lower()) if len(t) > 2 and t not in stop}
    if not tokens:
        return 0.0
    lowered = text.lower()
    hits = sum(1 for tok in tokens if tok in lowered)
    return hits / len(tokens)


def hybrid_search(db: Session, query: str, *, user_id: int, top_k: int = 5) -> List[dict]:
    query_vec = embedding_service.embed_query(query)
    candidate_limit = max(top_k * 3, 15)

    # pgvector cosine_distance ranges [0, 2]; similarity = 1 - distance
    distance_expr = DocumentChunk.embedding.cosine_distance(query_vec)
    stmt = (
        select(DocumentChunk, Document, distance_expr.label("distance"))
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            Document.status == "indexed",
            (Document.uploaded_by == user_id) |
            (Document.uploaded_by.is_(None))
        )
        .order_by(distance_expr)
        .limit(candidate_limit)
    )
    rows = db.execute(stmt).all()

    scored = []
    for chunk, doc, distance in rows:
        semantic_sim = max(0.0, 1.0 - float(distance))
        kw_sim = _keyword_score(query, f"{doc.title} {chunk.content}")
        blended = 0.80 * semantic_sim + 0.20 * kw_sim
        scored.append(
            {
                "document_id": doc.id,
                "document_title": doc.title,
                "source_name": doc.source_name,
                "chunk_index": chunk.chunk_index,
                "similarity_score": round(blended, 4),
                "excerpt": chunk.content,
            }
        )

    scored.sort(key=lambda r: r["similarity_score"], reverse=True)
    return scored[:top_k]
