"""
Oracto Benchmark Service
========================
Runs NLP benchmarks against available providers using the user's real
request history when available, falling back to the built-in dataset.

For each benchmark item:
  - prompt   = the original user prompt from completion_records
  - reference = the stored LLM output from that same record
    (re-run the same prompt → compare new output against previous output)

This measures consistency and quality drift over real traffic rather than
testing against toy factual questions.

Perplexity note
---------------
Gemini (OpenAI-compat), Claude (OpenAI-compat) and Ollama /api/generate
all return only the final text — no per-token log-probabilities.
True perplexity (PP = exp(-1/N * Σ log p_i)) requires those values.
We use a local DistilGPT-2 scorer as an independent evaluation model.
"""
from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime

from app.services.api_key_service import get_user_credentials_map
from app.services.benchmark_dataset import BENCHMARK_DATASET
from app.services.metrics_service import (
    compute_bleu,
    compute_hallucination_rate,
    compute_rouge_l,
)
from app.services.perplexity_service import perplexity_service
from app.services.provider_service import provider_service

logger = logging.getLogger(__name__)

# Minimum real requests needed before we prefer them over fixed dataset
_MIN_REAL_REQUESTS = 5
# How many real prompts to sample per benchmark run
_SAMPLE_SIZE = 10

# ---------------------------------------------------------------------------
# Provider candidates — tried in order; first available is used.
# ---------------------------------------------------------------------------
_PROVIDER_CANDIDATES = [
    {"provider": "groq", "model": "qwen/qwen3.8-27b"},
    {"provider": "openai", "model": "gpt-4o-mini"},
    {"provider": "gemini", "model": "gemini-3.8-flash"},
    {"provider": "claude", "model": "claude-sonnet-4-6"},
    {"provider": "cloudflare", "model": "@cf/zai-org/glm-4.7-flash"},
    {"provider": "ollama", "model": "llama3.2:3b"},
]


def _get_available_providers(credentials_map: dict | None = None) -> list[dict]:
    """Return all configured/reachable provider+model candidates in priority order."""
    available: list[dict] = []
    for candidate in _PROVIDER_CANDIDATES:
        creds = (
            credentials_map.get(candidate["provider"])
            if credentials_map is not None
            else None
        )
        ok, _msg = provider_service.check_availability(
            candidate["provider"],
            candidate["model"],
            credentials=creds,
        )
        if ok:
            available.append(candidate)
    return available


def _pick_provider() -> dict | None:
    """Return the first provider+model that is reachable."""
    available = _get_available_providers()
    if available:
        candidate = available[0]
        logger.info(
            "Benchmark using provider=%s model=%s",
            candidate["provider"],
            candidate["model"],
        )
        return candidate
    return None


def _build_dataset_from_history(db, user_id: int | None) -> list[dict]:
    """
    Pull up to _SAMPLE_SIZE recent completion records for this user and
    build a benchmark dataset from them.

    - prompt    = the original user prompt
    - reference = the stored LLM output (we re-run the same prompt and
                  measure how close the new answer is to the previous one)
    - category  = mapped from complexity field (simple/moderate/complex)

    Returns an empty list when the DB has fewer than _MIN_REAL_REQUESTS
    records so the caller can fall back to the fixed dataset.
    """
    if db is None:
        return []

    try:
        from app.models.database_models import CompletionRecord

        query = db.query(CompletionRecord)
        if user_id is not None:
            query = query.filter(CompletionRecord.user_id == user_id)

        records = (
            query.order_by(CompletionRecord.created_at.desc())
            .limit(_SAMPLE_SIZE)
            .all()
        )

        if len(records) < _MIN_REAL_REQUESTS:
            logger.info(
                "Only %d real requests found (need %d); using fixed benchmark dataset.",
                len(records),
                _MIN_REAL_REQUESTS,
            )
            return []

        dataset = []
        for idx, rec in enumerate(records, start=1):
            prompt = (rec.prompt or "").strip()
            reference = (rec.output or "").strip()
            if not prompt or not reference:
                continue

            # Map complexity to category label
            complexity = (rec.complexity or "simple").lower()
            if complexity in ("complex", "hard"):
                category = "complex"
            elif complexity in ("moderate", "medium"):
                category = "moderate"
            else:
                category = "simple"

            dataset.append(
                {
                    "id": idx,
                    "category": category,
                    "prompt": prompt,
                    "reference": reference,
                }
            )

        logger.info(
            "Built benchmark dataset from %d real user requests.", len(dataset)
        )
        return dataset

    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to load real request history: %s", exc)
        return []


def run_benchmark(db=None, user_id: int | None = None) -> dict:
    """
    Execute the full benchmark and return a results dict ready to be
    persisted by the caller (benchmark API route).

    Dataset priority:
      1. Real user request history (last _SAMPLE_SIZE prompts from DB)
         — reference = the previously stored LLM output for that prompt
      2. Fixed BENCHMARK_DATASET fallback (used when fewer than
         _MIN_REAL_REQUESTS records exist)

    Returns
    -------
    dict with keys:
      run_id              str
      provider            str
      model               str
      started_at          datetime
      completed_at        datetime
      total_items         int
      completed_items     int
      failed_items        int
      avg_inference_ms    float
      avg_bleu            float | None
      avg_rouge_l         float | None
      avg_hallucination   float | None
      perplexity_score    float | None
      per_item_results    list[dict]
      error               str | None
    """
    run_id = str(uuid.uuid4())
    started_at = datetime.utcnow()

    # ── Choose dataset: real history preferred over fixed prompts ──────────
    dataset = _build_dataset_from_history(db, user_id)
    dataset_source = "real_requests"
    if not dataset:
        dataset = BENCHMARK_DATASET
        dataset_source = "fixed_dataset"
    logger.info("Benchmark dataset source: %s (%d items)", dataset_source, len(dataset))

    credentials_map = (
        get_user_credentials_map(db, user_id)
        if (db is not None and user_id is not None)
        else None
    )
    available_candidates = _get_available_providers(credentials_map=credentials_map)
    if not available_candidates:
        return {
            "run_id": run_id,
            "provider": "none",
            "model": "none",
            "started_at": started_at,
            "completed_at": datetime.utcnow(),
            "total_items": len(dataset),
            "completed_items": 0,
            "failed_items": len(dataset),
            "avg_inference_ms": None,
            "avg_bleu": None,
            "avg_rouge_l": None,
            "avg_hallucination": None,
            "perplexity_score": None,
            "per_item_results": [],
            "error": "No provider available. Configure an API key in backend/.env.",
        }

    prov = available_candidates[0]["provider"]
    model = available_candidates[0]["model"]
    per_item: list[dict] = []

    for cand_idx, candidate in enumerate(available_candidates):
        prov = candidate["provider"]
        model = candidate["model"]
        per_item = []
        aborted_early = False
        logger.info("Benchmark attempting provider=%s model=%s", prov, model)

        for item_idx, item in enumerate(dataset):
            prompt = item["prompt"]
            reference = item["reference"]
            try:
                t0 = time.perf_counter()
                result = provider_service.generate(
                    provider=prov,
                    model=model,
                    prompt=prompt,
                    temperature=0.0,
                    max_tokens=300,
                    credentials=(
                        credentials_map.get(prov)
                        if credentials_map is not None
                        else None
                    ),
                )
                inference_ms = int((time.perf_counter() - t0) * 1000)

                response = result.get("output", "").strip()
                if not response:
                    raise ValueError("Empty response from provider")

                bleu = compute_bleu(response, reference)
                rouge = compute_rouge_l(response, reference)
                hallucination = compute_hallucination_rate(response, reference)

                # Local Scorer Perplexity (DistilGPT-2)
                ppl_res = perplexity_service.compute_perplexity(response)
                perplexity = ppl_res.score

                per_item.append(
                    {
                        "id": item["id"],
                        "category": item["category"],
                        "prompt": prompt,
                        "reference": reference,
                        "response": response,
                        "inference_ms": inference_ms,
                        "bleu": bleu,
                        "rouge_l": rouge,
                        "hallucination_rate": hallucination,
                        "perplexity": perplexity,
                        "perplexity_status": ppl_res.status,
                        "perplexity_model": ppl_res.model,
                        "perplexity_evaluation_time_ms": ppl_res.evaluation_time_ms,
                        "error": None,
                    }
                )
                logger.info(
                    "Benchmark item %d done — bleu=%.4f rouge=%.4f hall=%.4f ppl=%s inf=%dms",
                    item["id"],
                    bleu or 0,
                    rouge or 0,
                    hallucination or 0,
                    f"{perplexity:.2f}" if perplexity is not None else "N/A",
                    inference_ms,
                )

            except Exception as exc:  # noqa: BLE001
                logger.warning("Benchmark item %d failed (%s/%s): %s", item["id"], prov, model, exc)
                per_item.append(
                    {
                        "id": item["id"],
                        "category": item["category"],
                        "prompt": prompt,
                        "reference": reference,
                        "response": None,
                        "inference_ms": None,
                        "bleu": None,
                        "rouge_l": None,
                        "hallucination_rate": None,
                        "perplexity": None,
                        "perplexity_status": "skipped",
                        "perplexity_model": "distilgpt2",
                        "perplexity_evaluation_time_ms": None,
                        "error": str(exc),
                    }
                )
                # If the first item fails and we have another provider candidate,
                # fail fast and fall back to the next configured provider.
                if item_idx == 0 and cand_idx < len(available_candidates) - 1:
                    logger.info(
                        "Falling back from %s/%s to next available benchmark provider...",
                        prov,
                        model,
                    )
                    aborted_early = True
                    break

        if not aborted_early:
            break

    # Aggregate — only over successfully completed items
    completed = [r for r in per_item if r["error"] is None]
    failed = [r for r in per_item if r["error"] is not None]

    def _avg(key: str) -> float | None:
        vals = [r[key] for r in completed if r.get(key) is not None]
        return round(sum(vals) / len(vals), 6) if vals else None

    ppl_avg = _avg("perplexity")
    ppl_eval_time = _avg("perplexity_evaluation_time_ms")
    run_error = (
        failed[0]["error"]
        if len(completed) == 0 and failed
        else None
    )

    return {
        "run_id": run_id,
        "provider": prov,
        "model": model,
        "started_at": started_at,
        "completed_at": datetime.utcnow(),
        "total_items": len(dataset),
        "completed_items": len(completed),
        "failed_items": len(failed),
        "avg_inference_ms": _avg("inference_ms"),
        "avg_bleu": _avg("bleu"),
        "avg_rouge_l": _avg("rouge_l"),
        "avg_hallucination": _avg("hallucination_rate"),
        "perplexity_score": ppl_avg,
        "perplexity_status": "evaluated" if ppl_avg is not None else "not_evaluated",
        "perplexity_model": "distilgpt2",
        "perplexity_evaluation_time_ms": ppl_eval_time,
        "per_item_results": per_item,
        "error": run_error,
    }


benchmark_service = type("BenchmarkService", (), {"run": staticmethod(run_benchmark)})()
