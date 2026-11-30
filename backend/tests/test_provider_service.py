from unittest.mock import Mock

import requests

from app.services.provider_service import ProviderService


def test_ollama_availability_requires_api_key(monkeypatch):
    monkeypatch.setattr(
        "app.services.provider_service.settings.ollama_api_key",
        "",
    )
    available, reason = ProviderService().check_availability(
        "ollama",
        "llama3.2:3b",
    )
    assert available is False
    assert "not configured" in reason.lower()

    monkeypatch.setattr(
        "app.services.provider_service.settings.ollama_api_key",
        "test-ollama-key",
    )
    available, reason = ProviderService().check_availability(
        "ollama",
        "llama3.2:3b",
    )
    assert available is True
    assert "configured" in reason.lower()


def test_groq_and_openai_availability(monkeypatch):
    service = ProviderService()

    monkeypatch.setattr("app.services.provider_service.settings.groq_api_key", "")
    ok, reason = service.check_availability("groq", "qwen/qwen3.8-27b")
    assert ok is False

    monkeypatch.setattr("app.services.provider_service.settings.groq_api_key", "gsk-test")
    ok, reason = service.check_availability("groq", "qwen/qwen3.8-27b")
    assert ok is True

    monkeypatch.setattr("app.services.provider_service.settings.openai_api_key", "")
    ok, reason = service.check_availability("openai", "gpt-4o-mini")
    assert ok is False

    monkeypatch.setattr("app.services.provider_service.settings.openai_api_key", "sk-test")
    ok, reason = service.check_availability("openai", "gpt-4o-mini")
    assert ok is True


def test_provider_aliases_normalize():
    service = ProviderService()

    assert service.normalize_provider("Google") == "gemini"
    assert service.normalize_provider("google-gemini") == "gemini"
    assert service.normalize_provider("Anthropic") == "claude"
    assert service.normalize_provider("ollama") == "ollama"


def test_provider_connection_error_has_actionable_diagnostic():
    message = ProviderService.describe_error(
        requests.ConnectionError("Ollama server is not reachable.")
    )

    assert "Ollama server is not reachable." in message


def test_claude_credit_error_has_actionable_diagnostic():
    message = ProviderService.describe_error(
        requests.HTTPError("400 - Your credit balance is too low to access the Anthropic API.")
    )
    assert "credit balance is too low" in message.lower()
    assert "https://console.anthropic.com/settings/plans" in message


def test_claude_api_key_redaction(monkeypatch):
    monkeypatch.setattr(
        "app.services.provider_service.settings.anthropic_api_key",
        "sk-ant-test-super-secret-key-12345",
    )
    raw_error = requests.HTTPError("Failed with sk-ant-test-super-secret-key-12345 header")
    message = ProviderService.describe_error(raw_error)
    assert "sk-ant-test-super-secret-key-12345" not in message
    assert "[REDACTED]" in message


# ---------------------------------------------------------------------------
# Cloudflare Workers AI (GLM-4.7-Flash) tests
# ---------------------------------------------------------------------------


def test_cloudflare_availability_requires_credentials(monkeypatch):
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_account_id",
        "",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "",
    )
    available, reason = ProviderService().check_availability(
        "cloudflare", "@cf/zai-org/glm-4.7-flash"
    )
    assert available is False
    assert "not configured" in reason.lower()


def test_cloudflare_availability_requires_both_credentials(monkeypatch):
    # account ID set but token empty → still unavailable
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_account_id",
        "abc123",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "",
    )
    available, reason = ProviderService().check_availability(
        "cloudflare", "@cf/zai-org/glm-4.7-flash"
    )
    assert available is False
    assert "not configured" in reason.lower()


def test_cloudflare_availability_succeeds_when_configured(monkeypatch):
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_account_id",
        "my-account-id",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "my-api-token",
    )
    available, reason = ProviderService().check_availability(
        "cloudflare", "@cf/zai-org/glm-4.7-flash"
    )
    assert available is True
    assert "configured" in reason.lower()


def test_cloudflare_provider_alias_normalizes():
    service = ProviderService()
    assert service.normalize_provider("cloudflare") == "cloudflare"
    assert service.normalize_provider("cf") == "cloudflare"


def test_cloudflare_generate_raises_when_credentials_missing(monkeypatch):
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_account_id",
        "",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "",
    )
    import pytest as _pytest
    with _pytest.raises(ValueError, match="Cloudflare account ID or API token is not configured"):
        ProviderService()._generate_cloudflare(
            model="@cf/zai-org/glm-4.7-flash",
            prompt="Hello",
            temperature=0.0,
            max_tokens=64,
            on_request_start=None,
        )


def test_cloudflare_generate_success(monkeypatch):
    """Verify _generate_cloudflare correctly parses a Cloudflare Workers AI response."""
    from unittest.mock import Mock

    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_account_id",
        "test-account-id",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "test-token",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_timeout",
        30.0,
    )

    fake_resp = Mock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "success": True,
        "result": {
            "response": "GLM answer here.",
            "usage": {
                "prompt_tokens": 15,
                "completion_tokens": 40,
            },
        },
        "errors": [],
        "messages": [],
    }

    monkeypatch.setattr(
        "app.services.provider_service.requests.post",
        lambda *args, **kwargs: fake_resp,
    )

    result = ProviderService()._generate_cloudflare(
        model="@cf/zai-org/glm-4.7-flash",
        prompt="Solve a complex problem.",
        temperature=0.0,
        max_tokens=256,
        on_request_start=None,
    )

    assert result["output"] == "GLM answer here."
    assert result["input_tokens"] == 15
    assert result["output_tokens"] == 40
    assert result["total_tokens"] == 55
    assert "provider_latency_ms" in result


def test_cloudflare_api_token_redaction(monkeypatch):
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "cf-top-secret-token-9999",
    )
    raw_error = requests.HTTPError("Failed with cf-top-secret-token-9999 header")
    message = ProviderService.describe_error(raw_error)
    assert "cf-top-secret-token-9999" not in message
    assert "[REDACTED]" in message


def test_cloudflare_http_error_raises(monkeypatch):
    """Verify non-200 response from Cloudflare raises HTTPError."""
    from unittest.mock import Mock

    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_account_id",
        "test-account-id",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "test-token",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_timeout",
        30.0,
    )

    fake_resp = Mock()
    fake_resp.status_code = 403
    fake_resp.text = "Authentication error"
    fake_resp.json.return_value = {"errors": [{"message": "Invalid token"}]}

    monkeypatch.setattr(
        "app.services.provider_service.requests.post",
        lambda *args, **kwargs: fake_resp,
    )

    import pytest as _pytest
    with _pytest.raises(requests.HTTPError, match="Cloudflare API error \\(403\\)"):
        ProviderService()._generate_cloudflare(
            model="@cf/zai-org/glm-4.7-flash",
            prompt="Hello",
            temperature=0.0,
            max_tokens=64,
            on_request_start=None,
        )
