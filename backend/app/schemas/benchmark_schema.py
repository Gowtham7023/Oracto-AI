from __future__ import annotations
from datetime import datetime
from typing import Any
from pydantic import BaseModel


class BenchmarkItemResult(BaseModel):
    id: int
    category: str
    prompt: str
    reference: str
    response: str | None
    inference_ms: int | None
    bleu: float | None
    rouge_l: float | None
    hallucination_rate: float | None
    perplexity: float | None
    perplexity_status: str | None = None
    perplexity_model: str | None = None
    perplexity_evaluation_time_ms: float | None = None
    error: str | None


class BenchmarkRunResponse(BaseModel):
    run_id: str
    provider: str
    model: str
    started_at: datetime
    completed_at: datetime
    total_items: int
    completed_items: int
    failed_items: int
    avg_inference_ms: float | None
    avg_bleu: float | None
    avg_rouge_l: float | None
    avg_hallucination: float | None
    perplexity_score: float | None
    perplexity_status: str | None = None
    perplexity_model: str | None = None
    perplexity_evaluation_time_ms: float | None = None
    per_item_results: list[BenchmarkItemResult]
    error: str | None

    model_config = {"from_attributes": True}
