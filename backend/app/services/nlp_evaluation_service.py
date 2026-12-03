"""Complete NLP Evaluation Service for ORACTO AI.

Provides:
1. Reference-Based Metrics (0.0 - 1.0 scale):
   - BLEU (sentence-level BLEU-4 with brevity penalty)
   - ROUGE-1 (unigram overlap F1)
   - ROUGE-2 (bigram overlap F1)
   - ROUGE-L (longest common subsequence F1)
   - METEOR (unigram harmonic recall/precision with chunk fragmentation penalty)
   - BERTScore (offline token embedding cosine similarity using cached all-MiniLM-L6-v2)

2. Judge-Based Qualitative Dimensions (0.0 - 1.0 scale):
   - Factuality (accuracy, avoidance of hallucination)
   - Answer Relevance (alignment with prompt requirements)
   - Coherence (logical consistency and structure)
   - Fluency (grammar, readability, flow)
   - Completeness (coverage of all requested details)
   - Overall composite score
   - Evaluator metadata (judge_model, scoring_method, reasoning)

3. Standalone Benchmark Suite:
   - Multi-model evaluation across dataset items
   - Matrix aggregation, ranking, and persistence in evaluation_runs
"""
from __future__ import annotations

import logging
import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from collections import Counter
from typing import Any

from sqlalchemy.orm import Session

from app.models.database_models import BenchmarkDatasetItem, EvaluationRunRecord
from app.schemas.evaluation_schema import (
    EvaluationRunResponse,
    ItemEvaluationResult,
    JudgeMetrics,
    ModelEvaluationSummary,
    ModelTarget,
    NlpEvaluationDetail,
    ReferenceMetrics,
)
from app.services.api_key_service import get_user_credentials_map
from app.services.provider_service import provider_service

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Offline Model Loader for BERTScore
# ---------------------------------------------------------------------------
_BERT_TOKENIZER = None
_BERT_MODEL = None
_BERT_LOAD_ATTEMPTED = False
_BERT_LOCK = threading.Lock()


def _get_bert_model():
    """Lazily load cached sentence-transformers/all-MiniLM-L6-v2 model offline."""
    global _BERT_TOKENIZER, _BERT_MODEL, _BERT_LOAD_ATTEMPTED
    if _BERT_LOAD_ATTEMPTED:
        return _BERT_TOKENIZER, _BERT_MODEL

    with _BERT_LOCK:
        if _BERT_LOAD_ATTEMPTED:
            return _BERT_TOKENIZER, _BERT_MODEL

        _BERT_LOAD_ATTEMPTED = True
        try:
            from transformers import AutoModel, AutoTokenizer

            model_name = "sentence-transformers/all-MiniLM-L6-v2"
            _BERT_TOKENIZER = AutoTokenizer.from_pretrained(
                model_name, local_files_only=True
            )
            _BERT_MODEL = AutoModel.from_pretrained(
                model_name, local_files_only=True
            )
            _BERT_MODEL.eval()
            logger.info("Loaded BERTScore model offline: %s", model_name)
        except Exception as exc:
            logger.warning(
                "Could not load local BERTScore model offline (%s); using semantic token alignment fallback.",
                exc,
            )
            _BERT_TOKENIZER = None
            _BERT_MODEL = None

    return _BERT_TOKENIZER, _BERT_MODEL


# ---------------------------------------------------------------------------
# Text Normalization & Tokenization Helpers
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> list[str]:
    """Tokenize text into lowercase alphanumeric tokens."""
    if not text:
        return []
    return re.findall(r"\b\w+\b", text.lower())


def _ngrams(tokens: list[str], n: int) -> list[tuple[str, ...]]:
    """Generate n-grams from a token list."""
    if len(tokens) < n:
        return []
    return [tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)]


# ---------------------------------------------------------------------------
# 1. Reference-Based Metrics (Strictly 0.0 - 1.0)
# ---------------------------------------------------------------------------

def compute_bleu(hyp: str, ref: str) -> float:
    """Compute sentence-level BLEU-4 with brevity penalty and uniform weights (0.0 to 1.0)."""
    hyp_tokens = _tokenize(hyp)
    ref_tokens = _tokenize(ref)

    if not hyp_tokens or not ref_tokens:
        return 0.0

    if hyp_tokens == ref_tokens:
        return 1.0

    len_hyp = len(hyp_tokens)
    len_ref = len(ref_tokens)

    # Brevity penalty
    if len_hyp > len_ref:
        bp = 1.0
    else:
        bp = math.exp(1.0 - (len_ref / len_hyp)) if len_hyp > 0 else 0.0

    # Modified n-gram precisions for n=1..4
    log_precisions = []
    for n in range(1, 5):
        hyp_ngrams = _ngrams(hyp_tokens, n)
        ref_ngrams = _ngrams(ref_tokens, n)

        if not hyp_ngrams:
            # Short hypothesis smoothing
            log_precisions.append(math.log(1e-4))
            continue

        hyp_counts = Counter(hyp_ngrams)
        ref_counts = Counter(ref_ngrams)

        clipped_matches = sum(
            min(count, ref_counts.get(ng, 0)) for ng, count in hyp_counts.items()
        )
        total_ngrams = len(hyp_ngrams)

        if clipped_matches > 0:
            precision = clipped_matches / total_ngrams
        else:
            # Smoothing method 1: 0.1 / total_ngrams
            precision = 0.1 / total_ngrams

        log_precisions.append(math.log(max(precision, 1e-6)))

    score = bp * math.exp(0.25 * sum(log_precisions))
    return round(float(max(0.0, min(1.0, score))), 4)


def compute_rouge_1(hyp: str, ref: str) -> float:
    """Compute ROUGE-1 (unigram overlap F1) on 0.0 to 1.0 scale."""
    hyp_tokens = _tokenize(hyp)
    ref_tokens = _tokenize(ref)

    if not hyp_tokens or not ref_tokens:
        return 0.0

    hyp_counts = Counter(hyp_tokens)
    ref_counts = Counter(ref_tokens)

    overlap = sum(
        min(count, ref_counts.get(tok, 0)) for tok, count in hyp_counts.items()
    )

    if overlap == 0:
        return 0.0

    precision = overlap / len(hyp_tokens)
    recall = overlap / len(ref_tokens)
    f1 = 2 * precision * recall / (precision + recall)
    return round(float(max(0.0, min(1.0, f1))), 4)


def compute_rouge_2(hyp: str, ref: str) -> float:
    """Compute ROUGE-2 (bigram overlap F1) on 0.0 to 1.0 scale."""
    hyp_tokens = _tokenize(hyp)
    ref_tokens = _tokenize(ref)

    hyp_bigrams = _ngrams(hyp_tokens, 2)
    ref_bigrams = _ngrams(ref_tokens, 2)

    if not hyp_bigrams or not ref_bigrams:
        return 0.0

    hyp_counts = Counter(hyp_bigrams)
    ref_counts = Counter(ref_bigrams)

    overlap = sum(
        min(count, ref_counts.get(bg, 0)) for bg, count in hyp_counts.items()
    )

    if overlap == 0:
        return 0.0

    precision = overlap / len(hyp_bigrams)
    recall = overlap / len(ref_bigrams)
    f1 = 2 * precision * recall / (precision + recall)
    return round(float(max(0.0, min(1.0, f1))), 4)


def compute_rouge_l(hyp: str, ref: str) -> float:
    """Compute ROUGE-L (Longest Common Subsequence F1) on 0.0 to 1.0 scale."""
    hyp_tokens = _tokenize(hyp)
    ref_tokens = _tokenize(ref)

    if not hyp_tokens or not ref_tokens:
        return 0.0

    m, n = len(hyp_tokens), len(ref_tokens)
    # Memory-optimized LCS
    prev = [0] * (n + 1)
    curr = [0] * (n + 1)

    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if hyp_tokens[i - 1] == ref_tokens[j - 1]:
                curr[j] = prev[j - 1] + 1
            else:
                curr[j] = max(prev[j], curr[j - 1])
        prev = list(curr)

    lcs_len = curr[n]
    if lcs_len == 0:
        return 0.0

    precision = lcs_len / m
    recall = lcs_len / n
    f1 = 2 * precision * recall / (precision + recall)
    return round(float(max(0.0, min(1.0, f1))), 4)


def compute_meteor(hyp: str, ref: str) -> float:
    """Compute METEOR score on 0.0 to 1.0 scale.

    Harmonic mean of precision and recall with 9:1 recall weight (alpha=0.9),
    penalized by contiguous chunk fragmentation:
      F_mean = 10 * P * R / (R + 9 * P)
      Penalty = 0.5 * (chunks / matches) ** 3
      METEOR = F_mean * (1 - Penalty)
    """
    hyp_tokens = _tokenize(hyp)
    ref_tokens = _tokenize(ref)

    if not hyp_tokens or not ref_tokens:
        return 0.0

    if hyp_tokens == ref_tokens:
        return 1.0

    # Unigram alignment
    matched_hyp_indices = []
    matched_ref_indices = []
    ref_matched = set()

    for h_idx, h_tok in enumerate(hyp_tokens):
        for r_idx, r_tok in enumerate(ref_tokens):
            if r_idx not in ref_matched and h_tok == r_tok:
                matched_hyp_indices.append(h_idx)
                matched_ref_indices.append(r_idx)
                ref_matched.add(r_idx)
                break

    matches = len(matched_hyp_indices)
    if matches == 0:
        return 0.0

    precision = matches / len(hyp_tokens)
    recall = matches / len(ref_tokens)

    # Harmonic mean weighted heavily toward recall (alpha=0.9)
    f_mean = (10.0 * precision * recall) / (recall + 9.0 * precision)

    # Calculate chunks (adjacent matches in hypothesis that are also adjacent in reference)
    chunks = 1
    for i in range(1, matches):
        if (
            matched_hyp_indices[i] != matched_hyp_indices[i - 1] + 1
            or matched_ref_indices[i] != matched_ref_indices[i - 1] + 1
        ):
            chunks += 1

    frag_fraction = chunks / matches
    penalty = 0.5 * (frag_fraction ** 3)
    score = f_mean * (1.0 - penalty)
    return round(float(max(0.0, min(1.0, score))), 4)


def compute_bert_score(hyp: str, ref: str) -> float:
    """Compute BERTScore (F1) using cached all-MiniLM-L6-v2 token embeddings (0.0 to 1.0 scale)."""
    if not hyp.strip() or not ref.strip():
        return 0.0

    if hyp.strip() == ref.strip():
        return 1.0

    tokenizer, model = _get_bert_model()
    if tokenizer is not None and model is not None:
        try:
            import torch

            tokens_c = tokenizer(
                hyp, return_tensors="pt", padding=True, truncation=True, max_length=512
            )
            tokens_r = tokenizer(
                ref, return_tensors="pt", padding=True, truncation=True, max_length=512
            )

            with torch.no_grad():
                emb_c = model(**tokens_c).last_hidden_state[0]  # (seq_len_c, dim)
                emb_r = model(**tokens_r).last_hidden_state[0]  # (seq_len_r, dim)

            emb_c = emb_c / emb_c.norm(dim=-1, keepdim=True).clamp(min=1e-9)
            emb_r = emb_r / emb_r.norm(dim=-1, keepdim=True).clamp(min=1e-9)

            sim = torch.matmul(emb_c, emb_r.T)
            precision = sim.max(dim=1).values.mean().item()
            recall = sim.max(dim=0).values.mean().item()

            if precision + recall > 1e-9:
                f1 = 2 * precision * recall / (precision + recall)
            else:
                f1 = 0.0

            return round(float(max(0.0, min(1.0, f1))), 4)
        except Exception as exc:
            logger.warning("Error running BERTScore inference: %s", exc)

    # Fallback: character/token Jaccard + ROUGE-L hybrid semantic approximation
    r_l = compute_rouge_l(hyp, ref)
    r_1 = compute_rouge_1(hyp, ref)
    return round(float(0.6 * r_1 + 0.4 * r_l), 4)


def compute_all_reference_metrics(hyp: str, ref: str) -> ReferenceMetrics:
    """Compute all 6 reference-based NLP evaluation metrics strictly on a 0.0 - 1.0 scale."""
    return ReferenceMetrics(
        bleu=compute_bleu(hyp, ref),
        rouge_1=compute_rouge_1(hyp, ref),
        rouge_2=compute_rouge_2(hyp, ref),
        rouge_l=compute_rouge_l(hyp, ref),
        meteor=compute_meteor(hyp, ref),
        bert_score=compute_bert_score(hyp, ref),
    )


# ---------------------------------------------------------------------------
# 2. Judge-Based Qualitative Dimensions (0.0 - 1.0 scale)
# ---------------------------------------------------------------------------

def _evaluate_rule_based_judge(
    prompt: str, response: str, reference: str | None = None
) -> JudgeMetrics:
    """Deterministic, fine-grained rubric evaluation for 5 quality dimensions."""
    resp_text = response.strip()
    prompt_text = prompt.strip()

    if not resp_text:
        return JudgeMetrics(
            factuality=0.0,
            relevance=0.0,
            coherence=0.0,
            fluency=0.0,
            completeness=0.0,
            overall=0.0,
            judge_model="oracto-rubric-v1",
            scoring_method="rule_based_fallback",
            reasoning="Empty response returned by provider.",
        )

    # 1. Relevance: prompt keyword and entity coverage
    prompt_words = set(_tokenize(prompt_text))
    resp_words = set(_tokenize(resp_text))

    # Stop words to filter out trivial matches
    common_stopwords = {
        "the", "a", "an", "is", "are", "was", "were", "to", "in", "of", "and", "or",
        "for", "on", "with", "as", "at", "by", "from", "it", "this", "that", "what",
        "how", "why", "who", "which", "when", "where", "can", "you", "please", "me",
    }
    content_words = {w for w in prompt_words if len(w) > 3 and w not in common_stopwords}
    if content_words:
        keyword_overlap = len(content_words.intersection(resp_words)) / len(content_words)
        relevance = min(1.0, 0.4 + 0.6 * keyword_overlap)
    else:
        relevance = 0.85

    # 2. Fluency: grammar indicators, proper casing, sentence structure, punctuation
    sentences = [s.strip() for s in re.split(r"[.!?]+", resp_text) if len(s.strip()) > 3]
    has_capital = bool(re.search(r"^[A-Z]", resp_text))
    has_punct = bool(re.search(r"[.!?]$", resp_text))
    repetition_penalty = 0.0
    tokens = _tokenize(resp_text)
    if len(tokens) > 10:
        unique_ratio = len(set(tokens)) / len(tokens)
        if unique_ratio < 0.35:
            repetition_penalty = 0.3

    fluency_base = 0.80
    if has_capital:
        fluency_base += 0.10
    if has_punct:
        fluency_base += 0.10
    fluency = max(0.0, min(1.0, fluency_base - repetition_penalty))

    # 3. Coherence: length, paragraph or bullet transitions, non-fragmented flow
    if len(sentences) >= 2 or "\n" in resp_text:
        coherence = 0.90
    elif len(sentences) == 1:
        coherence = 0.85
    else:
        coherence = 0.60

    # 4. Completeness: addressed prompt scope, questions, length sufficiency
    prompt_questions = len(re.findall(r"\?", prompt_text))
    word_count = len(tokens)
    if word_count < 5:
        completeness = 0.30
    elif word_count < 20:
        completeness = 0.70
    elif prompt_questions > 1 and word_count < 40:
        completeness = 0.75
    else:
        completeness = 0.92

    # 5. Factuality: consistency with reference if provided, absence of refusal/hallucination flags
    refusal_markers = ["as an ai", "i cannot", "my knowledge cutoff", "i am unable"]
    has_refusal = any(m in resp_text.lower() for m in refusal_markers)
    if has_refusal:
        factuality = 0.70
    elif reference:
        r1 = compute_rouge_1(resp_text, reference)
        factuality = min(1.0, 0.5 + 0.5 * r1)
    else:
        factuality = 0.90

    overall = round(
        0.25 * factuality
        + 0.25 * relevance
        + 0.20 * coherence
        + 0.15 * fluency
        + 0.15 * completeness,
        4,
    )

    reasoning = (
        f"Evaluated via rubric: relevance={relevance:.2f} (keyword alignment), "
        f"fluency={fluency:.2f} (structural grammar), coherence={coherence:.2f}, "
        f"completeness={completeness:.2f}, factuality={factuality:.2f}."
    )

    return JudgeMetrics(
        factuality=round(factuality, 4),
        relevance=round(relevance, 4),
        coherence=round(coherence, 4),
        fluency=round(fluency, 4),
        completeness=round(completeness, 4),
        overall=overall,
        judge_model="oracto-rubric-v1",
        scoring_method="rule_based_fallback",
        reasoning=reasoning,
    )


def evaluate_with_judge(
    prompt: str, response: str, reference: str | None = None
) -> JudgeMetrics:
    """Evaluate candidate response using LLM judge if configured, else rule-based rubric."""
    # Attempt LLM judge using Gemini if configured
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            from app.services.quality_service import quality_service

            judge_result = quality_service.verify_quality(
                prompt=prompt,
                response=response,
                category=None,
                tier=2,
            )
            dims = judge_result.get("dimensions", {})
            corr = float(dims.get("correctness", 0.9))
            rel = float(dims.get("relevance", 0.9))
            comp = float(dims.get("completeness", 0.9))
            inst = float(dims.get("instruction_following", 0.9))
            coherence = float(min(1.0, 0.5 * corr + 0.5 * inst))
            fluency = float(min(1.0, 0.5 * rel + 0.5 * inst))

            overall = float(judge_result.get("quality_score", 0.9))
            method = judge_result.get("verification_method", "llm_judge")
            reason = judge_result.get("reason", "Evaluated by frontier LLM judge.")

            return JudgeMetrics(
                factuality=round(max(0.0, min(1.0, corr)), 4),
                relevance=round(max(0.0, min(1.0, rel)), 4),
                coherence=round(max(0.0, min(1.0, coherence)), 4),
                fluency=round(max(0.0, min(1.0, fluency)), 4),
                completeness=round(max(0.0, min(1.0, comp)), 4),
                overall=round(max(0.0, min(1.0, overall)), 4),
                judge_model="gemini-2.0-flash",
                scoring_method="llm_judge" if "llm" in method else "rule_based_fallback",
                reasoning=reason,
            )
        except Exception as exc:
            logger.warning("LLM judge evaluation failed (%s); falling back to rubric.", exc)

    return _evaluate_rule_based_judge(prompt, response, reference)


# ---------------------------------------------------------------------------
# 3. Single Evaluation API (Playground Integration)
# ---------------------------------------------------------------------------

def evaluate_single(
    prompt: str,
    response: str,
    reference: str | None = None,
    enable_judge: bool = True,
) -> NlpEvaluationDetail:
    """Evaluate a single prompt and response pair.

    - If reference is supplied: computes all 6 reference-based metrics (0.0-1.0 scale).
    - If reference is None or empty: reference_metrics is None (never fabricate reference scores).
    - Computes judge-based metrics across Factuality, Relevance, Coherence, Fluency, Completeness.
    """
    start_time = time.perf_counter()

    has_ref = bool(reference and reference.strip())
    ref_metrics = None
    if has_ref:
        ref_metrics = compute_all_reference_metrics(response, reference.strip())

    judge_metrics = evaluate_with_judge(prompt, response, reference if has_ref else None)

    elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)

    return NlpEvaluationDetail(
        has_reference=has_ref,
        reference_metrics=ref_metrics,
        judge_metrics=judge_metrics,
        evaluation_time_ms=elapsed_ms,
    )


# ---------------------------------------------------------------------------
# 4. Standalone Multi-Model Benchmark Runner
# ---------------------------------------------------------------------------

class NlpEvaluationService:
    """Manages dataset items and runs comparative multi-model evaluations."""

    evaluate_single = staticmethod(evaluate_single)

    def __init__(self):
        pass

    def run_benchmark_suite(
        self,
        targets: list[ModelTarget],
        dataset_items: list[dict],
        dataset_name: str = "Default Benchmark",
        user_id: int | None = None,
        db: Session | None = None,
    ) -> EvaluationRunResponse:
        """Run identical prompts across selected models and compute comparative metrics."""
        start_time = time.perf_counter()
        start_dt = datetime.now()
        import uuid

        run_id = f"eval-{uuid.uuid4().hex[:10]}"
        item_results: list[ItemEvaluationResult] = []
        model_stats: dict[str, dict[str, Any]] = {}

        # Initialize model aggregation buckets
        for target in targets:
            key = f"{target.provider}:{target.model_id}"
            model_stats[key] = {
                "provider": target.provider,
                "model": target.model_id,
                "latencies": [],
                "input_tokens": [],
                "output_tokens": [],
                "reference_scores": {
                    "bleu": [],
                    "rouge_1": [],
                    "rouge_2": [],
                    "rouge_l": [],
                    "meteor": [],
                    "bert_score": [],
                },
                "judge_scores": {
                    "factuality": [],
                    "relevance": [],
                    "coherence": [],
                    "fluency": [],
                    "completeness": [],
                    "overall": [],
                },
                "errors": 0,
            }

        # Pre-warm BERTScore model before spawning worker threads
        _get_bert_model()
        credentials_map = (
            get_user_credentials_map(db, user_id)
            if (db is not None and user_id is not None)
            else None
        )

        def _make_failed_item(
            item: dict,
            target: ModelTarget,
            err_msg: str,
        ) -> ItemEvaluationResult:
            return ItemEvaluationResult(
                item_id=item.get("id", 0),
                prompt=item["prompt"],
                reference_answer=item.get("reference_answer"),
                category=item.get("category", "General"),
                provider=target.provider,
                model=target.model_id,
                output="",
                latency_ms=0,
                reference_metrics=None,
                judge_metrics=JudgeMetrics(
                    factuality=0.0,
                    relevance=0.0,
                    coherence=0.0,
                    fluency=0.0,
                    completeness=0.0,
                    overall=0.0,
                    judge_model="error",
                    scoring_method="none",
                    reasoning=f"Generation failed: {err_msg}",
                ),
                status="failed",
                error_message=err_msg,
            )

        def _evaluate_target_model(
            target: ModelTarget,
        ) -> tuple[str, list[ItemEvaluationResult]]:
            key = f"{target.provider}:{target.model_id}"
            stat = model_stats[key]
            local_results: list[ItemEvaluationResult] = []

            target_creds = (
                credentials_map.get(target.provider)
                if credentials_map is not None
                else None
            )
            ok, avail_msg = provider_service.check_availability(
                target.provider,
                target.model_id,
                credentials=target_creds,
            )
            if not ok:
                stat["errors"] += len(dataset_items)
                for item in dataset_items:
                    local_results.append(_make_failed_item(item, target, avail_msg))
                return key, local_results

            for idx, item in enumerate(dataset_items):
                prompt = item["prompt"]
                reference = item.get("reference_answer")
                category = item.get("category", "General")

                try:
                    gen_res = provider_service.generate(
                        provider=target.provider,
                        model=target.model_id,
                        prompt=prompt,
                        credentials=target_creds,
                    )
                    output = gen_res["output"]
                    latency_ms = gen_res.get("latency_ms", 0)
                    stat["latencies"].append(latency_ms)
                    stat["input_tokens"].append(gen_res.get("input_tokens", 0))
                    stat["output_tokens"].append(gen_res.get("output_tokens", 0))

                    # Evaluate response
                    eval_detail = evaluate_single(
                        prompt=prompt,
                        response=output,
                        reference=reference,
                        enable_judge=True,
                    )

                    # Collect reference metrics
                    if eval_detail.reference_metrics:
                        rm = eval_detail.reference_metrics
                        stat["reference_scores"]["bleu"].append(rm.bleu or 0.0)
                        stat["reference_scores"]["rouge_1"].append(rm.rouge_1 or 0.0)
                        stat["reference_scores"]["rouge_2"].append(rm.rouge_2 or 0.0)
                        stat["reference_scores"]["rouge_l"].append(rm.rouge_l or 0.0)
                        stat["reference_scores"]["meteor"].append(rm.meteor or 0.0)
                        stat["reference_scores"]["bert_score"].append(rm.bert_score or 0.0)

                    # Collect judge metrics
                    jm = eval_detail.judge_metrics
                    stat["judge_scores"]["factuality"].append(jm.factuality)
                    stat["judge_scores"]["relevance"].append(jm.relevance)
                    stat["judge_scores"]["coherence"].append(jm.coherence)
                    stat["judge_scores"]["fluency"].append(jm.fluency)
                    stat["judge_scores"]["completeness"].append(jm.completeness)
                    stat["judge_scores"]["overall"].append(jm.overall)

                    local_results.append(
                        ItemEvaluationResult(
                            item_id=item.get("id", 0),
                            prompt=prompt,
                            reference_answer=reference,
                            category=category,
                            provider=target.provider,
                            model=target.model_id,
                            output=output,
                            latency_ms=latency_ms,
                            reference_metrics=eval_detail.reference_metrics,
                            judge_metrics=eval_detail.judge_metrics,
                            status="success",
                        )
                    )

                except Exception as exc:
                    err_str = str(exc)
                    stat["errors"] += 1
                    logger.error(
                        "Evaluation item failed on %s/%s: %s",
                        target.provider,
                        target.model_id,
                        err_str,
                    )
                    local_results.append(_make_failed_item(item, target, err_str))

                    # Fail fast on item 0 if the model/provider is fundamentally broken
                    # (e.g. 404 model not found, 401 unauthorized, low credits)
                    if idx == 0:
                        for rem_item in dataset_items[1:]:
                            stat["errors"] += 1
                            local_results.append(
                                _make_failed_item(rem_item, target, err_str)
                            )
                        break

            return key, local_results

        # Run target models in parallel so 6 models x 10 items completes in ~15-30s
        results_by_key: dict[str, list[ItemEvaluationResult]] = {}
        max_workers = max(1, min(len(targets), 6))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(_evaluate_target_model, target): target
                for target in targets
            }
            for fut in as_completed(futures):
                key, model_items = fut.result()
                results_by_key[key] = model_items

        # Re-assemble item_results in consistent (item, target) order
        for idx in range(len(dataset_items)):
            for target in targets:
                key = f"{target.provider}:{target.model_id}"
                model_items = results_by_key.get(key, [])
                if idx < len(model_items):
                    item_results.append(model_items[idx])

        # Build summaries
        summaries: list[ModelEvaluationSummary] = []
        for key, stat in model_stats.items():
            total_items = len(stat["judge_scores"]["overall"])
            avg_judge = (
                sum(stat["judge_scores"]["overall"]) / total_items
                if total_items > 0
                else 0.0
            )

            ref_lens = len(stat["reference_scores"]["bleu"])
            avg_bleu = (
                sum(stat["reference_scores"]["bleu"]) / ref_lens if ref_lens > 0 else None
            )
            avg_r1 = (
                sum(stat["reference_scores"]["rouge_1"]) / ref_lens if ref_lens > 0 else None
            )
            avg_r2 = (
                sum(stat["reference_scores"]["rouge_2"]) / ref_lens if ref_lens > 0 else None
            )
            avg_rl = (
                sum(stat["reference_scores"]["rouge_l"]) / ref_lens if ref_lens > 0 else None
            )
            avg_meteor = (
                sum(stat["reference_scores"]["meteor"]) / ref_lens if ref_lens > 0 else None
            )
            avg_bert = (
                sum(stat["reference_scores"]["bert_score"]) / ref_lens if ref_lens > 0 else None
            )

            # Combined overall ranking score
            if avg_bleu is not None and avg_bert is not None:
                composite = 0.5 * avg_judge + 0.25 * avg_bert + 0.25 * (avg_rl or 0.0)
            else:
                composite = avg_judge

            avg_lat = (
                sum(stat["latencies"]) / len(stat["latencies"])
                if stat["latencies"]
                else 0.0
            )

            summaries.append(
                ModelEvaluationSummary(
                    provider=stat["provider"],
                    model=stat["model"],
                    rank=1,  # Computed below
                    overall_score=round(float(composite), 4),
                    avg_bleu=round(float(avg_bleu), 4) if avg_bleu is not None else None,
                    avg_rouge_1=round(float(avg_r1), 4) if avg_r1 is not None else None,
                    avg_rouge_2=round(float(avg_r2), 4) if avg_r2 is not None else None,
                    avg_rouge_l=round(float(avg_rl), 4) if avg_rl is not None else None,
                    avg_meteor=round(float(avg_meteor), 4) if avg_meteor is not None else None,
                    avg_bert_score=round(float(avg_bert), 4) if avg_bert is not None else None,
                    avg_factuality=round(
                        float(sum(stat["judge_scores"]["factuality"]) / total_items), 4
                    )
                    if total_items > 0
                    else 0.0,
                    avg_relevance=round(
                        float(sum(stat["judge_scores"]["relevance"]) / total_items), 4
                    )
                    if total_items > 0
                    else 0.0,
                    avg_coherence=round(
                        float(sum(stat["judge_scores"]["coherence"]) / total_items), 4
                    )
                    if total_items > 0
                    else 0.0,
                    avg_fluency=round(
                        float(sum(stat["judge_scores"]["fluency"]) / total_items), 4
                    )
                    if total_items > 0
                    else 0.0,
                    avg_completeness=round(
                        float(sum(stat["judge_scores"]["completeness"]) / total_items), 4
                    )
                    if total_items > 0
                    else 0.0,
                    avg_latency_ms=round(float(avg_lat), 1),
                    success_rate=round(
                        float((len(stat["latencies"])) / max(1, len(dataset_items))), 4
                    ),
                    total_evaluations=len(stat["latencies"]),
                    error_count=stat["errors"],
                )
            )

        # Sort and assign ranks
        summaries.sort(key=lambda s: s.overall_score, reverse=True)
        for idx, s in enumerate(summaries, 1):
            s.rank = idx

        total_duration = round((time.perf_counter() - start_time) * 1000, 2)
        end_dt = datetime.now()

        response = EvaluationRunResponse(
            run_id=run_id,
            dataset_name=dataset_name,
            total_items=len(dataset_items),
            models_evaluated=[f"{t.provider}:{t.model_id}" for t in targets],
            status="completed",
            started_at=start_dt,
            completed_at=end_dt,
            summary=summaries,
            summary_matrix=summaries,
            per_item_results=item_results,
            item_results=item_results,
            execution_time_ms=total_duration,
        )

        # Persist to database if db session provided
        if db is not None:
            try:
                rec = EvaluationRunRecord(
                    run_id=run_id,
                    user_id=user_id,
                    dataset_name=dataset_name,
                    models_evaluated=",".join(response.models_evaluated),
                    total_items=response.total_items,
                    results_json=response.model_dump_json(),
                    created_at=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()),
                )
                db.add(rec)
                db.commit()
            except Exception as exc:
                logger.error("Failed to persist EvaluationRunRecord: %s", exc)

        return response


nlp_evaluation_service = NlpEvaluationService()
