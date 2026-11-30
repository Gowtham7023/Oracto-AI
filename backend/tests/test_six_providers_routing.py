"""
Tests for ORACTO AI 6-Provider Architecture & Fallbacks
======================================================
Tier 1: Primary Ollama Cloud -> Secondary Groq
Tier 2: Primary Gemini -> Secondary OpenAI
Tier 3: Primary Claude -> Secondary Cloudflare Workers AI
"""
from unittest.mock import MagicMock, Mock, patch
import pytest

from app.core.config import settings
from app.services.provider_service import ProviderService
from app.services.router_service import RouterService
from tests.test_api import fake_result, install_completion_mocks, install_fake_provider


# ---------------------------------------------------------------------------
# Unit tests for ProviderService generation with mocked SDK/HTTP
# ---------------------------------------------------------------------------

def test_ollama_cloud_generation(monkeypatch):
    monkeypatch.setattr("app.services.provider_service.settings.ollama_api_key", "test-ollama-key")
    monkeypatch.setattr("app.services.provider_service.settings.ollama_base_url", "https://ollama.com")

    mock_resp = MagicMock()
    mock_resp.choices = [MagicMock(message=MagicMock(content="Ollama Cloud response"))]
    mock_resp.usage = MagicMock(prompt_tokens=15, completion_tokens=30)

    with patch("app.services.provider_service.OpenAI") as mock_openai_cls:
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_resp

        res = ProviderService().generate(
            provider="ollama",
            model="llama3.2:3b",
            prompt="Hello cloud",
        )

        assert res["provider"] == "ollama"
        assert res["model"] == "llama3.2:3b"
        assert res["output"] == "Ollama Cloud response"
        assert res["input_tokens"] == 15
        assert res["output_tokens"] == 30
        # Verify base_url passed to OpenAI client has /v1 appended
        mock_openai_cls.assert_called_once()
        _, kwargs = mock_openai_cls.call_args
        assert kwargs["base_url"] == "https://ollama.com/v1"
        assert kwargs["api_key"] == "test-ollama-key"


def test_groq_generation(monkeypatch):
    monkeypatch.setattr("app.services.provider_service.settings.groq_api_key", "test-groq-key")

    mock_resp = MagicMock()
    mock_resp.choices = [MagicMock(message=MagicMock(content="Groq fast response"))]
    mock_resp.usage = MagicMock(prompt_tokens=10, completion_tokens=25)

    with patch("app.services.provider_service.OpenAI") as mock_openai_cls:
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_resp

        res = ProviderService().generate(
            provider="groq",
            model="qwen/qwen3.8-27b",
            prompt="Speed test",
        )

        assert res["provider"] == "groq"
        assert res["model"] == "qwen/qwen3.8-27b"
        assert res["output"] == "Groq fast response"
        assert res["input_tokens"] == 10
        assert res["output_tokens"] == 25
        mock_openai_cls.assert_called_once()
        _, kwargs = mock_openai_cls.call_args
        assert kwargs["base_url"] == "https://api.groq.com/openai/v1"
        assert kwargs["api_key"] == "test-groq-key"


def test_openai_generation(monkeypatch):
    monkeypatch.setattr("app.services.provider_service.settings.openai_api_key", "test-openai-key")

    mock_resp = MagicMock()
    mock_resp.choices = [MagicMock(message=MagicMock(content="OpenAI response"))]
    mock_resp.usage = MagicMock(prompt_tokens=12, completion_tokens=18)

    with patch("app.services.provider_service.OpenAI") as mock_openai_cls:
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_resp

        res = ProviderService().generate(
            provider="openai",
            model="gpt-4o-mini",
            prompt="Hello gpt",
        )

        assert res["provider"] == "openai"
        assert res["model"] == "gpt-4o-mini"
        assert res["output"] == "OpenAI response"
        assert res["input_tokens"] == 12
        assert res["output_tokens"] == 18
        mock_openai_cls.assert_called_once()
        _, kwargs = mock_openai_cls.call_args
        assert kwargs["api_key"] == "test-openai-key"


def test_redact_secrets_in_error_messages(monkeypatch):
    monkeypatch.setattr("app.services.provider_service.settings.ollama_api_key", "ollama-secret-123")
    monkeypatch.setattr("app.services.provider_service.settings.groq_api_key", "groq-secret-456")
    monkeypatch.setattr("app.services.provider_service.settings.openai_api_key", "openai-secret-789")

    # Use requests.RequestException so describe_error preserves the full message text
    import requests
    err = requests.RequestException("Failed with ollama-secret-123 and groq-secret-456 and openai-secret-789")
    msg = ProviderService.describe_error(err)

    assert "ollama-secret-123" not in msg
    assert "groq-secret-456" not in msg
    assert "openai-secret-789" not in msg
    assert "[REDACTED]" in msg


# ---------------------------------------------------------------------------
# Fallback Routing Tests (End-to-End via API)
# ---------------------------------------------------------------------------

def test_tier1_primary_ollama_succeeds_groq_not_called(client, monkeypatch):
    install_completion_mocks(monkeypatch, "simple")
    install_fake_provider(
        monkeypatch,
        [fake_result("ollama", "llama3.2:3b")],
    )

    resp = client.post("/api/v1/completions", json={"prompt": "Simple question"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["provider"] == "ollama"
    assert data["model"] == "llama3.2:3b"
    assert data["routing"]["fallback_used"] is False


def test_tier1_ollama_fails_groq_fallback_succeeds(client, monkeypatch):
    install_completion_mocks(monkeypatch, "simple")
    # First call (Ollama) raises error, second call (Groq) succeeds
    install_fake_provider(
        monkeypatch,
        [
            RuntimeError("Ollama Cloud connection timed out"),
            fake_result("groq", "qwen/qwen3.8-27b"),
        ],
    )

    resp = client.post("/api/v1/completions", json={"prompt": "Simple question fallback"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["provider"] == "groq"
    assert data["model"] == "qwen/qwen3.8-27b"
    assert data["routing"]["fallback_used"] is True
    assert data["routing"]["primary_provider"] == "ollama"
    assert data["routing"]["final_provider"] == "groq"


def test_tier2_primary_gemini_succeeds_openai_not_called(client, monkeypatch):
    install_completion_mocks(monkeypatch, "moderate")
    install_fake_provider(
        monkeypatch,
        [fake_result("gemini", "gemini-3.8-flash")],
    )

    resp = client.post("/api/v1/completions", json={"prompt": "Moderate question"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["provider"] == "gemini"
    assert data["model"] == "gemini-3.8-flash"
    assert data["routing"]["fallback_used"] is False


def test_tier2_gemini_fails_openai_fallback_succeeds(client, monkeypatch):
    install_completion_mocks(monkeypatch, "moderate")
    install_fake_provider(
        monkeypatch,
        [
            RuntimeError("Gemini rate limit exceeded"),
            fake_result("openai", "gpt-4o-mini"),
        ],
    )

    resp = client.post("/api/v1/completions", json={"prompt": "Moderate question fallback"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["provider"] == "openai"
    assert data["model"] == "gpt-4o-mini"
    assert data["routing"]["fallback_used"] is True
    assert data["routing"]["primary_provider"] == "gemini"
    assert data["routing"]["final_provider"] == "openai"


def test_tier3_primary_claude_succeeds_cloudflare_not_called(client, monkeypatch):
    install_completion_mocks(monkeypatch, "complex")
    install_fake_provider(
        monkeypatch,
        [fake_result("claude", "claude-sonnet-4-6")],
    )

    resp = client.post("/api/v1/completions", json={"prompt": "Complex architectural design"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["provider"] == "claude"
    assert data["model"] == "claude-sonnet-4-6"
    assert data["routing"]["fallback_used"] is False


def test_tier3_claude_fails_cloudflare_fallback_succeeds(client, monkeypatch):
    install_completion_mocks(monkeypatch, "complex")
    install_fake_provider(
        monkeypatch,
        [
            RuntimeError("Anthropic credit balance is too low"),
            fake_result("cloudflare", "@cf/zai-org/glm-4.7-flash"),
        ],
    )

    resp = client.post("/api/v1/completions", json={"prompt": "Complex architectural design fallback"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["provider"] == "cloudflare"
    assert data["model"] == "@cf/zai-org/glm-4.7-flash"
    assert data["routing"]["fallback_used"] is True
    assert data["routing"]["primary_provider"] == "claude"
    assert data["routing"]["final_provider"] == "cloudflare"
    # Cloudflare GLM cost is unknown; actual_cost must be None
    assert data["actual_cost"] is None


def test_both_tier1_providers_fail_returns_503(client, monkeypatch):
    install_completion_mocks(monkeypatch, "simple")
    install_fake_provider(
        monkeypatch,
        [
            RuntimeError("Ollama failed"),
            RuntimeError("Groq failed"),
            RuntimeError("Gemini failed"),
            RuntimeError("OpenAI failed"),
            RuntimeError("Claude failed"),
            RuntimeError("Cloudflare failed"),
        ],
    )

    resp = client.post("/api/v1/completions", json={"prompt": "Fail both"})
    assert resp.status_code == 503
    err = resp.json()["detail"]
    assert "No eligible LLM provider is available" in err["message"]
