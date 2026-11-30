"""Integration tests for Cloudflare GLM-4.7-Flash Tier 3 routing.

Ten required scenarios:
1.  Claude succeeds → GLM not called.
2.  Claude times out → GLM called as fallback.
3.  Claude returns API error → GLM called as fallback.
4.  GLM succeeds as fallback → provider=cloudflare, correct model recorded.
5.  Both Claude and GLM fail → 503 returned.
6.  Cloudflare credentials missing → Claude works alone (no GLM attempted).
7.  Tier 1 unchanged → ollama selected for simple.
8.  Tier 2 unchanged → gemini selected for moderate.
9.  GLM never called when Claude succeeds (explicit call-list assertion).
10. No infinite retry loop when both Tier 3 models fail.
"""

import time

import pytest
import requests as req_lib

from tests.test_api import (
    QUALITY_PASS,
    fake_result,
    install_completion_mocks,
    install_fake_provider,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_cloudflare_available(monkeypatch):
    """Patch settings so Cloudflare credentials appear configured."""
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_account_id",
        "test-account-id",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "test-api-token",
    )


def _make_cloudflare_unavailable(monkeypatch):
    """Patch settings so Cloudflare credentials are absent."""
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_account_id",
        "",
    )
    monkeypatch.setattr(
        "app.services.provider_service.settings.cloudflare_api_token",
        "",
    )


# ---------------------------------------------------------------------------
# Scenario 1: Claude succeeds → GLM not called
# ---------------------------------------------------------------------------


def test_claude_succeeds_glm_not_called(client, monkeypatch):
    """When Claude succeeds, the Cloudflare GLM must never be called."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")
    attempts = install_fake_provider(
        monkeypatch,
        [fake_result("claude", "claude-sonnet-4-6")],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Design a distributed system."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "claude"
    # Exactly one provider attempt — GLM was never tried.
    assert len(attempts) == 1
    assert attempts[0] == ("claude", "claude-sonnet-4-6")


# ---------------------------------------------------------------------------
# Scenario 2: Claude times out → GLM called as fallback
# ---------------------------------------------------------------------------


def test_claude_timeout_triggers_glm_fallback(client, monkeypatch):
    """When Claude times out, GLM-4.7-Flash must be called as the fallback."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")
    attempts = install_fake_provider(
        monkeypatch,
        [
            req_lib.Timeout("Claude timed out"),
            fake_result("cloudflare", "@cf/zai-org/glm-4.7-flash"),
        ],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Design a distributed system."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "cloudflare"
    assert body["routing"]["fallback_used"] is True
    attempted_providers = [p for p, _ in attempts]
    assert "claude" in attempted_providers
    assert "cloudflare" in attempted_providers


# ---------------------------------------------------------------------------
# Scenario 3: Claude API error → GLM called as fallback
# ---------------------------------------------------------------------------


def test_claude_api_error_triggers_glm_fallback(client, monkeypatch):
    """When Claude returns an API error, GLM-4.7-Flash must be called."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")
    attempts = install_fake_provider(
        monkeypatch,
        [
            RuntimeError("Anthropic API error (500): Internal Server Error"),
            fake_result("cloudflare", "@cf/zai-org/glm-4.7-flash"),
        ],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Design a distributed system."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "cloudflare"
    assert body["routing"]["fallback_used"] is True
    attempted_providers = [p for p, _ in attempts]
    assert "claude" in attempted_providers
    assert "cloudflare" in attempted_providers


# ---------------------------------------------------------------------------
# Scenario 4: GLM succeeds → correct provider/model recorded in DB
# ---------------------------------------------------------------------------


def test_glm_fallback_records_cloudflare_provider(client, monkeypatch):
    """When GLM-4.7-Flash responds, the response must record provider=cloudflare."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")
    install_fake_provider(
        monkeypatch,
        [
            RuntimeError("Claude unavailable"),
            fake_result("cloudflare", "@cf/zai-org/glm-4.7-flash", output="GLM says hello"),
        ],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Design a distributed system."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "cloudflare"
    assert body["model"] == "@cf/zai-org/glm-4.7-flash"
    assert body["output"] == "GLM says hello"
    assert body["routing"]["fallback_used"] is True
    assert body["routing"]["final_provider"] == "cloudflare"


# ---------------------------------------------------------------------------
# Scenario 5: Both Claude and GLM fail → 503 returned
# ---------------------------------------------------------------------------


def test_both_tier3_fail_returns_503(client, monkeypatch):
    """When both Claude and GLM fail, the API must return 503."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")
    attempts = install_fake_provider(
        monkeypatch,
        [
            RuntimeError("Claude failed"),
            RuntimeError("GLM also failed"),
        ],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Design a distributed system."},
    )

    assert response.status_code == 503
    # Both Tier 3 models were tried before giving up.
    assert len(attempts) == 2
    detail = response.json()["detail"]
    assert detail["required_tier"] == 3


# ---------------------------------------------------------------------------
# Scenario 6: Cloudflare credentials missing → Claude works alone
# ---------------------------------------------------------------------------


def test_no_cloudflare_credentials_claude_works_alone(client, monkeypatch):
    """When Cloudflare credentials are absent, Claude is selected and GLM is never tried."""
    _make_cloudflare_unavailable(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")
    attempts = install_fake_provider(
        monkeypatch,
        [fake_result("claude", "claude-sonnet-4-6")],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Design a distributed system."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "claude"
    # Only Claude was attempted (GLM was excluded because credentials are absent).
    attempted_providers = [p for p, _ in attempts]
    assert "cloudflare" not in attempted_providers
    assert "claude" in attempted_providers


# ---------------------------------------------------------------------------
# Scenario 7: Tier 1 unchanged — ollama for simple
# ---------------------------------------------------------------------------


def test_tier1_unchanged_uses_ollama(client, monkeypatch):
    """Tier 1 routing must remain unchanged: ollama for simple complexity."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "simple")
    attempts = install_fake_provider(
        monkeypatch,
        [fake_result("ollama", "llama3.2:3b")],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "What is Python?"},
    )

    assert response.status_code == 200
    assert response.json()["provider"] == "ollama"
    assert attempts[0] == ("ollama", "llama3.2:3b")


# ---------------------------------------------------------------------------
# Scenario 8: Tier 2 unchanged — gemini for moderate
# ---------------------------------------------------------------------------


def test_tier2_unchanged_uses_gemini(client, monkeypatch):
    """Tier 2 routing must remain unchanged: gemini for moderate complexity."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "moderate")
    attempts = install_fake_provider(
        monkeypatch,
        [fake_result("gemini", "gemini-3.8-flash")],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Compare Python and Java."},
    )

    assert response.status_code == 200
    assert response.json()["provider"] == "gemini"
    assert attempts[0] == ("gemini", "gemini-3.8-flash")


# ---------------------------------------------------------------------------
# Scenario 9: GLM never called when Claude succeeds (explicit call-list)
# ---------------------------------------------------------------------------


def test_glm_call_list_empty_when_claude_succeeds(client, monkeypatch):
    """Explicit call-list assertion: GLM provider must not appear when Claude succeeds."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")
    attempts = install_fake_provider(
        monkeypatch,
        [fake_result("claude", "claude-sonnet-4-6", output="Claude wins")],
    )

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Explain quantum computing."},
    )

    assert response.status_code == 200
    assert response.json()["output"] == "Claude wins"
    # Cloudflare must NOT appear in the attempt list.
    assert all(provider != "cloudflare" for provider, _ in attempts)
    assert len(attempts) == 1


# ---------------------------------------------------------------------------
# Scenario 10: No infinite retry loop when both Tier 3 models fail
# ---------------------------------------------------------------------------


def test_no_infinite_retry_when_both_tier3_fail(client, monkeypatch):
    """The fallback loop must terminate after trying all Tier 3 models once."""
    _make_cloudflare_available(monkeypatch)
    install_completion_mocks(monkeypatch, "complex")
    call_count = [0]

    def failing_generate(**kwargs):
        call_count[0] += 1
        kwargs["on_request_start"]()
        # Always raise — if there's an infinite loop this will run many times
        raise RuntimeError(f"Failure #{call_count[0]}")

    monkeypatch.setattr("app.api.routes.provider_service.generate", failing_generate)

    response = client.post(
        "/api/v1/completions",
        json={"prompt": "Design a distributed system."},
    )

    assert response.status_code == 503
    # Must be exactly 2 attempts: claude then cloudflare.  No retries, no loop.
    assert call_count[0] == 2
