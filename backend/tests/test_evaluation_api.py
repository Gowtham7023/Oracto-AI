"""Tests for Evaluation API and Playground Evaluation integration."""
from unittest.mock import patch
import pytest


def test_get_dataset_items(client):
    response = client.get("/api/v1/evaluation/datasets")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 10
    first = data[0]
    assert "prompt" in first
    assert "reference_answer" in first


def test_completion_with_evaluation_enabled_and_reference(client):
    mock_gen = {
        "output": "Paris is the capital of France.",
        "input_tokens": 10,
        "output_tokens": 10,
        "latency_ms": 250,
        "cost": 0.0001,
        "provider": "groq",
        "model": "qwen/qwen3.8-27b",
    }

    with patch("app.services.provider_service.provider_service.generate", return_value=mock_gen):
        payload = {
            "prompt": "What is the capital of France?",
            "enable_evaluation": True,
            "reference_answer": "The capital of France is Paris.",
        }
        res = client.post("/api/v1/completions", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert "evaluation" in data
        assert data["evaluation"] is not None
        assert data["evaluation"]["has_reference"] is True
        assert data["evaluation"]["reference_metrics"] is not None
        assert data["evaluation"]["reference_metrics"]["bleu"] is not None
        assert data["evaluation"]["reference_metrics"]["bert_score"] is not None
        assert data["evaluation"]["judge_metrics"]["overall"] > 0.0


def test_completion_with_evaluation_enabled_no_reference(client):
    mock_gen = {
        "output": "The moon orbits the Earth.",
        "input_tokens": 8,
        "output_tokens": 8,
        "latency_ms": 200,
        "cost": 0.0001,
        "provider": "groq",
        "model": "qwen/qwen3.8-27b",
    }

    with patch("app.services.provider_service.provider_service.generate", return_value=mock_gen):
        payload = {
            "prompt": "Tell me about the moon.",
            "enable_evaluation": True,
        }
        res = client.post("/api/v1/completions", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert "evaluation" in data
        assert data["evaluation"] is not None
        assert data["evaluation"]["has_reference"] is False
        assert data["evaluation"]["reference_metrics"] is None
        assert data["evaluation"]["judge_metrics"]["overall"] > 0.0


def test_run_evaluation_endpoint(client):
    mock_gen = {
        "output": "Paris",
        "input_tokens": 5,
        "output_tokens": 2,
        "latency_ms": 150,
        "cost": 0.00005,
        "provider": "groq",
        "model": "qwen/qwen3.8-27b",
    }

    with patch("app.services.provider_service.provider_service.generate", return_value=mock_gen):
        payload = {
            "models": [
                {"provider": "groq", "model_id": "qwen/qwen3.8-27b"}
            ],
            "dataset_name": "Test Suite",
        }
        res = client.post("/api/v1/evaluation/run", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert "summary_matrix" in data
        assert len(data["summary_matrix"]) == 1
        summary = data["summary_matrix"][0]
        assert summary["provider"] == "groq"
        assert summary["overall_score"] > 0.0
