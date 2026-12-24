"""Top-level API v1 router combining all functional modules."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import auth, dashboard, intelligence, inventory, suppliers
from app.core.config import get_settings
from app.database.session import get_db
from app.ml.inference import risk_model_service
from app.schemas.common import HealthResponse

api_router = APIRouter()


@api_router.get("/health", response_model=HealthResponse, tags=["System"])
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "unreachable"
    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded",
        version=settings.APP_VERSION,
        database=db_status,
        ml_model_loaded=risk_model_service.is_loaded,
        llm_provider=settings.LLM_PROVIDER,
    )


api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(suppliers.router)
api_router.include_router(inventory.router)
api_router.include_router(intelligence.deps_router)
api_router.include_router(intelligence.ml_router)
api_router.include_router(intelligence.disruptions_router)
api_router.include_router(intelligence.rag_router)
