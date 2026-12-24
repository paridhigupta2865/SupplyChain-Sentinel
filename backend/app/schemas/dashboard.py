"""Dashboard overview, dependency graph, and RAG API schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# --- Dashboard ---
class RiskBucket(BaseModel):
    category: str
    count: int


class InventoryStatusBucket(BaseModel):
    status: str
    count: int


class RiskTrendPoint(BaseModel):
    label: str
    avg_risk: float
    disruption_count: int


class AlertItem(BaseModel):
    id: str
    kind: str  # "disruption_fact" | "ml_risk_prediction" | "inventory_alert"
    severity: str
    title: str
    subtitle: str
    timestamp: str
    supplier_id: Optional[int] = None


class DashboardOverviewOut(BaseModel):
    health_score: float
    total_suppliers: int
    high_risk_suppliers: int
    active_orders: int
    delayed_orders: int
    inventory_value_usd: float
    stockout_risk_items: int
    overstock_items: int
    risk_distribution: List[RiskBucket]
    inventory_distribution: List[InventoryStatusBucket]
    risk_trends: List[RiskTrendPoint]
    top_risky_suppliers: List[dict]
    recent_alerts: List[AlertItem]


# --- Dependencies ---
class DependencyNode(BaseModel):
    id: str
    supplier_id: Optional[int] = None
    label: str
    node_type: str  # "supplier" | "unit"
    tier: Optional[int] = None
    risk_category: Optional[str] = None
    risk_probability: Optional[float] = None
    is_single_point_of_failure: bool = False
    dependent_count: int = 0


class DependencyEdge(BaseModel):
    id: int
    source: str
    target: str
    criticality: str
    dependency_weight: float
    revenue_at_risk_usd: float


class DependencyGraphOut(BaseModel):
    nodes: List[DependencyNode]
    edges: List[DependencyEdge]
    critical_suppliers: List[dict]


class ImpactAnalysisOut(BaseModel):
    supplier_id: int
    supplier_name: str
    is_single_point_of_failure: bool
    affected_units: List[str]
    affected_suppliers: List[str]
    total_revenue_at_risk_usd: float
    blast_radius_score: float


# --- Disruptions & RAG ---
class DisruptionCreate(BaseModel):
    supplier_id: Optional[int] = None
    region: str
    event_type: str
    severity: str = Field(pattern="^(low|medium|high|critical)$")
    title: str
    description: str
    source_name: str = "Internal Ops Log"
    occurred_at: datetime


class DisruptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_id: Optional[int] = None
    region: str
    event_type: str
    severity: str
    title: str
    description: str
    source_name: str
    verified: bool
    occurred_at: datetime
    resolved_at: Optional[datetime] = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    source_type: str
    source_name: str
    status: str
    error_message: Optional[str] = None
    chunk_count: int
    created_at: datetime


class RagCitation(BaseModel):
    document_id: int
    document_title: str
    source_name: str
    chunk_index: int
    similarity_score: float
    excerpt: str


class RagQueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    supplier_id: Optional[int] = None
    conversation_id: Optional[int] = None
    top_k: int = Field(default=5, ge=1, le=12)


class RagQueryResponse(BaseModel):
    question: str
    answer: str
    generation_mode: str  # "llm_grounded" | "retrieval_only"
    conversation_id: Optional[int] = None
    conversation_title: Optional[str] = None
    supplier_context: Optional[dict] = None
    citations: List[RagCitation]
    disclaimer: str = (
        "Documentary excerpts are retrieved sources; ML risk probabilities are "
        "model predictions and should be evaluated alongside verified facts."
    )


# --- Persistent Conversational Chat ---
class ConversationCreate(BaseModel):
    title: Optional[str] = Field(default="New Chat", min_length=1, max_length=160)
    supplier_id: Optional[int] = None


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=160)


class ChatMessageOut(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    generation_mode: Optional[str] = None
    citations: List[RagCitation] = Field(default_factory=list)
    supplier_context: Optional[dict] = None
    created_at: datetime


class ConversationOut(BaseModel):
    id: int
    title: str
    supplier_id: Optional[int] = None
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: List[ChatMessageOut] = Field(default_factory=list)
