import logging
import time
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.rate_limit import rate_limit_completions
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.dependencies.auth import get_current_active_user
from app.models.auth_models import User
from app.models.database_models import CompletionRecord
from app.schemas.analytics_schema import StatsResponse
from app.schemas.classifier_schema import (
    ClassifierRetrainResponse,
    ClassifierStatusResponse,
)
from app.schemas.completion_schema import (
    CompletionRequest,
    CompletionResponse,
)
from app.schemas.model_schema import ModelResponse
from app.schemas.request_schema import RequestResponse
from app.schemas.routing_config_schema import (
    RoutingConfig,
    RoutingConfigUpdate,
)
from app.services.api_key_service import get_user_credentials_map
from app.services.complexity_service import complexity_service
from app.services.conversation_service import (
    build_llm_messages,
    get_or_create_conversation_for_turn,
    get_user_conversation,
    save_conversation_turn,
)
from app.services.cost_service import cost_service
from app.services.escalation_service import escalation_service
from app.services.generation_settings_service import generation_settings_service
from app.services.model_service import model_service
from app.services.offline_knowledge_service import (
    KnowledgeMatch,
    offline_knowledge_service,
)
from app.services.provider_service import provider_service
from app.services.metrics_service import metrics_service
from app.services.nlp_evaluation_service import nlp_evaluation_service
from app.services.quality_service import quality_service
from app.services.resilience_service import (
    check_local_ollama_available,
    circuit_breaker,
    classify_provider_error,
    execute_with_bounded_retry,
    generate_with_local_ollama,
)
from app.services.router_service import (
    NoEligibleProviderError,
    router_service,
)


router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/models", response_model=list[ModelResponse])
def get_models():
    return model_service.get_all_models()


@router.get("/offline-knowledge")
def list_offline_knowledge(db: Session = Depends(get_db)):
    """Return the 30 canonical offline knowledge prompts and metadata."""
    records = offline_knowledge_service.list_all_records(db=db)
    return [
        {
            "id": r["id"],
            "complexity": r["complexity"],
            "prompt": r["prompt"],
            "source_pdf": r["source_pdf"],
            "source_page": r["source_page"],
        }
        for r in records
    ]


@router.get(
    "/routing-config",
    response_model=RoutingConfig,
)
def get_routing_config(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return router_service.get_user_routing_config(db, current_user.id)


@router.put(
    "/routing-config",
    response_model=RoutingConfig,
)
def update_routing_config(
    updates: RoutingConfigUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    try:
        return router_service.update_user_routing_config(updates, db, current_user.id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc


def apply_analytics_filters(
    query,
    start_date: str | None = None,
    end_date: str | None = None,
    provider: str | None = None,
):
    if start_date and start_date.strip():
        val = start_date.strip()
        try:
            if "T" in val:
                dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            else:
                dt = datetime.strptime(val, "%Y-%m-%d")
            query = query.filter(CompletionRecord.created_at >= dt)
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid start_date format '{start_date}'. Expected YYYY-MM-DD or ISO-8601.",
            ) from exc

    if end_date and end_date.strip():
        val = end_date.strip()
        try:
            if "T" in val:
                dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            else:
                dt = datetime.strptime(val, "%Y-%m-%d").replace(
                    hour=23, minute=59, second=59, microsecond=999999
                )
            query = query.filter(CompletionRecord.created_at <= dt)
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid end_date format '{end_date}'. Expected YYYY-MM-DD or ISO-8601.",
            ) from exc

    if provider and provider.strip():
        prov_norm = provider.strip().lower()
        if prov_norm != "all":
            valid = {"ollama", "groq", "gemini", "openai", "claude", "cloudflare"}
            if prov_norm not in valid:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid provider '{provider}'. Must be one of: 'ollama', 'groq', 'gemini', 'openai', 'claude', 'cloudflare', 'all'.",
                )
            query = query.filter(func.lower(CompletionRecord.provider) == prov_norm)

    return query


@router.get("/requests", response_model=list[RequestResponse])
def get_requests(
    start_date: str | None = None,
    end_date: str | None = None,
    provider: str | None = None,
    limit: int | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    query = db.query(CompletionRecord).filter(CompletionRecord.user_id == current_user.id)
    query = apply_analytics_filters(query, start_date=start_date, end_date=end_date, provider=provider)
    query = query.order_by(CompletionRecord.created_at.desc())
    if limit is not None and limit > 0:
        query = query.limit(limit)
    return query.all()


@router.get(
    "/requests/{request_id}",
    response_model=RequestResponse,
)
def get_request(
    request_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    record = (
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.request_id == request_id,
            CompletionRecord.user_id == current_user.id,
        )
        .first()
    )

    if not record:
        raise HTTPException(
            status_code=404,
            detail="Request not found.",
        )

    return record


@router.get(
    "/stats",
    response_model=StatsResponse,
)
def get_stats(
    start_date: str | None = None,
    end_date: str | None = None,
    provider: str | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    def scoped(query):
        return apply_analytics_filters(
            query.filter(CompletionRecord.user_id == current_user.id),
            start_date=start_date,
            end_date=end_date,
            provider=provider,
        )

    total_requests = scoped(
        db.query(CompletionRecord)
    ).count()

    total_actual_cost = scoped(
        db.query(
            func.coalesce(
                func.sum(
                    CompletionRecord.actual_cost
                ),
                0.0,
            )
        )
    ).scalar()

    total_input_tokens = scoped(
        db.query(
            func.coalesce(
                func.sum(
                    CompletionRecord.input_tokens
                ),
                0,
            )
        )
    ).scalar()

    total_output_tokens = scoped(
        db.query(
            func.coalesce(
                func.sum(
                    CompletionRecord.output_tokens
                ),
                0,
            )
        )
    ).scalar()

    total_baseline_cost = cost_service.calculate_benchmark_cost(
        input_tokens=int(total_input_tokens),
        output_tokens=int(total_output_tokens),
    )

    # Only compare costs for records where actual_cost is known (not NULL).
    # Using all tokens vs only known-cost actual would produce misleading savings.
    total_known_baseline = scoped(
        db.query(
            func.coalesce(
                func.sum(CompletionRecord.estimated_cost),
                0.0,
            )
        ).filter(CompletionRecord.actual_cost.is_not(None))
    ).scalar()

    money_saved = (
        float(total_known_baseline)
        - float(total_actual_cost)
    )

    savings_percentage = (
        (
            money_saved
            / float(total_known_baseline)
        )
        * 100
        if float(total_known_baseline) > 0
        else 0.0
    )

    average_latency = scoped(
        db.query(
            func.coalesce(
                func.avg(
                    CompletionRecord.latency_ms
                ),
                0.0,
            )
        )
    ).scalar()

    average_quality = scoped(
        db.query(
            func.avg(
                CompletionRecord.quality_score
            )
        )
        .filter(
            CompletionRecord.quality_score.is_not(None)
        )
    ).scalar()

    escalated_count = scoped(
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.escalated.is_(True)
        )
    ).count()

    simple_requests = scoped(
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.complexity == "simple"
        )
    ).count()

    moderate_requests = scoped(
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.complexity == "moderate"
        )
    ).count()

    complex_requests = scoped(
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.complexity == "complex"
        )
    ).count()

    ollama_requests = scoped(
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.provider == "ollama"
        )
    ).count()

    gemini_requests = scoped(
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.provider == "gemini"
        )
    ).count()

    claude_requests = scoped(
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.provider == "claude"
        )
    ).count()

    # Requests where actual_cost is NULL (provider pricing unverified, e.g. Cloudflare GLM)
    unknown_cost_requests = scoped(
        db.query(CompletionRecord)
        .filter(CompletionRecord.actual_cost.is_(None))
    ).count()

    cloudflare_requests = scoped(
        db.query(CompletionRecord)
        .filter(
            CompletionRecord.provider == "cloudflare"
        )
    ).count()

    escalation_rate = (
        (
            escalated_count
            / total_requests
        )
        * 100
        if total_requests > 0
        else 0.0
    )

    bleu_cnt = scoped(
        db.query(CompletionRecord).filter(CompletionRecord.bleu_score.is_not(None))
    ).count()
    bleu_val = scoped(
        db.query(func.avg(CompletionRecord.bleu_score)).filter(CompletionRecord.bleu_score.is_not(None))
    ).scalar()

    ppl_cnt = scoped(
        db.query(CompletionRecord).filter(CompletionRecord.perplexity_score.is_not(None))
    ).count()
    ppl_val = scoped(
        db.query(func.avg(CompletionRecord.perplexity_score)).filter(CompletionRecord.perplexity_score.is_not(None))
    ).scalar()

    halluc_cnt = scoped(
        db.query(CompletionRecord).filter(CompletionRecord.hallucination_rate.is_not(None))
    ).count()
    halluc_val = scoped(
        db.query(func.avg(CompletionRecord.hallucination_rate)).filter(CompletionRecord.hallucination_rate.is_not(None))
    ).scalar()

    rouge_cnt = scoped(
        db.query(CompletionRecord).filter(CompletionRecord.rouge_score.is_not(None))
    ).count()
    rouge_val = scoped(
        db.query(func.avg(CompletionRecord.rouge_score)).filter(CompletionRecord.rouge_score.is_not(None))
    ).scalar()

    return {
        "total_requests": total_requests,
        "total_actual_cost": round(
            float(total_actual_cost),
            8,
        ),
        "total_estimated_cost": round(
            total_baseline_cost,
            8,
        ),
        "total_baseline_cost": round(
            total_baseline_cost,
            8,
        ),
        "money_saved": round(
            money_saved,
            8,
        ),
        "savings_percentage": round(
            savings_percentage,
            2,
        ),
        "average_latency_ms": round(
            float(average_latency),
            2,
        ),
        "average_quality_score": (
            round(
                float(average_quality),
                4,
            )
            if average_quality is not None
            else None
        ),
        "escalation_rate": round(
            escalation_rate,
            2,
        ),
        "simple_requests": simple_requests,
        "moderate_requests": moderate_requests,
        "complex_requests": complex_requests,
        "ollama_requests": ollama_requests,
        "gemini_requests": gemini_requests,
        "claude_requests": claude_requests,
        "cloudflare_requests": cloudflare_requests,
        # Transparency fields: how many records have unverified (NULL) actual_cost
        "unknown_cost_requests": unknown_cost_requests,
        "has_unknown_costs": unknown_cost_requests > 0,
        "average_bleu_score": (
            round(float(bleu_val), 4)
            if (bleu_cnt > 0 and bleu_val is not None)
            else None
        ),
        "average_perplexity_score": (
            round(float(ppl_val), 4)
            if (ppl_cnt > 0 and ppl_val is not None)
            else None
        ),
        "average_hallucination_rate": (
            round(float(halluc_val), 4)
            if (halluc_cnt > 0 and halluc_val is not None)
            else None
        ),
        "average_rouge_score": (
            round(float(rouge_val), 4)
            if (rouge_cnt > 0 and rouge_val is not None)
            else None
        ),
    }


@router.get("/analytics/cost")
def get_cost_analytics(
    start_date: str | None = None,
    end_date: str | None = None,
    provider: str | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    query = db.query(
        CompletionRecord.provider,
        func.count(
            CompletionRecord.id
        ).label("requests"),
        func.coalesce(
            func.sum(
                CompletionRecord.actual_cost
            ),
            0.0,
        ).label("actual_cost"),
        func.coalesce(
            func.sum(
                CompletionRecord.input_tokens
            ),
            0,
        ).label("input_tokens"),
        func.coalesce(
            func.sum(
                CompletionRecord.output_tokens
            ),
            0,
        ).label("output_tokens"),
    ).filter(CompletionRecord.user_id == current_user.id)
    query = apply_analytics_filters(query, start_date=start_date, end_date=end_date, provider=provider)
    rows = query.group_by(
        CompletionRecord.provider
    ).all()

    result = []
    for row in rows:
        # actual_cost may be NULL when provider has unknown pricing (e.g. Cloudflare GLM).
        # coalesce() in the SQL gives 0.0 for NULL, so check raw value via model_service.
        raw_actual_cost = row.actual_cost  # may be 0.0 from coalesce even if DB had NULL
        from app.services.model_service import model_service as _ms
        provider_models = _ms.get_all_models()
        cost_unknown = any(
            m.provider.lower() == row.provider.lower() and getattr(m, "cost_unknown", False)
            for m in provider_models
        )
        baseline_cost = cost_service.calculate_benchmark_cost(
            input_tokens=int(row.input_tokens),
            output_tokens=int(row.output_tokens),
        )
        if cost_unknown:
            # Cannot compute meaningful savings against an unverified actual cost.
            result.append(
                {
                    "provider": row.provider,
                    "requests": row.requests,
                    "actual_cost": None,
                    "estimated_cost": round(baseline_cost, 8),
                    "baseline_cost": round(baseline_cost, 8),
                    "money_saved": None,
                    "savings_percentage": None,
                    "cost_unknown": True,
                }
            )
        else:
            actual_cost = float(raw_actual_cost)
            money_saved = baseline_cost - actual_cost
            savings_percentage = (
                (money_saved / baseline_cost) * 100
                if baseline_cost > 0
                else 0.0
            )
            result.append(
                {
                    "provider": row.provider,
                    "requests": row.requests,
                    "actual_cost": round(actual_cost, 8),
                    "estimated_cost": round(baseline_cost, 8),
                    "baseline_cost": round(baseline_cost, 8),
                    "money_saved": round(money_saved, 8),
                    "savings_percentage": round(savings_percentage, 2),
                    "cost_unknown": False,
                }
            )

    return result


@router.get("/analytics/routing")
def get_routing_analytics(
    start_date: str | None = None,
    end_date: str | None = None,
    provider: str | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    query = db.query(
        CompletionRecord.complexity,
        CompletionRecord.provider,
        func.count(
            CompletionRecord.id
        ).label("requests"),
    ).filter(CompletionRecord.user_id == current_user.id)
    query = apply_analytics_filters(query, start_date=start_date, end_date=end_date, provider=provider)
    rows = query.group_by(
        CompletionRecord.complexity,
        CompletionRecord.provider,
    ).all()

    return [
        {
            "complexity": row.complexity,
            "provider": row.provider,
            "requests": row.requests,
        }
        for row in rows
    ]


@router.get("/analytics/quality")
def get_quality_analytics(
    start_date: str | None = None,
    end_date: str | None = None,
    provider: str | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(
            CompletionRecord.verification_status,
            CompletionRecord.verification_method,
            func.count(
                CompletionRecord.id
            ).label("requests"),
            func.avg(
                CompletionRecord.quality_score
            ).label("average_quality"),
        )
        .filter(
            CompletionRecord.user_id == current_user.id,
            CompletionRecord.quality_score.is_not(None),
        )
    )
    query = apply_analytics_filters(query, start_date=start_date, end_date=end_date, provider=provider)
    rows = query.group_by(
        CompletionRecord.verification_status,
        CompletionRecord.verification_method,
    ).all()

    return [
        {
            "verification_status": row.verification_status,
            "verification_method": row.verification_method,
            "requests": row.requests,
            "average_quality": (
                round(
                    float(row.average_quality),
                    4,
                )
                if row.average_quality is not None
                else None
            ),
        }
        for row in rows
    ]


@router.get("/analytics/escalation")
def get_escalation_analytics(
    start_date: str | None = None,
    end_date: str | None = None,
    provider: str | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    base_query = db.query(CompletionRecord).filter(CompletionRecord.user_id == current_user.id)
    total_requests = apply_analytics_filters(
        base_query,
        start_date=start_date,
        end_date=end_date,
        provider=provider,
    ).count()

    escalated_requests = apply_analytics_filters(
        base_query.filter(
            CompletionRecord.escalated.is_(True)
        ),
        start_date=start_date,
        end_date=end_date,
        provider=provider,
    ).count()

    non_escalated_requests = (
        total_requests
        - escalated_requests
    )

    escalation_rate = (
        (
            escalated_requests
            / total_requests
        )
        * 100
        if total_requests > 0
        else 0.0
    )

    return {
        "total_requests": total_requests,
        "escalated_requests": escalated_requests,
        "non_escalated_requests": non_escalated_requests,
        "escalation_rate": round(
            escalation_rate,
            2,
        ),
    }


@router.get(
    "/classifier/status",
    response_model=ClassifierStatusResponse,
)
def get_classifier_status():
    return complexity_service.get_model_status()


@router.get("/classifier/report")
def get_classifier_report():
    return complexity_service.classification_report


@router.post(
    "/classifier/retrain",
    response_model=ClassifierRetrainResponse,
)
def retrain_classifier():
    try:
        status = complexity_service.retrain()
    except Exception as exc:
        logger.exception("Classifier retraining failed")
        raise HTTPException(
            status_code=500,
            detail="Classifier retraining failed.",
        ) from exc

    return {
        "status": "retrained",
        **{
            key: status[key]
            for key in (
                "model_type",
                "training_samples",
                "test_samples",
                "accuracy",
                "classes",
            )
        },
    }


def _persist_and_build_offline_response(
    *,
    db: Session,
    current_user: User,
    request: CompletionRequest,
    request_id: str,
    complexity: str,
    confidence: float,
    required_tier: int,
    gen_settings: dict,
    active_conversation,
    output: str,
    provider_name: str,
    model_name: str,
    response_source: str,
    response_type: str,
    routing_reason: str,
    fallback_used: bool,
    fallback_reason: str | None,
    attempted_models: list[dict],
    latency_ms: int,
    input_tokens: int = 0,
    output_tokens: int = 0,
    kb_match: KnowledgeMatch | None = None,
) -> dict:
    """Persist and format a local knowledge base or local Ollama response."""
    record = CompletionRecord(
        user_id=current_user.id,
        request_id=request_id,
        prompt=request.prompt,
        output=output,
        complexity=complexity,
        confidence=confidence,
        required_tier=required_tier,
        provider=provider_name,
        model=model_name,
        quality_tier=required_tier,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost=0.0,
        actual_cost=0.0,
        latency_ms=latency_ms,
        quality_score=None,
        verification_status="stored_reference" if kb_match else "local_model",
        verification_method="offline_kb" if kb_match else "local_ollama",
        primary_provider=provider_name,
        primary_model=model_name,
        final_provider=provider_name,
        final_model=model_name,
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        quality_escalated=False,
        initial_model=model_name,
        initial_quality_score=None,
        final_quality_score=None,
        escalation_reason=None,
        escalated=False,
        routing_reason=routing_reason,
        response_source=response_source,
        response_type=response_type,
        operating_mode=request.operating_mode,
        knowledge_record_id=kb_match.record_id if kb_match else None,
        knowledge_confidence=kb_match.confidence if kb_match else None,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    if active_conversation is None:
        active_conversation = get_or_create_conversation_for_turn(
            db=db,
            user_id=current_user.id,
            conversation_id=None,
            first_prompt=request.prompt,
        )
    save_conversation_turn(
        db=db,
        conversation=active_conversation,
        user_id=current_user.id,
        user_prompt=request.prompt,
        assistant_output=output,
        request_id=request_id,
        provider=provider_name,
        model=model_name,
        complexity=complexity,
    )

    return {
        "request_id": request_id,
        "conversation_id": active_conversation.id,
        "output": output,
        "complexity": complexity,
        "confidence": confidence,
        "required_tier": required_tier,
        "model": model_name,
        "provider": provider_name,
        "quality_tier": required_tier,
        "routing_reason": routing_reason,
        "estimated_cost": 0.0,
        "baseline_cost": 0.0,
        "actual_cost": 0.0,
        "cost_status": "verified",
        "latency_ms": latency_ms,
        "quality_score": None,
        "verification_status": "stored_reference" if kb_match else "local_model",
        "verification_method": "offline_kb" if kb_match else "local_ollama",
        "quality": None,
        "routing": {
            "primary_provider": provider_name,
            "primary_model": model_name,
            "final_provider": provider_name,
            "final_model": model_name,
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
            "quality_escalated": False,
            "initial_model": model_name,
            "initial_quality_score": 0.0,
            "final_quality_score": 0.0,
            "escalation_reason": None,
            "attempted_models": attempted_models,
        },
        "escalated": False,
        "generation_settings": {
            "mode": str(gen_settings["mode"]),
            "temperature": float(gen_settings["temperature"]),
            "max_tokens": int(gen_settings["max_tokens"]),
        },
        "inference_time_ms": latency_ms,
        "bleu_score": None,
        "perplexity_score": None,
        "perplexity_status": "not_evaluated",
        "perplexity_model": None,
        "perplexity_evaluation_time_ms": None,
        "hallucination_rate": None,
        "rouge_score": None,
        "evaluation": None,
        "response_source": response_source,
        "response_type": response_type,
        "operating_mode": request.operating_mode,
        "api_required": False,
        "knowledge_record_id": kb_match.record_id if kb_match else None,
        "knowledge_confidence": kb_match.confidence if kb_match else None,
        "knowledge_source_pdf": kb_match.source_pdf if kb_match else None,
        "knowledge_source_page": kb_match.source_page if kb_match else None,
    }


@router.post(
    "/completions",
    response_model=CompletionResponse,
    dependencies=[Depends(rate_limit_completions)],
)
def create_completion(
    request: CompletionRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    request_id = str(uuid.uuid4())

    # -------------------------------------------------
    # User routing config, BYOK credentials & conversation context
    # -------------------------------------------------
    routing_config = router_service.get_user_routing_config(db, current_user.id)
    credentials_map = get_user_credentials_map(db, current_user.id)
    user_secrets = [
        s
        for creds in credentials_map.values()
        for s in (creds.api_key, creds.account_id)
        if s
    ]

    active_conversation = None
    if request.conversation_id:
        active_conversation = get_user_conversation(
            db,
            current_user.id,
            request.conversation_id,
        )
        if active_conversation is None:
            raise HTTPException(
                status_code=404,
                detail="Conversation not found.",
            )
        llm_messages = build_llm_messages(
            db=db,
            conversation_id=active_conversation.id,
            user_id=current_user.id,
            new_prompt=request.prompt,
        )
    else:
        llm_messages = [{"role": "user", "content": request.prompt}]

    # -------------------------------------------------
    # 1. Analyze prompt complexity
    # -------------------------------------------------

    complexity_result = complexity_service.analyze(
        request.prompt
    )

    complexity = str(
        complexity_result["complexity"]
    )

    confidence = float(
        complexity_result["confidence"]
    )

    # -------------------------------------------------
    # 2. Determine generation settings
    # -------------------------------------------------

    gen_settings = (
        generation_settings_service.resolve_generation_settings(
            complexity=complexity,
            generation_mode=request.generation_mode,
            manual_temperature=request.temperature,
            manual_max_tokens=request.max_tokens,
        )
    )
    resolved_temperature = float(gen_settings["temperature"])
    resolved_max_tokens = int(gen_settings["max_tokens"])
    tier_map = {"simple": 1, "moderate": 2, "complex": 3}
    mode_required_tier = tier_map.get(complexity, 1)

    # -------------------------------------------------
    # 2b. Operating Mode: DEMO or OFFLINE (no external API calls)
    # -------------------------------------------------
    if request.operating_mode in ("demo", "offline"):
        kb_start = time.perf_counter()
        kb_match = offline_knowledge_service.search(request.prompt, db=db)
        kb_latency_ms = max(1, int((time.perf_counter() - kb_start) * 1000))

        if kb_match is not None:
            src = "demo_knowledge_base" if request.operating_mode == "demo" else "local_knowledge_base"
            reason = (
                f"Demo Mode: served stored reference answer ({kb_match.record_id}, match={kb_match.match_type}, confidence={kb_match.confidence:.2f})."
                if request.operating_mode == "demo"
                else f"Offline Mode: served stored reference answer ({kb_match.record_id}, match={kb_match.match_type}, confidence={kb_match.confidence:.2f})."
            )
            return _persist_and_build_offline_response(
                db=db,
                current_user=current_user,
                request=request,
                request_id=request_id,
                complexity=complexity,
                confidence=confidence,
                required_tier=mode_required_tier,
                gen_settings=gen_settings,
                active_conversation=active_conversation,
                output=kb_match.reference_answer,
                provider_name="local_knowledge_base",
                model_name="oracto-offline-kb-v1",
                response_source=src,
                response_type="stored_reference_answer",
                routing_reason=reason,
                fallback_used=False,
                fallback_reason=None,
                attempted_models=[],
                latency_ms=kb_latency_ms,
                kb_match=kb_match,
            )

        if request.operating_mode == "offline":
            ollama_ok, local_model = check_local_ollama_available()
            if ollama_ok and local_model:
                try:
                    local_res = generate_with_local_ollama(
                        prompt=request.prompt,
                        model=local_model,
                        messages=llm_messages,
                    )
                    return _persist_and_build_offline_response(
                        db=db,
                        current_user=current_user,
                        request=request,
                        request_id=request_id,
                        complexity=complexity,
                        confidence=confidence,
                        required_tier=mode_required_tier,
                        gen_settings=gen_settings,
                        active_conversation=active_conversation,
                        output=local_res["output"],
                        provider_name="ollama",
                        model_name=local_model,
                        response_source="local_ollama",
                        response_type="local_model_generation",
                        routing_reason=f"Offline Mode: generated locally via Ollama ({local_model}).",
                        fallback_used=True,
                        fallback_reason="No offline knowledge match; used local Ollama model.",
                        attempted_models=[],
                        latency_ms=int(local_res.get("provider_latency_ms", 0)),
                        input_tokens=int(local_res.get("input_tokens", 0)),
                        output_tokens=int(local_res.get("output_tokens", 0)),
                    )
                except Exception as exc:
                    logger.warning("Local Ollama generation failed in offline mode: %s", exc)

        raise HTTPException(
            status_code=503,
            detail={
                "message": (
                    "Demo Mode only supports the 30 stored reference prompts."
                    if request.operating_mode == "demo"
                    else "Offline Mode: no matching stored knowledge found and no local Ollama model is available."
                ),
                "required_tier": mode_required_tier,
                "attempted_models": [],
            },
        )

    # -------------------------------------------------
    # 3. Select primary model (AUTO mode)
    # -------------------------------------------------

    try:
        routing = router_service.get_routing_decision(
            complexity=complexity,
            confidence=confidence,
            config=routing_config,
            credentials_map=credentials_map,
        )
    except NoEligibleProviderError as exc:
        # AUTO mode recovery: try offline knowledge base, then local Ollama
        kb_start = time.perf_counter()
        kb_match = offline_knowledge_service.search(request.prompt, db=db)
        if kb_match is not None:
            kb_latency_ms = max(1, int((time.perf_counter() - kb_start) * 1000))
            return _persist_and_build_offline_response(
                db=db,
                current_user=current_user,
                request=request,
                request_id=request_id,
                complexity=complexity,
                confidence=confidence,
                required_tier=exc.required_tier,
                gen_settings=gen_settings,
                active_conversation=active_conversation,
                output=kb_match.reference_answer,
                provider_name="local_knowledge_base",
                model_name="oracto-offline-kb-v1",
                response_source="local_knowledge_base",
                response_type="stored_reference_answer",
                routing_reason=(
                    f"Automatic offline recovery: no cloud provider available; "
                    f"served stored reference answer ({kb_match.record_id})."
                ),
                fallback_used=True,
                fallback_reason="No eligible cloud provider configured; Local Knowledge Base fallback activated.",
                attempted_models=exc.checked_models,
                latency_ms=kb_latency_ms,
                kb_match=kb_match,
            )

        ollama_ok, local_model = check_local_ollama_available()
        if ollama_ok and local_model:
            try:
                local_res = generate_with_local_ollama(
                    prompt=request.prompt,
                    model=local_model,
                    messages=llm_messages,
                )
                return _persist_and_build_offline_response(
                    db=db,
                    current_user=current_user,
                    request=request,
                    request_id=request_id,
                    complexity=complexity,
                    confidence=confidence,
                    required_tier=exc.required_tier,
                    gen_settings=gen_settings,
                    active_conversation=active_conversation,
                    output=local_res["output"],
                    provider_name="ollama",
                    model_name=local_model,
                    response_source="local_ollama",
                    response_type="local_model_generation",
                    routing_reason=f"Automatic offline recovery: generated locally via Ollama ({local_model}).",
                    fallback_used=True,
                    fallback_reason="No cloud provider configured; local Ollama fallback used.",
                    attempted_models=exc.checked_models,
                    latency_ms=int(local_res.get("provider_latency_ms", 0)),
                    input_tokens=int(local_res.get("input_tokens", 0)),
                    output_tokens=int(local_res.get("output_tokens", 0)),
                )
            except Exception as local_exc:
                logger.warning("Local Ollama recovery failed: %s", local_exc)

        raise HTTPException(
            status_code=503,
            detail={
                "message": (
                    f"{str(exc)} Configure your API keys to use this provider."
                ),
                "required_tier": exc.required_tier,
                "attempted_models": exc.checked_models,
            },
        ) from exc

    primary_provider = routing[
        "selected_provider"
    ]

    primary_model = routing[
        "selected_model"
    ]

    required_tier = routing[
        "required_tier"
    ]

    routing_reason = routing[
        "reason"
    ]

    # -------------------------------------------------
    # 4. Find primary model configuration
    # -------------------------------------------------

    primary_config = next(
        model
        for model in model_service.get_enabled_models()
        if (
            model.provider == primary_provider
            and model.model_id == primary_model
        )
    )

    # -------------------------------------------------
    # 5. Build valid fallback list
    # -------------------------------------------------

    fallback_models = [
        model
        for model in routing["available_models"]
        if (
            model.provider != primary_provider
            or model.model_id != primary_model
        )
    ]

    models_to_try = [
        primary_config,
        *fallback_models,
    ]

    # -------------------------------------------------
    # 6. Generate response
    # -------------------------------------------------

    result = None
    final_model_config = None
    request_started_at = None
    latency_ms = 0

    attempted_models = []
    fallback_reason = None

    def mark_provider_request_start() -> None:
        nonlocal request_started_at
        if request_started_at is None:
            request_started_at = time.perf_counter()

    for model_idx, model_config in enumerate(models_to_try):
        if circuit_breaker.is_open(current_user.id, model_config.provider):
            attempted_models.append(
                {
                    "provider": model_config.provider,
                    "model": model_config.model_id,
                    "quality_tier": model_config.quality_tier,
                    "status": "failed",
                    "error_type": "CircuitOpen",
                    "error_message": f"Circuit breaker temporarily open for {model_config.provider}.",
                }
            )
            continue

        # Only retry transiently on the last provider; otherwise fail over immediately
        per_provider_retries = 1 if model_idx == len(models_to_try) - 1 else 0

        try:
            result = execute_with_bounded_retry(
                lambda mc=model_config: provider_service.generate(
                    provider=mc.provider,
                    model=mc.model_id,
                    prompt=request.prompt,
                    temperature=resolved_temperature,
                    max_tokens=resolved_max_tokens,
                    on_request_start=mark_provider_request_start,
                    credentials=credentials_map.get(mc.provider),
                    messages=llm_messages,
                ),
                max_retries=per_provider_retries,
            )
            circuit_breaker.record_success(current_user.id, model_config.provider)

            # Spans the first provider request through this response, including retries.
            if request_started_at is not None:
                latency_ms = int(
                    (
                        result["_response_received_at"]
                        - request_started_at
                    )
                    * 1000
                )
            final_model_config = model_config
            attempted_models.append(
                {
                    "provider": model_config.provider,
                    "model": model_config.model_id,
                    "quality_tier": model_config.quality_tier,
                    "status": "succeeded",
                    "error_type": None,
                }
            )
            break

        except Exception as exc:
            err_cat = classify_provider_error(exc)
            circuit_breaker.record_failure(current_user.id, model_config.provider, err_cat)
            if request_started_at is not None:
                latency_ms = int(
                    (time.perf_counter() - request_started_at)
                    * 1000
                )

            error_message = provider_service.describe_error(
                exc,
                extra_secrets=user_secrets,
            )
            logger.warning(
                "[ProviderCheck] %s / %s -> generation failed (%s/%s): %s",
                model_config.provider,
                model_config.model_id,
                type(exc).__name__,
                err_cat,
                error_message,
            )
            attempted_models.append(
                {
                    "provider": model_config.provider,
                    "model": model_config.model_id,
                    "quality_tier": model_config.quality_tier,
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "error_message": error_message,
                }
            )

    # -------------------------------------------------
    # 6. No valid model available -> Offline Knowledge & Local Ollama Recovery
    # -------------------------------------------------

    if (
        result is None
        or final_model_config is None
    ):
        kb_start = time.perf_counter()
        kb_match = offline_knowledge_service.search(request.prompt, db=db)
        if kb_match is not None:
            kb_latency_ms = max(1, int((time.perf_counter() - kb_start) * 1000))
            return _persist_and_build_offline_response(
                db=db,
                current_user=current_user,
                request=request,
                request_id=request_id,
                complexity=complexity,
                confidence=confidence,
                required_tier=required_tier,
                gen_settings=gen_settings,
                active_conversation=active_conversation,
                output=kb_match.reference_answer,
                provider_name="local_knowledge_base",
                model_name="oracto-offline-kb-v1",
                response_source="local_knowledge_base",
                response_type="stored_reference_answer",
                routing_reason=(
                    f"API failure recovery: all eligible providers failed; "
                    f"served stored reference answer ({kb_match.record_id}, confidence={kb_match.confidence:.2f})."
                ),
                fallback_used=True,
                fallback_reason="All eligible LLM providers failed; Local Knowledge Base fallback activated.",
                attempted_models=attempted_models,
                latency_ms=kb_latency_ms,
                kb_match=kb_match,
            )

        ollama_already_failed = any(
            a.get("provider") == "ollama" for a in attempted_models
        )
        if not ollama_already_failed:
            ollama_ok, local_model = check_local_ollama_available()
            if ollama_ok and local_model:
                try:
                    local_res = generate_with_local_ollama(
                        prompt=request.prompt,
                        model=local_model,
                        messages=llm_messages,
                    )
                    return _persist_and_build_offline_response(
                        db=db,
                        current_user=current_user,
                        request=request,
                        request_id=request_id,
                        complexity=complexity,
                        confidence=confidence,
                        required_tier=required_tier,
                        gen_settings=gen_settings,
                        active_conversation=active_conversation,
                        output=local_res["output"],
                        provider_name="ollama",
                        model_name=local_model,
                        response_source="local_ollama",
                        response_type="local_model_generation",
                        routing_reason=f"API failure recovery: generated locally via Ollama ({local_model}).",
                        fallback_used=True,
                        fallback_reason="All cloud providers failed; local Ollama fallback used.",
                        attempted_models=attempted_models,
                        latency_ms=int(local_res.get("provider_latency_ms", 0)),
                        input_tokens=int(local_res.get("input_tokens", 0)),
                        output_tokens=int(local_res.get("output_tokens", 0)),
                    )
                except Exception as local_exc:
                    logger.warning("Local Ollama recovery failed: %s", local_exc)

        failure_details = "; ".join(
            f"{attempt['provider']}/{attempt['model']}: "
            f"{attempt.get('error_message') or attempt['error_type']}"
            for attempt in attempted_models
        )

        raise HTTPException(
            status_code=503,
            detail={
                "message": (
                    f"No eligible LLM provider is available for "
                    f"complexity '{complexity}' (required tier "
                    f"{required_tier}). Configure your API keys to use this provider. "
                    f"Checked: {failure_details}"
                ),
                "required_tier": required_tier,
                "attempted_models": attempted_models,
            },
        )

    # -------------------------------------------------
    # 7. Technical fallback detection
    # -------------------------------------------------

    fallback_used = (
        (
            final_model_config.provider != primary_provider
            or final_model_config.model_id != primary_model
        )
        and bool(attempted_models)
        and any(
            attempt["status"] == "failed"
            for attempt in attempted_models[:-1]
        )
    )

    if fallback_used:
        fallback_reason = (
            "The primary provider failed; a tier-eligible fallback succeeded."
        )
        routing_reason = (
            routing_reason
            + " Primary provider failed; a tier-eligible fallback was used."
        )

    # -------------------------------------------------
    # 8. Calculate initial cost
    # -------------------------------------------------

    input_tokens = int(
        result.get(
            "input_tokens",
            0,
        )
    )

    output_tokens = int(
        result.get(
            "output_tokens",
            0,
        )
    )

    actual_cost = cost_service.calculate_cost(
        model=final_model_config,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
    # actual_cost is None when provider pricing is unverified (e.g. Cloudflare GLM).
    # It is stored as NULL in the DB and must NOT be used in savings calculations.
    cost_status = "unknown" if actual_cost is None else "verified"

    # -------------------------------------------------
    # 9. Initial quality verification
    # -------------------------------------------------

    user_gemini_key = (
        credentials_map["gemini"].api_key
        if "gemini" in credentials_map
        else None
    )
    quality_result = quality_service.verify(
        prompt=request.prompt,
        response=result["output"],
        gemini_api_key=user_gemini_key,
    )

    quality_score = float(
        quality_result["quality_score"]
    )

    verification_status = quality_result[
        "verification_status"
    ]
    verification_method = quality_result[
        "verification_method"
    ]
    initial_model = final_model_config.model_id
    initial_quality_score = quality_score
    final_quality_score = quality_score
    escalation_reason = None

    # -------------------------------------------------
    # 9b. Compute NLP metrics
    # -------------------------------------------------
    # reference= None because Oracto is a routing proxy and has no
    # ground-truth answers.  BLEU, ROUGE-L, and hallucination_rate are
    # therefore stored as NULL ("Not Evaluated").  Perplexity is also
    # NULL because none of the current providers expose token log-probs
    # ("Not Supported").  inference_time_ms is the provider's own
    # generation latency captured inside provider_service.

    reference_clean = (
        request.reference_answer.strip()
        if (request.reference_answer and request.reference_answer.strip())
        else None
    )

    nlp_metrics = metrics_service.compute_all(
        prompt=request.prompt,
        response=result["output"],
        provider_result=result,
        reference=reference_clean,
        log_probs=None,   # providers do not expose token log-probs
    )

    # -------------------------------------------------
    # 10. Quality-based escalation
    # -------------------------------------------------

    quality_escalated = False

    if routing_config.enable_escalation and quality_score < routing_config.quality_threshold:

        escalation_decision = (
            escalation_service.get_escalation_decision(
                quality_score=quality_score,
                current_model=final_model_config,
                config=routing_config,
            )
        )

        if escalation_decision[
            "should_escalate"
        ]:

            escalation_model = (
                escalation_service.get_escalation_model(
                    final_model_config
                )
            )

            if escalation_model is not None:

                escalation_generated = False
                try:
                    escalation_result = (
                        provider_service.generate(
                            provider=(
                                escalation_model.provider
                            ),
                            model=(
                                escalation_model.model_id
                            ),
                            prompt=request.prompt,
                            temperature=resolved_temperature,
                            max_tokens=resolved_max_tokens,
                            on_request_start=mark_provider_request_start,
                            credentials=credentials_map.get(
                                escalation_model.provider
                            ),
                            messages=llm_messages,
                        )
                    )
                    escalation_generated = True

                    attempted_models.append(
                        {
                            "provider": escalation_model.provider,
                            "model": escalation_model.model_id,
                            "quality_tier": escalation_model.quality_tier,
                            "status": "succeeded",
                            "error_type": None,
                        }
                    )
                    if request_started_at is not None:
                        latency_ms = int(
                            (
                                escalation_result[
                                    "_response_received_at"
                                ]
                                - request_started_at
                            )
                            * 1000
                        )

                    escalation_input_tokens = int(
                        escalation_result.get(
                            "input_tokens",
                            0,
                        )
                    )
                    escalation_output_tokens = int(
                        escalation_result.get(
                            "output_tokens",
                            0,
                        )
                    )
                    escalation_cost = cost_service.calculate_cost(
                        model=escalation_model,
                        input_tokens=escalation_input_tokens,
                        output_tokens=escalation_output_tokens,
                    )
                    if escalation_cost is None:
                        cost_status = "unknown"
                    elif actual_cost is not None:
                        actual_cost += escalation_cost
                    # If actual_cost is already None, adding any cost leaves total unknown.
                    input_tokens += escalation_input_tokens
                    output_tokens += escalation_output_tokens

                    escalation_quality = (
                        quality_service.verify(
                            prompt=request.prompt,
                            response=(
                                escalation_result[
                                    "output"
                                ]
                            ),
                            gemini_api_key=user_gemini_key,
                        )
                    )

                    escalation_quality_score = float(
                        escalation_quality[
                            "quality_score"
                        ]
                    )

                    quality_escalated = True
                    if escalation_quality_score >= quality_score:
                        result = escalation_result
                        final_model_config = escalation_model
                        quality_score = escalation_quality_score
                        verification_status = (
                            escalation_quality[
                                "verification_status"
                            ]
                        )
                        quality_result = escalation_quality
                        verification_method = (
                            escalation_quality[
                                "verification_method"
                            ]
                        )
                        final_quality_score = quality_score
                        escalation_reason = (
                            "Initial quality score was below the configured "
                            "threshold; the higher-tier response scored at "
                            "least as well and was selected."
                        )
                    else:
                        escalation_reason = (
                            "The higher-tier response scored lower; the "
                            "higher-scoring initial response was retained."
                        )

                    routing_reason += (
                        " Initial response was below the configured "
                        "quality threshold; a higher-tier response was "
                        "verified."
                    )

                except Exception as exc:
                    if escalation_generated:
                        attempted_models[-1]["status"] = (
                            "verification_failed"
                        )
                        attempted_models[-1]["error_type"] = (
                            type(exc).__name__
                        )
                    else:
                        attempted_models.append(
                            {
                                "provider": escalation_model.provider,
                                "model": escalation_model.model_id,
                                "quality_tier": escalation_model.quality_tier,
                                "status": "failed",
                                "error_type": type(exc).__name__,
                            }
                        )
                    if request_started_at is not None:
                        latency_ms = int(
                            (
                                time.perf_counter()
                                - request_started_at
                            )
                            * 1000
                        )
                    escalation_reason = (
                        "Higher-tier generation or verification failed; "
                        "the initial response was retained."
                    )
                    routing_reason = (
                        routing_reason
                        + " Higher-tier quality escalation failed; "
                        "the initial response was retained."
                    )
            else:
                escalation_reason = (
                    "No enabled higher-tier model was available."
                )
        else:
            escalation_reason = (
                "Quality escalation is disabled or no higher-tier model exists."
            )

    # -------------------------------------------------
    # 11. Final escalation state
    # -------------------------------------------------

    escalated = fallback_used or quality_escalated

    # Baseline cost uses the configured frontier benchmark model; estimated_cost is its
    # legacy SQLite/API storage field.
    # When actual_cost is None (unknown pricing), baseline_cost is still computed for
    # reference but savings/comparisons are suppressed.
    baseline_cost = cost_service.calculate_benchmark_cost(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )

    # -------------------------------------------------
    # 12. Save database record
    # -------------------------------------------------

    record = CompletionRecord(
        user_id=current_user.id,
        request_id=request_id,
        prompt=request.prompt,
        output=result["output"],
        complexity=complexity,
        confidence=confidence,
        required_tier=required_tier,
        provider=final_model_config.provider,
        model=final_model_config.model_id,
        quality_tier=final_model_config.quality_tier,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost=baseline_cost,
        actual_cost=actual_cost,          # NULL when pricing is unknown
        latency_ms=latency_ms,
        quality_score=quality_score,
        verification_status=verification_status,
        verification_method=verification_method,
        primary_provider=primary_provider,
        primary_model=primary_model,
        final_provider=final_model_config.provider,
        final_model=final_model_config.model_id,
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        quality_escalated=quality_escalated,
        initial_model=initial_model,
        initial_quality_score=initial_quality_score,
        final_quality_score=final_quality_score,
        escalation_reason=escalation_reason,
        escalated=escalated,
        routing_reason=routing_reason,
        bleu_score=nlp_metrics["bleu_score"],
        perplexity_score=nlp_metrics["perplexity_score"],
        hallucination_rate=nlp_metrics["hallucination_rate"],
        rouge_score=nlp_metrics["rouge_score"],
    )

    db.add(record)
    db.commit()
    db.refresh(record)

    # Save continuous conversation turn only after successful completion
    if active_conversation is None:
        active_conversation = get_or_create_conversation_for_turn(
            db=db,
            user_id=current_user.id,
            conversation_id=None,
            first_prompt=request.prompt,
        )
    save_conversation_turn(
        db=db,
        conversation=active_conversation,
        user_id=current_user.id,
        user_prompt=request.prompt,
        assistant_output=result["output"],
        request_id=request_id,
        provider=final_model_config.provider,
        model=final_model_config.model_id,
        complexity=complexity,
    )

    # -------------------------------------------------
    # 13. Optional NLP Evaluation (Playground & Reference Ground Truth)
    # -------------------------------------------------

    evaluation_detail = None
    if request.enable_evaluation or reference_clean:
        try:
            evaluation_detail = nlp_evaluation_service.evaluate_single(
                prompt=request.prompt,
                response=result["output"],
                reference=reference_clean,
                enable_judge=True,
            )
        except Exception as exc:
            logger.warning("Error evaluating completion: %s", exc)

    # -------------------------------------------------
    # 14. Return final response
    # -------------------------------------------------

    return {
        "request_id": request_id,
        "conversation_id": active_conversation.id,
        "output": result["output"],
        "complexity": complexity,
        "confidence": confidence,
        "required_tier": required_tier,
        "model": final_model_config.model_id,
        "provider": final_model_config.provider,
        "quality_tier": final_model_config.quality_tier,
        "routing_reason": routing_reason,
        "estimated_cost": baseline_cost,
        "baseline_cost": baseline_cost,
        "actual_cost": actual_cost,       # None when pricing is unknown
        "cost_status": cost_status,       # "verified" | "unknown"
        "latency_ms": latency_ms,
        "quality_score": quality_score,
        "verification_status": verification_status,
        "verification_method": verification_method,
        "quality": quality_result,
        "routing": {
            "primary_provider": primary_provider,
            "primary_model": primary_model,
            "final_provider": final_model_config.provider,
            "final_model": final_model_config.model_id,
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
            "quality_escalated": quality_escalated,
            "initial_model": initial_model,
            "initial_quality_score": initial_quality_score,
            "final_quality_score": final_quality_score,
            "escalation_reason": escalation_reason,
            "attempted_models": attempted_models,
        },
        "escalated": escalated,
        "generation_settings": gen_settings,
        "inference_time_ms": nlp_metrics["inference_time_ms"],
        "bleu_score": nlp_metrics["bleu_score"],
        "perplexity_score": nlp_metrics["perplexity_score"],
        "perplexity_status": nlp_metrics.get("perplexity_status", "not_evaluated"),
        "perplexity_model": nlp_metrics.get("perplexity_model", None),
        "perplexity_evaluation_time_ms": nlp_metrics.get("perplexity_evaluation_time_ms", None),
        "hallucination_rate": nlp_metrics["hallucination_rate"],
        "rouge_score": nlp_metrics["rouge_score"],
        "evaluation": evaluation_detail.model_dump() if evaluation_detail else None,
    }