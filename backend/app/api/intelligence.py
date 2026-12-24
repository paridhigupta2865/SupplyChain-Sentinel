"""Dependency graph, ML evaluation metrics, disruption CRUD, and RAG API routers."""

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.cache import app_cache
from app.core.security import get_current_user
from app.database.session import get_db
from app.ml.inference import risk_model_service
from app.models.conversation import ChatMessage, Conversation
from app.models.disruption import DisruptionEvent, Document
from app.models.user import User
from app.rag.cleaner import clean_text, compute_content_hash, extract_text_from_file
from app.rag.pipeline import answer_rag_query, ingest_document_background
from app.rag.vector_store import hybrid_search
from app.schemas.common import MessageResponse
from app.schemas.dashboard import (
    ChatMessageOut,
    ConversationCreate,
    ConversationDetailOut,
    ConversationOut,
    ConversationUpdate,
    DependencyGraphOut,
    DisruptionCreate,
    DisruptionOut,
    DocumentOut,
    ImpactAnalysisOut,
    RagCitation,
    RagQueryRequest,
    RagQueryResponse,
)
from app.services.dependency_service import analyze_supplier_impact, build_dependency_graph

# --- Dependencies Router ---
deps_router = APIRouter(prefix="/dependencies", tags=["Dependencies"])


@deps_router.get("/graph", response_model=DependencyGraphOut)
def get_dependency_graph(db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return build_dependency_graph(db)


@deps_router.get("/impact/{supplier_id}", response_model=ImpactAnalysisOut)
def get_impact_analysis(supplier_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    try:
        return analyze_supplier_impact(db, supplier_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# --- ML Metrics Router ---
ml_router = APIRouter(prefix="/ml", tags=["ML & Explainability"])


@ml_router.get("/metrics")
def get_ml_metrics(_user=Depends(get_current_user)):
    return risk_model_service.get_metrics()


@ml_router.get("/global-importance")
def get_global_importance(_user=Depends(get_current_user)):
    metrics = risk_model_service.get_metrics()
    return {
        "model_version": metrics.get("model_version", "untrained"),
        "selected_model": metrics.get("selected_model", "none"),
        "features": metrics.get("global_shap_importance", []),
    }


# --- Disruptions Router ---
disruptions_router = APIRouter(prefix="/disruptions", tags=["Disruptions"])


@disruptions_router.get("", response_model=List[DisruptionOut])
def list_disruptions(
    severity: Optional[str] = None,
    region: Optional[str] = None,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    q = db.query(DisruptionEvent)
    if severity:
        q = q.filter(DisruptionEvent.severity == severity)
    if region:
        q = q.filter(DisruptionEvent.region == region)
    return [DisruptionOut.model_validate(e) for e in q.order_by(DisruptionEvent.occurred_at.desc()).all()]


@disruptions_router.post("", response_model=DisruptionOut, status_code=status.HTTP_201_CREATED)
def create_disruption(payload: DisruptionCreate, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    ev = DisruptionEvent(**payload.model_dump(), verified=True)
    db.add(ev)
    db.commit()
    db.refresh(ev)
    app_cache.invalidate("dashboard:")
    return DisruptionOut.model_validate(ev)


# --- RAG Router ---
rag_router = APIRouter(prefix="/rag", tags=["RAG Disruption Intelligence"])


@rag_router.get("/documents", response_model=List[DocumentOut])
def list_documents(db: Session = Depends(get_db), _user=Depends(get_current_user)):
    docs = (
        db.query(Document)
        .filter(
            (Document.uploaded_by == _user.id) |
            (Document.uploaded_by.is_(None))
        )
        .order_by(Document.created_at.desc())
        .all()
    )
    return [DocumentOut.model_validate(d) for d in docs]


@rag_router.post("/documents", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    background_tasks: BackgroundTasks,
    title: str = Form(...),
    source_type: str = Form("report"),
    source_name: str = Form("Uploaded Report"),
    raw_text: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    extracted = ""
    if file is not None:
        suffix = "." + \
            file.filename.split(
                ".")[-1].lower() if file.filename and "." in file.filename else ".txt"
        data = await file.read()
        if suffix == ".pdf":
            import tempfile
            from pathlib import Path

            tmp_path = None
            try:
                # Close handle before PdfReader opens it (required on Windows)
                with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                    tmp.write(data)
                    tmp_path = Path(tmp.name)
                extracted = extract_text_from_file(tmp_path)
            finally:
                if tmp_path and tmp_path.exists():
                    tmp_path.unlink()
        else:
            extracted = clean_text(data.decode("utf-8", errors="ignore"))
        source_name = file.filename or source_name
    elif raw_text:
        extracted = clean_text(raw_text)
    else:
        raise HTTPException(
            status_code=400, detail="Provide either a file (.pdf, .md, .txt) or raw_text.")

    if len(extracted) < 30:
        raise HTTPException(
            status_code=400, detail="Document text is too short to index.")

    content_hash = compute_content_hash(extracted)
    existing = db.query(Document).filter(
        Document.content_hash == content_hash,
        Document.uploaded_by == current_user.id
    ).first()
    if existing:
        return DocumentOut.model_validate(existing)

    doc = Document(
        title=title.strip(),
        source_type=source_type,
        source_name=source_name,
        status="pending",
        content_hash=content_hash,
        uploaded_by=current_user.id,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    # Background processing prevents blocking the HTTP worker on embedding generation
    background_tasks.add_task(ingest_document_background, doc.id, extracted)
    return DocumentOut.model_validate(doc)


@rag_router.delete("/documents/{document_id}", response_model=MessageResponse)
def delete_document(document_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    doc = db.query(Document).filter(
        Document.id == document_id,
        Document.uploaded_by == _user.id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    db.delete(doc)
    db.commit()
    return MessageResponse(message=f"Deleted document '{doc.title}' and all vector chunks.")


@rag_router.get("/search", response_model=List[RagCitation])
def search_documents(
    q: str = Query(..., min_length=2),
    top_k: int = Query(5, ge=1, le=12),
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    return hybrid_search(db, q, user_id=_user.id, top_k=top_k)


def _serialize_message(msg: ChatMessage) -> ChatMessageOut:
    return ChatMessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        generation_mode=msg.generation_mode,
        citations=msg.citations_json or [],
        supplier_context=msg.supplier_context_json,
        created_at=msg.created_at,
    )


def _auto_title(question: str) -> str:
    clean = " ".join(question.strip().split())
    return clean if len(clean) <= 55 else f"{clean[:52].rstrip()}..."


def _get_user_conversation(db: Session, conversation_id: int, user_id: int) -> Conversation:
    conv = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conv


@rag_router.get("/conversations", response_model=List[ConversationOut])
def list_conversations(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    counts = dict(
        db.query(ChatMessage.conversation_id, func.count(ChatMessage.id))
        .join(Conversation, ChatMessage.conversation_id == Conversation.id)
        .filter(Conversation.user_id == current_user.id)
        .group_by(ChatMessage.conversation_id)
        .all()
    )
    convs = (
        db.query(Conversation)
        .filter(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .all()
    )
    return [
        ConversationOut(
            id=c.id,
            title=c.title,
            supplier_id=c.supplier_id,
            message_count=counts.get(c.id, 0),
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in convs
    ]


@rag_router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conv = Conversation(
        user_id=current_user.id,
        title=(payload.title or "New Chat").strip(),
        supplier_id=payload.supplier_id,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationOut(
        id=conv.id,
        title=conv.title,
        supplier_id=conv.supplier_id,
        message_count=0,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@rag_router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conv = _get_user_conversation(db, conversation_id, current_user.id)
    msgs = [_serialize_message(m) for m in conv.messages]
    return ConversationDetailOut(
        id=conv.id,
        title=conv.title,
        supplier_id=conv.supplier_id,
        message_count=len(msgs),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=msgs,
    )


@rag_router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
def rename_conversation(
    conversation_id: int,
    payload: ConversationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conv = _get_user_conversation(db, conversation_id, current_user.id)
    conv.title = payload.title.strip()
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(conv)
    msg_count = db.query(func.count(ChatMessage.id)).filter(
        ChatMessage.conversation_id == conv.id).scalar() or 0
    return ConversationOut(
        id=conv.id,
        title=conv.title,
        supplier_id=conv.supplier_id,
        message_count=msg_count,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@rag_router.delete("/conversations/{conversation_id}", response_model=MessageResponse)
def delete_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conv = _get_user_conversation(db, conversation_id, current_user.id)
    db.delete(conv)
    db.commit()
    return MessageResponse(message=f"Deleted conversation '{conv.title}'.")


@rag_router.post("/query", response_model=RagQueryResponse)
def query_rag(
    payload: RagQueryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Load existing user-scoped conversation or auto-create a new one
    if payload.conversation_id is not None:
        conv = _get_user_conversation(
            db, payload.conversation_id, current_user.id)
        prior_rows = (
            db.query(ChatMessage)
            .filter(ChatMessage.conversation_id == conv.id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(10)
            .all()
        )
        prior_rows.reverse()
        history = [{"role": m.role, "content": m.content} for m in prior_rows]
    else:
        conv = Conversation(
            user_id=current_user.id,
            title=_auto_title(payload.question),
            supplier_id=payload.supplier_id,
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)
        history = []

    # 2. Run RAG with conversational memory + remembered supplier fallback
    result = answer_rag_query(
        db,
        payload.question,
        user_id=current_user.id,
        supplier_id=payload.supplier_id,
        top_k=payload.top_k,
        history=history,
        fallback_supplier_id=conv.supplier_id,
    )

    # 3. Persist both turns & keep conversation metadata fresh
    user_msg = ChatMessage(
        conversation_id=conv.id,
        role="user",
        content=payload.question.strip(),
    )
    assistant_msg = ChatMessage(
        conversation_id=conv.id,
        role="assistant",
        content=result["answer"],
        generation_mode=result["generation_mode"],
        citations_json=result["citations"],
        supplier_context_json=result["supplier_context"],
    )
    db.add(user_msg)
    db.add(assistant_msg)

    if conv.title == "New Chat" and not history:
        conv.title = _auto_title(payload.question)
    if result["supplier_context"] and result["supplier_context"].get("supplier_id"):
        conv.supplier_id = result["supplier_context"]["supplier_id"]
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(conv)

    return RagQueryResponse(
        **result,
        conversation_id=conv.id,
        conversation_title=conv.title,
    )
