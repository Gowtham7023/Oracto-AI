"""
Unit tests for metrics_service.py

Covers all five metrics with known inputs and expected outputs.
Run with:  pytest backend/tests/test_metrics_service.py -v
"""
import math
import pytest

from app.services.metrics_service import (
    compute_bleu,
    compute_rouge_l,
    compute_perplexity,
    compute_hallucination_rate,
    extract_inference_time_ms,
    MetricsService,
)


# ===========================================================================
# 1. INFERENCE TIME
# ===========================================================================

class TestInferenceTime:
    def test_uses_provider_latency(self):
        result = {"provider_latency_ms": 423, "_response_received_at": 0}
        assert extract_inference_time_ms(result) == 423

    def test_zero_when_missing(self):
        assert extract_inference_time_ms({}) == 0

    def test_int_cast(self):
        # Ensure float values are coerced to int
        result = {"provider_latency_ms": 350.9}
        assert extract_inference_time_ms(result) == 350
        assert isinstance(extract_inference_time_ms(result), int)

    def test_distinct_from_total_latency(self):
        # provider_latency_ms < total latency (routing + quality overhead)
        result = {"provider_latency_ms": 200}
        total_latency_ms = 950   # includes routing, escalation, etc.
        assert extract_inference_time_ms(result) < total_latency_ms


# ===========================================================================
# 2. BLEU
# ===========================================================================

class TestBLEU:
    def test_none_without_reference(self):
        """No reference → must return None, never a fake score."""
        assert compute_bleu("the cat sat on the mat", None) is None
        assert compute_bleu("the cat sat on the mat", "") is None

    def test_none_without_hypothesis(self):
        assert compute_bleu("", "the cat sat on the mat") is None

    def test_perfect_score_identical(self):
        ref = "the cat sat on the mat"
        score = compute_bleu(ref, ref)
        assert score is not None
        assert abs(score - 1.0) < 1e-4, f"Expected ~1.0, got {score}"

    def test_zero_no_overlap(self):
        hyp = "dogs run fast"
        ref = "sunshine yellow bright"
        score = compute_bleu(hyp, ref)
        assert score is not None
        assert score == 0.0

    def test_partial_overlap(self):
        hyp = "the cat sat on a mat"
        ref = "the cat sat on the mat"
        score = compute_bleu(hyp, ref)
        assert score is not None
        assert 0.0 < score < 1.0, f"Expected partial overlap, got {score}"

    def test_known_value(self):
        """
        Hand-computed: hyp = "it is a guide to action", ref = "it is a guide to action which"
        Unigrams: 6 hyp tokens, 6 match ref → p1 = 6/6 = 1.0
        Bigrams:  5 hyp bigrams, 5 match ref → p2 = 5/5 = 1.0
        BP: len(hyp)=6 < len(ref)=7 → BP = exp(1-7/6) ≈ 0.8465
        BLEU = 0.8465 · exp(0.5·log1+0.5·log1) = 0.8465
        """
        hyp = "it is a guide to action"
        ref = "it is a guide to action which"
        score = compute_bleu(hyp, ref)
        expected_bp = math.exp(1 - 7 / 6)
        assert score is not None
        assert abs(score - expected_bp) < 0.001, f"Expected ~{expected_bp:.4f}, got {score}"

    def test_range(self):
        hyp = "quick brown fox"
        ref = "the quick brown fox jumps"
        score = compute_bleu(hyp, ref)
        assert score is not None
        assert 0.0 <= score <= 1.0


# ===========================================================================
# 3. PERPLEXITY
# ===========================================================================

class TestPerplexity:
    def test_none_when_no_log_probs(self):
        """Current providers do not expose log-probs → must be None."""
        assert compute_perplexity(None) is None
        assert compute_perplexity([]) is None

    def test_perfect_certainty(self):
        """Log-prob = 0 for every token → PP = exp(0) = 1.0"""
        log_probs = [0.0, 0.0, 0.0, 0.0]
        assert compute_perplexity(log_probs) == pytest.approx(1.0, abs=1e-4)

    def test_uniform_distribution(self):
        """
        If every token has log-prob = ln(1/V) for a vocab of V words,
        PP = V.  With log(1/8) = -ln(8) for 4 tokens → PP ≈ 8.
        """
        import math as _math
        lp = _math.log(1 / 8)      # ≈ -2.0794
        log_probs = [lp] * 10
        pp = compute_perplexity(log_probs)
        assert pp is not None
        assert abs(pp - 8.0) < 0.01, f"Expected ~8.0, got {pp}"

    def test_higher_uncertainty_higher_pp(self):
        low_certainty  = [math.log(0.1)] * 5   # PP ≈ 10
        high_certainty = [math.log(0.9)] * 5   # PP ≈ 1.11
        pp_low  = compute_perplexity(low_certainty)
        pp_high = compute_perplexity(high_certainty)
        assert pp_low is not None and pp_high is not None
        assert pp_low > pp_high


# ===========================================================================
# 4. HALLUCINATION RATE
# ===========================================================================

class TestHallucinationRate:
    def test_none_without_reference(self):
        """No reference means no basis for factuality check → None."""
        assert compute_hallucination_rate("some response text", None) is None
        assert compute_hallucination_rate("some response text", "") is None

    def test_zero_all_grounded(self):
        """Every content word in hyp appears in reference → rate = 0."""
        ref = "Paris is the capital of France. France is in Europe."
        hyp = "Paris is located in France. France is a European country."
        rate = compute_hallucination_rate(hyp, ref)
        assert rate == 0.0

    def test_one_fully_ungrounded(self):
        """
        Hypothesis has 1 sentence whose content words are entirely absent
        from the reference → rate = 1.0.
        """
        ref = "water boils at 100 degrees"
        hyp = "Elephants migrate across continents."
        rate = compute_hallucination_rate(hyp, ref)
        assert rate is not None
        assert rate == 1.0

    def test_partial_rate(self):
        """
        2-sentence response where 1 sentence is ungrounded.
        """
        ref = "water boils at 100 degrees"
        hyp = "Water boils at 100 degrees. Elephants migrate across continents."
        rate = compute_hallucination_rate(hyp, ref)
        assert rate is not None
        assert abs(rate - 0.5) < 0.01, f"Expected 0.5, got {rate}"

    def test_range(self):
        ref = "the sky is blue"
        hyp = "The sky is blue. Stars are distant suns. Clouds appear white."
        rate = compute_hallucination_rate(hyp, ref)
        assert rate is not None
        assert 0.0 <= rate <= 1.0

    def test_does_not_use_hedge_words(self):
        """
        Old implementation flagged hedge phrases.  Sentences with
        'probably' that ARE grounded in the reference must NOT be
        counted as hallucinated.
        """
        ref = "water probably boils at approximately 100 degrees celsius"
        hyp = "Water probably boils at 100 degrees."
        rate = compute_hallucination_rate(hyp, ref)
        # 'water', 'probably', 'boils' all in reference → NOT hallucinated
        assert rate is not None
        assert rate == 0.0


# ===========================================================================
# 5. ROUGE-L
# ===========================================================================

class TestROUGEL:
    def test_none_without_reference(self):
        """No reference → None, never a fake score."""
        assert compute_rouge_l("some response", None) is None
        assert compute_rouge_l("some response", "") is None

    def test_perfect_identical(self):
        s = "the quick brown fox"
        score = compute_rouge_l(s, s)
        assert score is not None
        assert abs(score - 1.0) < 1e-6, f"Expected 1.0, got {score}"

    def test_zero_no_overlap(self):
        score = compute_rouge_l("dogs run fast", "sunshine yellow bright")
        assert score is not None
        assert score == 0.0

    def test_known_value(self):
        """
        hyp = "police killed the gunman"  (4 tokens)
        ref = "police kill the gunman"    (4 tokens)
        LCS: "police", "the", "gunman" = length 3
          ("killed" ≠ "kill" so it is NOT in the LCS)
        P = LCS / len(hyp) = 3/4 = 0.75
        R = LCS / len(ref) = 3/4 = 0.75
        F1 = 2·0.75·0.75/(0.75+0.75) = 1.125/1.5 = 0.75
        """
        hyp = "police killed the gunman"
        ref = "police kill the gunman"
        score = compute_rouge_l(hyp, ref)
        assert score is not None
        assert abs(score - 0.75) < 0.001, f"Expected ~0.75, got {score}"

    def test_range(self):
        score = compute_rouge_l("quick brown fox", "the quick brown fox jumps")
        assert score is not None
        assert 0.0 <= score <= 1.0


# ===========================================================================
# 6. MetricsService.compute_all integration
# ===========================================================================

class TestMetricsServiceComputeAll:
    svc = MetricsService()

    def test_null_when_no_reference(self):
        """Without a reference, BLEU / ROUGE-L / hallucination must be null."""
        result = {
            "provider_latency_ms": 300,
            "_response_received_at": 1.0,
        }
        m = self.svc.compute_all(
            prompt="What is the capital of France?",
            response="The capital of France is Paris.",
            provider_result=result,
            reference=None,
            log_probs=None,
            use_local_perplexity=False,
        )
        assert m["bleu_score"] is None, "BLEU must be None without reference"
        assert m["rouge_score"] is None, "ROUGE-L must be None without reference"
        assert m["hallucination_rate"] is None, "Hallucination must be None without reference"
        assert m["perplexity_score"] is None, "Perplexity must be None when disabled"
        assert m["inference_time_ms"] == 300

    def test_scores_with_reference(self):
        """With a reference answer, BLEU / ROUGE-L / hallucination should be computed."""
        result = {"provider_latency_ms": 150}
        m = self.svc.compute_all(
            prompt="What is the capital of France?",
            response="The capital of France is Paris.",
            provider_result=result,
            reference="Paris is the capital of France.",
            log_probs=None,
            use_local_perplexity=True,
        )
        assert m["bleu_score"] is not None
        assert m["rouge_score"] is not None
        assert m["hallucination_rate"] is not None
        assert m["perplexity_score"] is not None
        assert m["perplexity_score"] >= 1.0
        assert m["perplexity_status"] == "evaluated"
        assert m["perplexity_model"] == "distilgpt2"
        assert isinstance(m["inference_time_ms"], int)

    def test_inference_time_from_provider_not_total(self):
        """inference_time_ms must come from provider_latency_ms, not from latency_ms."""
        result = {"provider_latency_ms": 220}
        m = self.svc.compute_all(
            prompt="Hello",
            response="Hi there!",
            provider_result=result,
        )
        assert m["inference_time_ms"] == 220
