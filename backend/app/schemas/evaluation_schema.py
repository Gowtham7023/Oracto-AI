"""Pydantic schemas for NLP Evaluation System (Standalone Dashboard & Playground Integration).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Metrics Breakdown Schemas (0.0 - 1.0 scale)
# ---------------------------------------------------------------------------

class ReferenceMetrics(BaseModel):
    """Reference-based NLP evaluation metrics (all strictly normalized on 0.0 - 1.0 scale)."""
    bleu: float | None = Field(default=None, ge=0.0, le=1.0, description="BLEU-4 with brevity penalty")
    rouge_1: float | None = Field(default=None, ge=0.0, le=1.0, description="ROUGE-1 unigram overlap F1")
    rouge_2: float | None = Field(default=None, ge=0.0, le=1.0, description="ROUGE-2 bigram overlap F1")
    rouge_l: float | None = Field(default=None, ge=0.0, le=1.0, description="ROUGE-L longest common subsequence F1")
    meteor: float | None = Field(default=None, ge=0.0, le=1.0, description="METEOR with harmonic precision/recall and chunk fragmentation penalty")
    bert_score: float | None = Field(default=None, ge=0.0, le=1.0, description="BERTScore contextual embedding similarity (all-MiniLM-L6-v2)")


class JudgeMetrics(BaseModel):
    """Judge-based qualitative evaluation dimensions (all strictly normalized on 0.0 - 1.0 scale)."""
    factuality: float = Field(ge=0.0, le=1.0, description="Truthfulness and factual accuracy")
    relevance: float = Field(ge=0.0, le=1.0, description="Direct relevance to the user prompt")
    coherence: float = Field(ge=0.0, le=1.0, description="Logical structure and argumentation consistency")
    fluency: float = Field(ge=0.0, le=1.0, description="Grammar, vocabulary, and natural tone")
    completeness: float = Field(ge=0.0, le=1.0, description="Completeness in addressing all prompt constraints")
    overall: float = Field(ge=0.0, le=1.0, description="Composite judge evaluation score")
    judge_model: str = Field(description="Identifier of model or evaluator that produced the judgment")
    scoring_method: str = Field(description="'llm_judge' or 'rule_based_fallback'")
    reasoning: str = Field(description="Qualitative justification and critique")


class NlpEvaluationDetail(BaseModel):
    """Combined NLP evaluation result returned for a single prompt/response pair."""
    has_reference: bool = Field(description="True if a reference answer was supplied")
    reference_metrics: ReferenceMetrics | None = Field(default=None, description="Populated only when reference answer is provided")
    judge_metrics: JudgeMetrics = Field(description="Judge-based qualitative evaluation")
    evaluation_time_ms: float = Field(default=0.0, description="Evaluation execution time in milliseconds")


# ---------------------------------------------------------------------------
# Dataset Item Schemas
# ---------------------------------------------------------------------------

class DatasetItemCreate(BaseModel):
    prompt: str = Field(min_length=1)
    reference_answer: str = Field(min_length=1)
    category: str = Field(default="General")
    dataset_id: str = Field(default="default")


class DatasetItemResponse(BaseModel):
    id: int
    prompt: str
    reference_answer: str
    category: str
    dataset_id: str
    is_custom: bool = False
    created_at: datetime | None = None


# ---------------------------------------------------------------------------
# Multi-Model Benchmark Run Schemas
# ---------------------------------------------------------------------------

class ModelTarget(BaseModel):
    provider: str
    model_id: str


class EvaluationRunRequest(BaseModel):
    models: list[ModelTarget] = Field(min_length=1, description="List of providers and model IDs to benchmark")
    dataset_name: str = Field(default="Default Benchmark")
    custom_items_only: bool = Field(default=False)


class ModelEvaluationSummary(BaseModel):
    provider: str
    model: str
    rank: int = 1
    overall_score: float = 0.0
    # Reference metrics averages (or None if no reference items)
    avg_bleu: float | None = None
    avg_rouge_1: float | None = None
    avg_rouge_2: float | None = None
    avg_rouge_l: float | None = None
    avg_meteor: float | None = None
    avg_bert_score: float | None = None
    # Judge metrics averages
    avg_factuality: float = 0.0
    avg_relevance: float = 0.0
    avg_coherence: float = 0.0
    avg_fluency: float = 0.0
    avg_completeness: float = 0.0
    # Operations
    avg_latency_ms: float = 0.0
    total_items: int = 0
    completed_items: int = 0
    failed_items: int = 0
    status: str = "completed"  # "completed", "failed", "partial"
    error: str | None = None


class ItemEvaluationResult(BaseModel):
    item_id: int | str
    prompt: str
    reference: str | None = None
    category: str = "General"
    provider: str
    model: str
    output: str = ""
    latency_ms: int = 0
    status: str = "succeeded"  # "succeeded" | "failed"
    error: str | None = None
    reference_metrics: ReferenceMetrics | None = None
    judge_metrics: JudgeMetrics | None = None


class EvaluationRunResponse(BaseModel):
    run_id: str
    dataset_name: str
    models_evaluated: list[str]
    status: str = "completed"
    started_at: datetime
    completed_at: datetime
    summary: list[ModelEvaluationSummary] = Field(default_factory=list)
    summary_matrix: list[ModelEvaluationSummary] = Field(default_factory=list)
    per_item_results: list[ItemEvaluationResult] = Field(default_factory=list)
    item_results: list[ItemEvaluationResult] = Field(default_factory=list)
    total_items: int = 0
    execution_time_ms: float = 0.0
    error: str | None = None


class EvaluationRunHistoryItem(BaseModel):
    id: int | None = None
    run_id: str
    dataset_name: str
    models_evaluated: list[str]
    status: str = "completed"
    top_model: str | None = None
    top_score: float | None = None
    total_items: int = 0
    created_at: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
