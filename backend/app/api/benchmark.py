"""
Benchmark API routes
  POST /api/v1/benchmark/run          — run benchmark, store result, return it
  GET  /api/v1/benchmark/latest       — most recent run
  GET  /api/v1/benchmark/results      — all runs (summary, no per-item)
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.dependencies.auth import get_current_active_user
from app.models.auth_models import User
from app.models.database_models import BenchmarkRun
from app.schemas.benchmark_schema import BenchmarkItemResult, BenchmarkRunResponse
from app.services.benchmark_service import run_benchmark

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/benchmark", tags=["benchmark"])


def _orm_to_response(run: BenchmarkRun) -> BenchmarkRunResponse:
    items: list[BenchmarkItemResult] = []
    if run.per_item_results:
        try:
            raw = json.loads(run.per_item_results)
            items = [BenchmarkItemResult(**r) for r in raw]
        except Exception:
            items = []
    ppl_times = [
        it.perplexity_evaluation_time_ms
        for it in items
        if it.perplexity_evaluation_time_ms is not None
    ]
    avg_ppl_time = round(sum(ppl_times) / len(ppl_times), 2) if ppl_times else None

    return BenchmarkRunResponse(
        run_id=run.run_id,
        provider=run.provider,
        model=run.model,
        started_at=run.started_at,
        completed_at=run.completed_at,
        total_items=run.total_items,
        completed_items=run.completed_items,
        failed_items=run.failed_items,
        avg_inference_ms=run.avg_inference_ms,
        avg_bleu=run.avg_bleu,
        avg_rouge_l=run.avg_rouge_l,
        avg_hallucination=run.avg_hallucination,
        perplexity_score=run.perplexity_score,
        perplexity_status="evaluated" if run.perplexity_score is not None else "not_evaluated",
        perplexity_model="distilgpt2",
        perplexity_evaluation_time_ms=avg_ppl_time,
        per_item_results=items,
        error=run.error,
    )


@router.post("/run", response_model=BenchmarkRunResponse, status_code=200)
def trigger_benchmark(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Execute the 10-prompt NLP benchmark against the first available provider.
    Stores the result and returns it.  Takes 30-120 s depending on provider.
    """
    logger.info("Benchmark run requested by user %s", current_user.id)
    result = run_benchmark(db=db, user_id=current_user.id)

    record = BenchmarkRun(
        user_id=current_user.id,
        run_id=result["run_id"],
        provider=result["provider"],
        model=result["model"],
        started_at=result["started_at"],
        completed_at=result["completed_at"],
        total_items=result["total_items"],
        completed_items=result["completed_items"],
        failed_items=result["failed_items"],
        avg_inference_ms=result["avg_inference_ms"],
        avg_bleu=result["avg_bleu"],
        avg_rouge_l=result["avg_rouge_l"],
        avg_hallucination=result["avg_hallucination"],
        perplexity_score=result["perplexity_score"],
        per_item_results=json.dumps(result["per_item_results"]),
        error=result["error"],
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    logger.info(
        "Benchmark run %s stored for user %s — completed=%d/%d bleu=%.4f rouge=%.4f hall=%.4f",
        record.run_id,
        current_user.id,
        record.completed_items,
        record.total_items,
        record.avg_bleu or 0,
        record.avg_rouge_l or 0,
        record.avg_hallucination or 0,
    )
    return _orm_to_response(record)


@router.get("/latest", response_model=BenchmarkRunResponse)
def get_latest_benchmark(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    run = (
        db.query(BenchmarkRun)
        .filter(BenchmarkRun.user_id == current_user.id)
        .order_by(BenchmarkRun.completed_at.desc())
        .first()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="No benchmark runs found.")
    return _orm_to_response(run)


@router.get("/results", response_model=list[BenchmarkRunResponse])
def list_benchmark_results(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    runs = (
        db.query(BenchmarkRun)
        .filter(BenchmarkRun.user_id == current_user.id)
        .order_by(BenchmarkRun.completed_at.desc())
        .limit(20)
        .all()
    )
    return [_orm_to_response(r) for r in runs]
