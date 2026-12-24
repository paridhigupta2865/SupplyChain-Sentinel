"""
SQLAlchemy 2.0 database engine, connection pool, and session dependency.

Architectural tradeoff:
- We intentionally use synchronous SQLAlchemy + psycopg2 because scikit-learn,
  XGBoost, SHAP, and SentenceTransformers are CPU-bound synchronous libraries.
  FastAPI automatically dispatches synchronous route handlers into a worker
  threadpool, keeping the code far easier to debug than mixing asyncpg with
  sync ML code.
- `pool_pre_ping=True` protects against dropped connections on managed Postgres
  hosts such as Render.
"""

from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

engine = create_engine(
    settings.sqlalchemy_database_url,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    pool_recycle=1800,
    future=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    """Shared SQLAlchemy declarative base for all ORM models."""


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
