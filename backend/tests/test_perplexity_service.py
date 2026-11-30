"""
Unit tests for the Local Scorer Model Perplexity Service (DistilGPT-2).

Covers:
- Known input text
- Empty input
- Long input (sliding-window / strided window)
- Invalid input (None, whitespace, single-token)
- Numerical validity (score >= 1.0, finite, not NaN)
- Model loading and caching
"""
import math
import pytest
from app.services.perplexity_service import (
    PerplexityResult,
    PerplexityService,
    compute_perplexity,
    perplexity_service,
)


class TestPerplexityService:

    def test_model_loading_and_caching(self):
        """Model should load successfully and subsequent calls reuse the cached instance."""
        assert perplexity_service.load_model() is True
        assert perplexity_service.is_loaded() is True
        # Call again; must return True instantly from cache
        assert perplexity_service.load_model() is True
        assert perplexity_service.device_type in ("cpu", "gpu")

    def test_known_input_text(self):
        """Evaluate a typical English sentence; verify score, status, and metadata."""
        text = "Python is a popular programming language for data science and web development."
        result = compute_perplexity(text)

        assert isinstance(result, PerplexityResult)
        assert result.status == "evaluated"
        assert result.score is not None
        assert isinstance(result.score, float)
        assert result.score >= 1.0
        assert result.model == "distilgpt2"
        assert result.evaluation_time_ms is not None
        assert result.evaluation_time_ms >= 0.0
        assert result.error is None

    def test_empty_input(self):
        """Empty text and whitespace should be cleanly skipped with None score."""
        for empty_val in ("", "   ", "\n\t  \n"):
            res = compute_perplexity(empty_val)
            assert res.score is None
            assert res.status == "skipped"
            assert res.error is None

    def test_invalid_input(self):
        """None or single token inputs should return None score without raising exceptions."""
        # None input
        res_none = compute_perplexity(None)
        assert res_none.score is None
        assert res_none.status == "skipped"

        # Single token input (cannot compute next-token transition loss)
        res_single = compute_perplexity("a")
        assert res_single.score is None
        assert res_single.status == "insufficient_tokens"

    def test_long_input_sliding_window(self):
        """
        Input exceeding the 1024-token context length must be handled
        by the strided sliding-window strategy without crashing.
        """
        # Create text exceeding 1024 tokens
        base_sentence = "Natural language processing models evaluate the likelihood of token sequences. "
        long_text = base_sentence * 120  # ~1300 tokens

        res = compute_perplexity(long_text)
        assert res.status == "evaluated"
        assert res.score is not None
        assert isinstance(res.score, float)
        assert res.score >= 1.0
        assert math.isfinite(res.score)

    def test_numerical_validity(self):
        """Perplexity must always be >= 1.0, finite, not NaN, and not Infinity."""
        texts = [
            "The quick brown fox jumps over the lazy dog.",
            "In mathematics, perplexity is a measurement of how well a probability distribution predicts a sample.",
            "SELECT * FROM users WHERE active = true;",
        ]
        for t in texts:
            res = compute_perplexity(t)
            assert res.score is not None
            assert res.score >= 1.0
            assert math.isfinite(res.score)
            assert not math.isnan(res.score)
            assert not math.isinf(res.score)
