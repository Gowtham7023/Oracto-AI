"""API endpoints for Standalone NLP Evaluation System and Dataset Management."""
from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.dependencies.auth import get_current_active_user, get_optional_current_user
from app.models.auth_models import User
from app.models.database_models import BenchmarkDatasetItem, EvaluationRunRecord
from app.schemas.evaluation_schema import (
    DatasetItemCreate,
    DatasetItemResponse,
    EvaluationRunHistoryItem,
    EvaluationRunRequest,
    EvaluationRunResponse,
)
from app.services.benchmark_dataset import BENCHMARK_DATASET
from app.services.nlp_evaluation_service import nlp_evaluation_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/evaluation", tags=["NLP Evaluation"])


@router.get("/datasets", response_model=list[DatasetItemResponse])
def get_dataset_items(
    dataset_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_current_user),
):
    """Retrieve benchmark dataset items (default builtin items + user custom items)."""
    items: list[DatasetItemResponse] = []

    # Built-in items
    for item in BENCHMARK_DATASET:
        items.append(
            DatasetItemResponse(
                id=item["id"],
                prompt=item["prompt"],
                reference_answer=item.get("reference") or item.get("reference_answer", ""),
                category=item.get("category", "General"),
                dataset_id="default",
                is_custom=False,
                created_at=None,
            )
        )

    # Custom items from database
    query = db.query(BenchmarkDatasetItem)
    if current_user:
        query = query.filter(
            (BenchmarkDatasetItem.user_id == current_user.id)
            | (BenchmarkDatasetItem.user_id.is_(None))
        )
    if dataset_id and dataset_id != "default":
        query = query.filter(BenchmarkDatasetItem.dataset_id == dataset_id)

    db_items = query.all()
    for db_item in db_items:
        items.append(
            DatasetItemResponse(
                id=1000 + db_item.id,
                prompt=db_item.prompt,
                reference_answer=db_item.reference_answer,
                category=db_item.category,
                dataset_id=db_item.dataset_id,
                is_custom=True,
                created_at=db_item.created_at,
            )
        )

    return items


@router.post("/datasets/items", response_model=DatasetItemResponse, status_code=status.HTTP_201_CREATED)
def create_dataset_item(
    payload: DatasetItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Create a new custom benchmark prompt-reference pair."""
    new_item = BenchmarkDatasetItem(
        user_id=current_user.id,
        prompt=payload.prompt.strip(),
        reference_answer=payload.reference_answer.strip(),
        category=payload.category.strip() or "General",
        dataset_id=payload.dataset_id.strip() or "custom",
    )
    db.add(new_item)
    db.commit()
    db.refresh(new_item)

    return DatasetItemResponse(
        id=1000 + new_item.id,
        prompt=new_item.prompt,
        reference_answer=new_item.reference_answer,
        category=new_item.category,
        dataset_id=new_item.dataset_id,
        is_custom=True,
        created_at=new_item.created_at,
    )


@router.delete("/datasets/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Delete a custom benchmark item owned by current user."""
    raw_id = item_id - 1000 if item_id >= 1000 else item_id
    item = db.query(BenchmarkDatasetItem).filter(
        BenchmarkDatasetItem.id == raw_id,
        BenchmarkDatasetItem.user_id == current_user.id,
    ).first()

    if not item:
        raise HTTPException(status_code=404, detail="Dataset item not found or unauthorized")

    db.delete(item)
    db.commit()
    return None


@router.post("/run", response_model=EvaluationRunResponse)
def run_evaluation(
    request: EvaluationRunRequest,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_current_user),
):
    """Execute a multi-model comparative NLP evaluation run."""
    if not request.models:
        raise HTTPException(status_code=400, detail="At least one target model must be selected")

    # Fetch dataset items to evaluate
    eval_items: list[dict] = []
    if not request.custom_items_only:
        for it in BENCHMARK_DATASET:
            eval_items.append({
                "id": it["id"],
                "prompt": it["prompt"],
                "reference_answer": it.get("reference") or it.get("reference_answer", ""),
                "category": it.get("category", "General"),
            })

    # Add custom items
    query = db.query(BenchmarkDatasetItem)
    if current_user:
        query = query.filter(
            (BenchmarkDatasetItem.user_id == current_user.id)
            | (BenchmarkDatasetItem.user_id.is_(None))
        )
    for c_item in query.all():
        eval_items.append({
            "id": 1000 + c_item.id,
            "prompt": c_item.prompt,
            "reference_answer": c_item.reference_answer,
            "category": c_item.category,
        })

    if not eval_items:
        raise HTTPException(status_code=400, detail="No evaluation benchmark items found")

    user_id = current_user.id if current_user else None
    result = nlp_evaluation_service.run_benchmark_suite(
        targets=request.models,
        dataset_items=eval_items,
        dataset_name=request.dataset_name,
        user_id=user_id,
        db=db,
    )
    return result


@router.get("/latest", response_model=EvaluationRunResponse | None)
def get_latest_evaluation(
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_current_user),
):
    """Retrieve the latest comparative evaluation run."""
    query = db.query(EvaluationRunRecord)
    if current_user:
        query = query.filter(
            (EvaluationRunRecord.user_id == current_user.id)
            | (EvaluationRunRecord.user_id.is_(None))
        )
    record = query.order_by(EvaluationRunRecord.id.desc()).first()

    if not record or not record.results_json:
        return None

    try:
        data = json.loads(record.results_json)
        return EvaluationRunResponse(**data)
    except Exception as exc:
        logger.error("Error parsing EvaluationRunRecord json: %s", exc)
        return None


@router.get("/runs", response_model=list[EvaluationRunHistoryItem])
def get_evaluation_history(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_current_user),
):
    """List historical evaluation runs."""
    query = db.query(EvaluationRunRecord)
    if current_user:
        query = query.filter(
            (EvaluationRunRecord.user_id == current_user.id)
            | (EvaluationRunRecord.user_id.is_(None))
        )
    records = query.order_by(EvaluationRunRecord.id.desc()).limit(limit).all()

    items: list[EvaluationRunHistoryItem] = []
    for r in records:
        models = [m.strip() for m in r.models_evaluated.split(",") if m.strip()]
        top_model = None
        top_score = None
        if r.results_json:
            try:
                parsed = json.loads(r.results_json)
                matrix = parsed.get("summary_matrix", [])
                if matrix:
                    top_model = f"{matrix[0].get('provider')}:{matrix[0].get('model')}"
                    top_score = matrix[0].get("overall_score")
            except Exception:
                pass

        items.append(
            EvaluationRunHistoryItem(
                id=r.id,
                run_id=r.run_id,
                dataset_name=r.dataset_name,
                models_evaluated=models,
                total_items=r.total_items,
                top_model=top_model,
                top_score=top_score,
                created_at=r.created_at,
            )
        )
    return items


@router.get("/runs/{run_id}", response_model=EvaluationRunResponse)
def get_evaluation_run(
    run_id: str,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_current_user),
):
    """Retrieve details of a specific evaluation run."""
    record = db.query(EvaluationRunRecord).filter(EvaluationRunRecord.run_id == run_id).first()
    if not record:
        raise HTTPException(status_code=404, detail=f"Evaluation run '{run_id}' not found")

    try:
        data = json.loads(record.results_json)
        return EvaluationRunResponse(**data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to parse evaluation run data: {exc}")
