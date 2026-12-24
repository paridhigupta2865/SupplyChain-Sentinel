"""
Database initialisation script.
Enables the `vector` (pgvector) extension, creates all ORM tables, and
adds an HNSW cosine index on `document_chunks.embedding` for fast ANN lookup.

Run manually with:
    python -m app.database.init_db
"""

import logging

from sqlalchemy import text

from app.core.logging import configure_logging
from app.database.session import Base, engine
# Import all models so SQLAlchemy registers metadata before create_all()
import app.models  # noqa: F401

logger = logging.getLogger(__name__)


def init_db() -> None:
    configure_logging()
    logger.info("Enabling pgvector extension (if not already enabled)...")
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

    logger.info("Creating database tables from ORM metadata...")
    Base.metadata.create_all(bind=engine)

    # Create HNSW index for fast approximate cosine similarity search.
    # EXPLORE / EXTEND: For datasets > 100k chunks, tune `m` and `ef_construction`.
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding_hnsw
                ON document_chunks
                USING hnsw (embedding vector_cosine_ops)
                WITH (m = 16, ef_construction = 64)
                """
            )
        )
    logger.info("Database initialisation complete.")


if __name__ == "__main__":
    init_db()
