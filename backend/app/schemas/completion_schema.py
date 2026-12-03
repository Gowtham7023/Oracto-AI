from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.evaluation_schema import NlpEvaluationDetail


class QualityDimensions(BaseModel):
    correctness: float
    relevance: float
    completeness: float
    instruction_following: float


class QualityVerificationResponse(BaseModel):
    quality_score: float
    verification_status: str
    verification_method: str
    dimensions: QualityDimensions
    reason: str


class AttemptedModelResponse(BaseModel):
    provider: str
    model: str
    quality_tier: int
    status: str
    error_type: str | None = None
    error_message: str | None = None


class CompletionRoutingResponse(BaseModel):
    primary_provider: str
    primary_model: str
    final_provider: str
    final_model: str
    fallback_used: bool
    fallback_reason: str | None
    quality_escalated: bool
    initial_model: str
    initial_quality_score: float
    final_quality_score: float
    escalation_reason: str | None
    attempted_models: list[AttemptedModelResponse]


class GenerationSettingsResponse(BaseModel):
    mode: str
    temperature: float
    max_tokens: int


class CompletionRequest(BaseModel):
    prompt: str = Field(min_length=1)
    conversation_id: str | None = Field(default=None, description="Optional existing conversation ID for continuous chat")
    operating_mode: Literal["auto", "offline", "demo"] = Field(
        default="auto",
        description="Operating mode: auto (normal routing + offline fallback), offline (local KB + local Ollama only), demo (30 stored reference answers)",
    )
    generation_mode: str = Field(default="automatic")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, gt=0)
    enable_evaluation: bool = Field(default=False, description="Enable comprehensive NLP and judge evaluation")
    reference_answer: str | None = Field(default=None, description="Optional ground truth reference answer")


class CompletionResponse(BaseModel):
    request_id: str
    conversation_id: str | None = None
    output: str

    complexity: str
    confidence: float

    required_tier: int
    model: str
    provider: str
    quality_tier: int
    routing_reason: str

    estimated_cost: float
    baseline_cost: float
    actual_cost: float | None = None
    cost_status: str = "verified"  # "verified" | "unknown"
    latency_ms: int

    quality_score: float | None = None
    verification_status: str = "pending"
    verification_method: str = "unknown"
    quality: QualityVerificationResponse | None = None
    routing: CompletionRoutingResponse
    escalated: bool = False
    generation_settings: GenerationSettingsResponse

    inference_time_ms: int = 0
    bleu_score: float | None = None
    perplexity_score: float | None = None
    perplexity_status: str | None = None
    perplexity_model: str | None = None
    perplexity_evaluation_time_ms: float | None = None
    hallucination_rate: float | None = None
    rouge_score: float | None = None
    evaluation: NlpEvaluationDetail | None = None

    response_source: str = "live_provider"
    response_type: str = "live_generation"
    operating_mode: str = "auto"
    api_required: bool = True
    knowledge_record_id: str | None = None
    knowledge_confidence: float | None = None
    knowledge_source_pdf: str | None = None
    knowledge_source_page: int | None = None