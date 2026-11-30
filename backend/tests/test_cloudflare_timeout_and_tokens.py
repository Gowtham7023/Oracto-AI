"""Tests for Cloudflare Workers AI Timeout (60s) and Token Cap (2048)
===================================================================
1. Verify Cloudflare timeout is 60 seconds.
2. Verify Cloudflare requests with max_tokens 4096 send max_tokens 2048.
3. Verify Cloudflare requests with max_tokens 1024 still send max_tokens 1024.
4. Verify other providers retain their original max_tokens values.
5. Verify Claude failure triggers Cloudflare fallback.
6. Verify successful Cloudflare fallback records fallback_used = True.
7. Verify Cloudflare timeout still produces a controlled error.
"""
from unittest.mock import MagicMock, Mock, patch
import pytest
import requests

from app.core.config import settings
from app.services.provider_service import ProviderService
from tests.test_api import (
    fake_result,
    install_completion_mocks,
    install_fake_provider,
)


def _setup_cf_credentials(monkeypatch):
    monkeypatch.setattr("app.services.provider_service.settings.cloudflare_account_id", "test-acc-id")
    monkeypatch.setattr("app.services.provider_service.settings.cloudflare_api_token", "test-token")
    monkeypatch.setattr("app.services.provider_service.settings.cloudflare_timeout", 60.0)


def test_cloudflare_timeout_is_60_seconds(monkeypatch):
    """Verify Cloudflare timeout default setting and request timeout argument."""
    # Ensure config setting defaults to 60.0s
    assert settings.cloudflare_timeout == 60.0

    _setup_cf_credentials(monkeypatch)
    captured_kwargs = {}

    def mock_post(url, **kwargs):
        captured_kwargs.update(kwargs)
        resp = Mock()
        resp.status_code = 200
        resp.json.return_value = {
            "success": True,
            "result": {"response": "ok", "usage": {"prompt_tokens": 5, "completion_tokens": 5}},
        }
        return resp

    monkeypatch.setattr("app.services.provider_service.requests.post", mock_post)

    ProviderService()._generate_cloudflare(
        model="@cf/zai-org/glm-4.7-flash",
        prompt="Test prompt",
        temperature=0.15,
        max_tokens=2048,
        on_request_start=None,
    )

    assert captured_kwargs["timeout"] == 60.0


def test_cloudflare_caps_max_tokens_at_2048_when_given_4096(monkeypatch):
    """Verify Cloudflare requests with max_tokens 4096 send max_tokens 2048."""
    _setup_cf_credentials(monkeypatch)
    captured_kwargs = {}

    def mock_post(url, **kwargs):
        captured_kwargs.update(kwargs)
        resp = Mock()
        resp.status_code = 200
        resp.json.return_value = {
            "success": True,
            "result": {"response": "capped", "usage": {"prompt_tokens": 10, "completion_tokens": 20}},
        }
        return resp

    monkeypatch.setattr("app.services.provider_service.requests.post", mock_post)

    ProviderService()._generate_cloudflare(
        model="@cf/zai-org/glm-4.7-flash",
        prompt="Complex reasoning task",
        temperature=0.15,
        max_tokens=4096,
        on_request_start=None,
    )

    payload = captured_kwargs["json"]
    assert payload["max_tokens"] == 2048


def test_cloudflare_preserves_max_tokens_when_under_cap(monkeypatch):
    """Verify Cloudflare requests with max_tokens 1024 still send max_tokens 1024."""
    _setup_cf_credentials(monkeypatch)
    captured_kwargs = {}

    def mock_post(url, **kwargs):
        captured_kwargs.update(kwargs)
        resp = Mock()
        resp.status_code = 200
        resp.json.return_value = {
            "success": True,
            "result": {"response": "preserved", "usage": {"prompt_tokens": 10, "completion_tokens": 20}},
        }
        return resp

    monkeypatch.setattr("app.services.provider_service.requests.post", mock_post)

    ProviderService()._generate_cloudflare(
        model="@cf/zai-org/glm-4.7-flash",
        prompt="Moderate task",
        temperature=0.15,
        max_tokens=1024,
        on_request_start=None,
    )

    payload = captured_kwargs["json"]
    assert payload["max_tokens"] == 1024


def test_other_providers_retain_original_max_tokens(monkeypatch):
    """Verify other providers (e.g. OpenAI, Groq, Ollama) retain 4096 without capping."""
    # Test OpenAI
    monkeypatch.setattr("app.services.provider_service.settings.openai_api_key", "test-key")
    with patch("app.services.provider_service.OpenAI") as mock_openai:
        mock_client = MagicMock()
        mock_openai.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="resp"))],
            usage=MagicMock(prompt_tokens=5, completion_tokens=5),
        )

        ProviderService()._generate_openai(
            model="gpt-4o-mini",
            prompt="Test",
            temperature=0.15,
            max_tokens=4096,
            on_request_start=None,
        )

        _, kwargs = mock_client.chat.completions.create.call_args
        assert kwargs["max_tokens"] == 4096

    # Test Groq
    monkeypatch.setattr("app.services.provider_service.settings.groq_api_key", "test-key")
    with patch("app.services.provider_service.OpenAI") as mock_groq:
        mock_client = MagicMock()
        mock_groq.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="resp"))],
            usage=MagicMock(prompt_tokens=5, completion_tokens=5),
        )

        ProviderService()._generate_groq(
            model="qwen/qwen3.8-27b",
            prompt="Test",
            temperature=0.15,
            max_tokens=4096,
            on_request_start=None,
        )

        _, kwargs = mock_client.chat.completions.create.call_args
        assert kwargs["max_tokens"] == 4096


def test_claude_failure_triggers_cloudflare_fallback_and_records_fallback(client, monkeypatch):
    """Verify Claude failure triggers Cloudflare fallback and records fallback_used = True."""
    _setup_cf_credentials(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")

    attempts = install_fake_provider(
        monkeypatch,
        [
            ValueError("Anthropic API credit balance is too low."),
            fake_result("cloudflare", "@cf/zai-org/glm-4.7-flash"),
        ],
    )

    resp = client.post("/api/v1/completions", json={"prompt": "Design a distributed consensus protocol"})
    assert resp.status_code == 200
    data = resp.json()

    # Verified fallback was used and correct providers are tracked
    assert data["provider"] == "cloudflare"
    assert data["model"] == "@cf/zai-org/glm-4.7-flash"
    assert data["routing"]["fallback_used"] is True
    assert data["routing"]["primary_provider"] == "claude"
    assert data["routing"]["final_provider"] == "cloudflare"
    assert data["routing"]["fallback_reason"] == "The primary provider failed; a tier-eligible fallback succeeded."

    # Both providers were attempted in order
    assert len(attempts) == 2
    assert attempts[0] == ("claude", "claude-sonnet-4-6")
    assert attempts[1] == ("cloudflare", "@cf/zai-org/glm-4.7-flash")


def test_cloudflare_timeout_produces_controlled_error(monkeypatch):
    """Verify Cloudflare timeout produces a controlled requests.Timeout exception with 60s."""
    _setup_cf_credentials(monkeypatch)

    def mock_timeout_post(url, **kwargs):
        raise requests.Timeout("Connection timed out")

    monkeypatch.setattr("app.services.provider_service.requests.post", mock_timeout_post)

    with pytest.raises(requests.Timeout, match="Cloudflare GLM request timed out after 60.0s"):
        ProviderService()._generate_cloudflare(
            model="@cf/zai-org/glm-4.7-flash",
            prompt="Very complex prompt",
            temperature=0.15,
            max_tokens=4096,
            on_request_start=None,
        )
