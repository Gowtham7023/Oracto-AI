from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, false, text, true
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class CompletionRecord(Base):
    __tablename__ = "completion_records"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        default=None,
    )

    request_id: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        index=True,
    )

    prompt: Mapped[str] = mapped_column(
        Text,
    )

    output: Mapped[str] = mapped_column(
        Text,
    )

    complexity: Mapped[str] = mapped_column(
        String(20),
    )

    confidence: Mapped[float] = mapped_column(
        Float,
    )

    required_tier: Mapped[int] = mapped_column(
        Integer,
    )

    provider: Mapped[str] = mapped_column(
        String(50),
    )

    model: Mapped[str] = mapped_column(
        String(100),
    )

    quality_tier: Mapped[int] = mapped_column(
        Integer,
    )

    input_tokens: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )

    output_tokens: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )

    estimated_cost: Mapped[float] = mapped_column(
        Float,
        default=0.0,
    )

    actual_cost: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
        default=None,
    )

    latency_ms: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )

    quality_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    verification_status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
    )

    verification_method: Mapped[str] = mapped_column(
        String(20),
        default="unknown",
        server_default=text("'unknown'"),
    )

    primary_provider: Mapped[str] = mapped_column(
        String(50),
        default="",
        server_default=text("''"),
    )

    primary_model: Mapped[str] = mapped_column(
        String(100),
        default="",
        server_default=text("''"),
    )

    final_provider: Mapped[str] = mapped_column(
        String(50),
        default="",
        server_default=text("''"),
    )

    final_model: Mapped[str] = mapped_column(
        String(100),
        default="",
        server_default=text("''"),
    )

    fallback_used: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
    )

    fallback_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    quality_escalated: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
    )

    response_source: Mapped[str] = mapped_column(
        String(50),
        default="live_provider",
        server_default=text("'live_provider'"),
    )

    response_type: Mapped[str] = mapped_column(
        String(50),
        default="live_generation",
        server_default=text("'live_generation'"),
    )

    operating_mode: Mapped[str] = mapped_column(
        String(20),
        default="auto",
        server_default=text("'auto'"),
    )

    knowledge_record_id: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )

    knowledge_confidence: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    initial_model: Mapped[str] = mapped_column(
        String(100),
        default="",
        server_default=text("''"),
    )

    initial_quality_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    final_quality_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    escalation_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    escalated: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
    )

    routing_reason: Mapped[str] = mapped_column(
        Text,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
    )

    bleu_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    perplexity_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    hallucination_rate: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    rouge_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    @property
    def baseline_cost(self) -> float:
        return self.estimated_cost

    @property
    def cost_status(self) -> str:
        """Derive cost_status from whether actual_cost is known.

        Returns "unknown" for records with NULL actual_cost (e.g. Cloudflare GLM),
        and "verified" for records with a real cost figure.
        This property is used by RequestResponse Pydantic serialization.
        """
        return "unknown" if self.actual_cost is None else "verified"


class BenchmarkRun(Base):
    """One execution of the NLP benchmark dataset."""

    __tablename__ = "benchmark_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        default=None,
    )

    run_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)

    provider: Mapped[str] = mapped_column(String(50), default="")
    model: Mapped[str] = mapped_column(String(100), default="")

    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    completed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    total_items: Mapped[int] = mapped_column(Integer, default=0)
    completed_items: Mapped[int] = mapped_column(Integer, default=0)
    failed_items: Mapped[int] = mapped_column(Integer, default=0)

    avg_inference_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_bleu: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_rouge_l: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_hallucination: Mapped[float | None] = mapped_column(Float, nullable=True)
    perplexity_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    # JSON-serialised list of per-item dicts
    per_item_results: Mapped[str | None] = mapped_column(Text, nullable=True)

    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class UserRoutingConfig(Base):
    """User-specific intelligent routing configuration."""

    __tablename__ = "user_routing_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    simple_min_tier: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
    )

    moderate_min_tier: Mapped[int] = mapped_column(
        Integer,
        default=2,
        server_default=text("2"),
    )

    complex_min_tier: Mapped[int] = mapped_column(
        Integer,
        default=3,
        server_default=text("3"),
    )

    quality_threshold: Mapped[float] = mapped_column(
        Float,
        default=0.70,
        server_default=text("0.70"),
    )

    enable_escalation: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


class BenchmarkDatasetItem(Base):
    """A prompt and reference answer item in an evaluation dataset."""

    __tablename__ = "benchmark_dataset_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        default=None,
    )
    dataset_id: Mapped[str] = mapped_column(String(50), default="default", index=True)
    prompt: Mapped[str] = mapped_column(Text)
    reference_answer: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(50), default="General")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EvaluationRunRecord(Base):
    """A multi-model comparative NLP benchmark evaluation run."""

    __tablename__ = "evaluation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        default=None,
    )
    run_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    dataset_name: Mapped[str] = mapped_column(String(100), default="Default Benchmark")
    models_evaluated: Mapped[str] = mapped_column(Text)  # JSON list of models evaluated
    status: Mapped[str] = mapped_column(String(30), default="completed")  # running, completed, partial, failed
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    completed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    summary_scores: Mapped[str] = mapped_column(Text)  # JSON dict of model -> metrics
    per_item_results: Mapped[str] = mapped_column(Text)  # JSON list of per-item detailed evaluations
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

