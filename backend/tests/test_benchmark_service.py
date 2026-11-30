"""
Unit tests for the benchmark service and dataset.
Tests run offline (no provider calls) using mocked provider_service.generate.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.services.benchmark_dataset import BENCHMARK_DATASET
from app.services.benchmark_service import run_benchmark
from app.services.metrics_service import (
    compute_bleu,
    compute_hallucination_rate,
    compute_rouge_l,
)


# ---------------------------------------------------------------------------
# Dataset integrity
# ---------------------------------------------------------------------------

class TestBenchmarkDataset:
    def test_has_ten_items(self):
        assert len(BENCHMARK_DATASET) == 10

    def test_all_items_have_required_keys(self):
        for item in BENCHMARK_DATASET:
            assert "id" in item
            assert "category" in item
            assert "prompt" in item
            assert "reference" in item

    def test_categories_cover_simple_moderate_complex(self):
        cats = {item["category"] for item in BENCHMARK_DATASET}
        assert "simple" in cats
        assert "moderate" in cats
        assert "complex" in cats

    def test_no_empty_prompts_or_references(self):
        for item in BENCHMARK_DATASET:
            assert item["prompt"].strip(), f"Empty prompt at id={item['id']}"
            assert item["reference"].strip(), f"Empty reference at id={item['id']}"

    def test_ids_are_unique(self):
        ids = [item["id"] for item in BENCHMARK_DATASET]
        assert len(ids) == len(set(ids))


# ---------------------------------------------------------------------------
# Metric calculations on known benchmark pairs
# ---------------------------------------------------------------------------

class TestBenchmarkMetricsOnKnownPairs:
    """Verify metrics produce sensible values on actual benchmark items."""

    def test_bleu_capital_france(self):
        ref = "The capital of France is Paris."
        hyp = "Paris is the capital of France."
        score = compute_bleu(hyp, ref)
        assert score is not None
        assert 0.0 <= score <= 1.0
        # High overlap — expect > 0.3
        assert score > 0.3

    def test_rouge_l_capital_france(self):
        ref = "The capital of France is Paris."
        hyp = "Paris is the capital of France."
        score = compute_rouge_l(hyp, ref)
        assert score is not None
        assert 0.0 <= score <= 1.0
        assert score > 0.5

    def test_hallucination_rate_on_grounded_response(self):
        ref = "The capital of France is Paris."
        hyp = "The capital of France is Paris, which is a city."
        rate = compute_hallucination_rate(hyp, ref)
        assert rate is not None
        assert 0.0 <= rate <= 1.0

    def test_hallucination_rate_on_fully_ungrounded_response(self):
        ref = "The capital of France is Paris."
        hyp = "Tokyo is a tropical island surrounded by volcanoes."
        rate = compute_hallucination_rate(hyp, ref)
        assert rate is not None
        assert rate == 1.0

    def test_bleu_identical_returns_1(self):
        ref = "The capital of France is Paris."
        score = compute_bleu(ref, ref)
        assert score == 1.0

    def test_rouge_l_identical_returns_1(self):
        ref = "Mercury is the planet closest to the Sun."
        score = compute_rouge_l(ref, ref)
        assert score == 1.0

    def test_bleu_no_overlap_returns_0(self):
        ref = "The capital of France is Paris."
        hyp = "Tokyo volcano ocean island tropical"
        score = compute_bleu(hyp, ref)
        assert score == 0.0

    def test_rouge_l_no_overlap_returns_0(self):
        ref = "The capital of France is Paris."
        hyp = "Tokyo volcano ocean island tropical"
        score = compute_rouge_l(hyp, ref)
        assert score == 0.0


# ---------------------------------------------------------------------------
# Benchmark runner — offline (mocked provider)
# ---------------------------------------------------------------------------

MOCK_PROVIDER_RESULT = {
    "output": "Paris is the capital of France.",
    "input_tokens": 10,
    "output_tokens": 8,
    "total_tokens": 18,
    "provider_latency_ms": 350,
    "provider": "gemini",
    "model": "gemini-2.0-flash",
}


class TestRunBenchmarkOffline:
    """Mock both check_availability and generate so no network calls are made."""

    @patch(
        "app.services.benchmark_service.provider_service.check_availability",
        return_value=(True, "API key configured."),
    )
    @patch(
        "app.services.benchmark_service.provider_service.generate",
        return_value=MOCK_PROVIDER_RESULT,
    )
    def test_returns_correct_structure(self, mock_gen, mock_check):
        result = run_benchmark()
        assert "run_id" in result
        assert "provider" in result
        assert "avg_bleu" in result
        assert "avg_rouge_l" in result
        assert "avg_hallucination" in result
        assert "avg_inference_ms" in result
        assert "perplexity_score" in result
        assert result["perplexity_score"] is not None
        assert result["perplexity_score"] >= 1.0

    @patch(
        "app.services.benchmark_service.provider_service.check_availability",
        return_value=(True, "API key configured."),
    )
    @patch(
        "app.services.benchmark_service.provider_service.generate",
        return_value=MOCK_PROVIDER_RESULT,
    )
    def test_completes_all_items(self, mock_gen, mock_check):
        result = run_benchmark()
        assert result["total_items"] == 10
        assert result["completed_items"] == 10
        assert result["failed_items"] == 0

    @patch(
        "app.services.benchmark_service.provider_service.check_availability",
        return_value=(True, "API key configured."),
    )
    @patch(
        "app.services.benchmark_service.provider_service.generate",
        return_value=MOCK_PROVIDER_RESULT,
    )
    def test_avg_inference_ms_is_positive(self, mock_gen, mock_check):
        result = run_benchmark()
        assert result["avg_inference_ms"] is not None
        assert result["avg_inference_ms"] >= 0  # perf_counter diff; near-zero in mock

    @patch(
        "app.services.benchmark_service.provider_service.check_availability",
        return_value=(True, "API key configured."),
    )
    @patch(
        "app.services.benchmark_service.provider_service.generate",
        return_value=MOCK_PROVIDER_RESULT,
    )
    def test_avg_metrics_in_valid_range(self, mock_gen, mock_check):
        result = run_benchmark()
        for key in ("avg_bleu", "avg_rouge_l", "avg_hallucination"):
            val = result[key]
            assert val is not None, f"{key} should not be None with mocked responses"
            assert 0.0 <= val <= 1.0, f"{key}={val} out of [0,1]"

    @patch(
        "app.services.benchmark_service.provider_service.check_availability",
        return_value=(True, "API key configured."),
    )
    @patch(
        "app.services.benchmark_service.provider_service.generate",
        return_value=MOCK_PROVIDER_RESULT,
    )
    def test_perplexity_evaluated_with_local_scorer(self, mock_gen, mock_check):
        result = run_benchmark()
        assert result["perplexity_score"] is not None
        assert result["perplexity_score"] >= 1.0

    @patch(
        "app.services.benchmark_service.provider_service.check_availability",
        return_value=(False, "No provider"),
    )
    def test_no_provider_returns_error(self, mock_check):
        result = run_benchmark()
        assert result["completed_items"] == 0
        assert result["error"] is not None
        assert result["provider"] == "none"

    @patch(
        "app.services.benchmark_service.provider_service.check_availability",
        return_value=(True, "API key configured."),
    )
    @patch(
        "app.services.benchmark_service.provider_service.generate",
        side_effect=Exception("Network timeout"),
    )
    def test_provider_errors_counted_as_failed(self, mock_gen, mock_check):
        result = run_benchmark()
        assert result["failed_items"] == 10
        assert result["completed_items"] == 0
        # Averages should be None when no items completed
        assert result["avg_bleu"] is None
        assert result["avg_rouge_l"] is None

    @patch(
        "app.services.benchmark_service.provider_service.check_availability",
        return_value=(True, "API key configured."),
    )
    @patch(
        "app.services.benchmark_service.provider_service.generate",
        return_value=MOCK_PROVIDER_RESULT,
    )
    def test_perplexity_metadata_and_api_mapping(self, mock_gen, mock_check):
        result = run_benchmark()
        assert result["perplexity_status"] == "evaluated"
        assert result["perplexity_model"] == "distilgpt2"
        assert len(result["per_item_results"]) == 10
        for item in result["per_item_results"]:
            assert item["perplexity"] is not None
            assert item["perplexity_status"] == "evaluated"
            assert item["perplexity_model"] == "distilgpt2"
            assert item["perplexity_evaluation_time_ms"] is not None
