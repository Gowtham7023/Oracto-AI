"""
Oracto NLP Metrics Service — honest, reference-aware implementation.

Design decisions
----------------
BLEU / ROUGE-L
  Both require a *reference* (ground-truth) answer to be meaningful.
  When no reference is supplied the functions return None and the
  caller stores NULL in the database.  The UI shows "Not Evaluated".

Perplexity
  True perplexity needs per-token log-probabilities from the model.
  None of the providers in Oracto (Gemini via OpenAI-compat, Claude,
  Ollama generic) expose those in the current integration.  The metric
  is therefore always returned as None / "Not Supported".

Hallucination rate
  Without a trusted reference or knowledge base there is no way to
  verify factual claims.  Hedge-word counting is NOT factuality
  checking; it has been removed.  When no reference is provided the
  metric returns None / "Not Evaluated".  When a reference IS given,
  the function counts response sentences whose key content words are
  NOT found in the reference — a simple but honest proxy.

Inference time
  provider_service already records `provider_latency_ms` (the time
  from the HTTP request being sent until the full response body is
  received, measured with time.perf_counter()).  That value is passed
  through here verbatim and stored separately from the total
  `latency_ms` which also includes routing, quality-check overhead,
  etc.

All formulas are documented inline.
"""
from __future__ import annotations

import math
import re
from collections import Counter


# ---------------------------------------------------------------------------
# Tokeniser (shared)
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric word tokeniser (ASCII)."""
    return re.findall(r"[a-z0-9]+", text.lower())


# ---------------------------------------------------------------------------
# LCS helper (used by ROUGE-L)
# ---------------------------------------------------------------------------

def _lcs_length(a: list[str], b: list[str]) -> int:
    """
    Length of the Longest Common Subsequence via space-efficient DP.
    Time: O(|a|·|b|).  Space: O(|b|).
    """
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for token in a:
        curr = [0] * (len(b) + 1)
        for j, t in enumerate(b, 1):
            curr[j] = prev[j - 1] + 1 if token == t else max(curr[j - 1], prev[j])
        prev = curr
    return prev[len(b)]


# ---------------------------------------------------------------------------
# BLEU
# ---------------------------------------------------------------------------

def compute_bleu(hypothesis: str, reference: str) -> float | None:
    """
    Sentence-level BLEU-2 with modified n-gram precision.

    Formula (Papineni et al., 2002):
        BP = exp(1 - len(ref)/len(hyp))  if len(hyp) < len(ref) else 1
        p_n = clipped_count(n-grams) / total_hyp_ngrams
        BLEU = BP · exp( Σ wn · log(pn) )   with w1=w2=0.5

    Returns None when either string is empty (no reference supplied).
    Returns 0.0 when precision is zero (no overlap).
    """
    if not hypothesis or not reference:
        return None

    hyp = _tokenize(hypothesis)
    ref = _tokenize(reference)

    if not hyp or not ref:
        return None

    # --- unigram modified precision ---
    ref_1 = Counter(ref)
    hyp_1 = Counter(hyp)
    clipped_1 = sum(min(c, ref_1[t]) for t, c in hyp_1.items())
    p1 = clipped_1 / len(hyp) if hyp else 0.0

    # --- bigram modified precision ---
    def ngrams(tokens: list[str], n: int) -> Counter:
        return Counter(tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1))

    ref_2 = ngrams(ref, 2)
    hyp_2 = ngrams(hyp, 2)
    if hyp_2:
        clipped_2 = sum(min(c, ref_2[g]) for g, c in hyp_2.items())
        # denominator = number of bigrams in hypothesis
        p2 = clipped_2 / (len(hyp) - 1)
    else:
        p2 = 0.0

    if p1 == 0.0:
        return 0.0

    # Brevity penalty
    bp = 1.0 if len(hyp) >= len(ref) else math.exp(1 - len(ref) / len(hyp))

    # Geometric mean of p1, p2  (equal weights)
    if p2 > 0.0:
        log_avg = 0.5 * math.log(p1) + 0.5 * math.log(p2)
    else:
        log_avg = math.log(p1)   # fall back to unigram only

    return round(min(max(bp * math.exp(log_avg), 0.0), 1.0), 6)


# ---------------------------------------------------------------------------
# ROUGE-L
# ---------------------------------------------------------------------------

def compute_rouge_l(hypothesis: str, reference: str) -> float | None:
    """
    ROUGE-L F1 based on the Longest Common Subsequence (Lin, 2004).

    Formula:
        LCS   = length of LCS(hyp_tokens, ref_tokens)
        P_lcs = LCS / len(hyp_tokens)
        R_lcs = LCS / len(ref_tokens)
        F_lcs = (1 + β²) · P_lcs · R_lcs / (R_lcs + β² · P_lcs)
                with β → ∞  →  F_lcs = 2PR/(P+R)   (standard harmonic mean)

    Returns None when no reference is supplied.
    Returns 0.0 when LCS is zero.
    """
    if not hypothesis or not reference:
        return None

    hyp = _tokenize(hypothesis)
    ref = _tokenize(reference)

    if not hyp or not ref:
        return None

    lcs = _lcs_length(hyp, ref)
    if lcs == 0:
        return 0.0

    precision = lcs / len(hyp)
    recall    = lcs / len(ref)
    f1        = (2 * precision * recall) / (precision + recall)
    return round(min(max(f1, 0.0), 1.0), 6)


# ---------------------------------------------------------------------------
# Perplexity  — Not Supported without token log-probs
# ---------------------------------------------------------------------------

def compute_perplexity(log_probs: list[float] | None) -> float | None:
    """
    True per-token perplexity:
        PP = exp( -1/N · Σ log P(token_i) )

    `log_probs` must be a list of natural-log token probabilities
    (negative floats) returned by the model.

    None is returned when log_probs is None or empty — this happens
    for all current Oracto providers (Gemini OpenAI-compat, Claude,
    Ollama generic) because they do not expose per-token log-probs
    in the current integration.  The UI should show "Not Supported".
    """
    if not log_probs:
        return None
    n = len(log_probs)
    avg_neg_log_p = -sum(log_probs) / n   # sum of negatives / N
    return round(math.exp(avg_neg_log_p), 4)


# ---------------------------------------------------------------------------
# Hallucination rate  — reference-based, honest proxy
# ---------------------------------------------------------------------------

def compute_hallucination_rate(
    hypothesis: str,
    reference: str | None,
) -> float | None:
    """
    Sentence-level hallucination proxy.

    When a *reference* is provided we check each hypothesis sentence:
      - Tokenise the sentence to content words (length ≥ 4).
      - A sentence is "hallucinated" if none of its content words
        appear in the reference vocabulary.
      - rate = hallucinated_sentences / total_sentences  ∈ [0, 1].

    Returns None when no reference is provided — there is no basis
    for a factuality judgement without evidence.

    Note: This is a surface-level lexical proxy, not a true NLI-based
    hallucination detector.  It will miss paraphrased hallucinations
    and may flag valid synonyms.  Results should be interpreted as
    indicative only.
    """
    if not hypothesis or not reference:
        return None

    ref_vocab = set(_tokenize(reference))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", hypothesis) if s.strip()]
    if not sentences:
        return None

    hallucinated = 0
    for sentence in sentences:
        content_words = {w for w in _tokenize(sentence) if len(w) >= 4}
        if content_words and not content_words.intersection(ref_vocab):
            hallucinated += 1

    return round(hallucinated / len(sentences), 6)


# ---------------------------------------------------------------------------
# Inference time  (passthrough — measured in provider_service)
# ---------------------------------------------------------------------------

def extract_inference_time_ms(provider_result: dict) -> int:
    """
    Return the provider's own generation latency in milliseconds.

    provider_service stores this as `provider_latency_ms` — the wall
    clock from HTTP request sent to full response body received,
    measured with time.perf_counter().  This is distinct from
    `latency_ms` in routes.py which covers the entire request
    including routing overhead, quality verification, etc.
    """
    return int(provider_result.get("provider_latency_ms", 0))


# ---------------------------------------------------------------------------
# Convenience: compute all metrics at once
# ---------------------------------------------------------------------------

class MetricsService:
    """
    Thin wrapper so callers import metrics_service and call compute_all().
    """

    def compute_all(
        self,
        prompt: str,
        response: str,
        provider_result: dict,
        reference: str | None = None,
        log_probs: list[float] | None = None,
        use_local_perplexity: bool = True,
    ) -> dict:
        """
        Returns a dict with keys:
          inference_time_ms             : int         — model generation time (ms)
          bleu_score                    : float|None  — None if no reference
          perplexity_score              : float|None  — evaluated by local scorer (or native log_probs)
          perplexity_status             : str         — "evaluated", "skipped", "not_available"
          perplexity_model              : str         — scorer model name (e.g. "distilgpt2")
          perplexity_evaluation_time_ms : float|None  — local scorer evaluation time
          hallucination_rate            : float|None  — None if no reference
          rouge_score                   : float|None  — None if no reference
        """
        if log_probs is not None:
            ppl_score = compute_perplexity(log_probs)
            ppl_status = "evaluated" if ppl_score is not None else "skipped"
            ppl_model = "provider_log_probs"
            ppl_time = 0.0
        elif use_local_perplexity:
            from app.services.perplexity_service import perplexity_service

            ppl_res = perplexity_service.compute_perplexity(response)
            ppl_score = ppl_res.score
            ppl_status = ppl_res.status
            ppl_model = ppl_res.model
            ppl_time = ppl_res.evaluation_time_ms
        else:
            ppl_score = None
            ppl_status = "not_evaluated"
            ppl_model = None
            ppl_time = None

        return {
            "inference_time_ms": extract_inference_time_ms(provider_result),
            "bleu_score": compute_bleu(response, reference) if reference else None,
            "perplexity_score": ppl_score,
            "perplexity_status": ppl_status,
            "perplexity_model": ppl_model,
            "perplexity_evaluation_time_ms": ppl_time,
            "hallucination_rate": compute_hallucination_rate(response, reference),
            "rouge_score": compute_rouge_l(response, reference) if reference else None,
        }


metrics_service = MetricsService()
