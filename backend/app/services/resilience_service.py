"""Failure classification, bounded retries, circuit breakers, and local Ollama probing."""
from __future__ import annotations

from dataclasses import dataclass
import logging
import threading
import time
from typing import Callable, TypeVar

import requests

logger = logging.getLogger(__name__)
T = TypeVar("T")


class ErrorCategory:
    NON_RETRYABLE_AUTH = "non_retryable_auth"
    RATE_LIMIT_OR_QUOTA = "rate_limit_or_quota"
    TRANSIENT_NETWORK = "transient_network"
    UNKNOWN = "unknown"


def classify_provider_error(exc: Exception) -> str:
    """Classify a provider exception so invalid credentials are never retried."""
    msg = str(exc).lower()
    if (
        "not configured" in msg
        or "invalid api key" in msg
        or "invalid x-api-key" in msg
        or "authentication_error" in msg
        or "unauthorized" in msg
        or "401" in msg
        or "403" in msg
        or "api_key_invalid" in msg
        or "api key not valid" in msg
        or "incorrect api key" in msg
        or "expired" in msg
        or "credit balance" in msg
        or "plans & billing" in msg
    ):
        return ErrorCategory.NON_RETRYABLE_AUTH

    if "429" in msg or "rate limit" in msg or "rate_limit" in msg or "quota" in msg:
        return ErrorCategory.RATE_LIMIT_OR_QUOTA

    if (
        isinstance(exc, (requests.Timeout, requests.ConnectionError))
        or "timeout" in msg
        or "timed out" in msg
        or "connection" in msg
        or "500" in msg
        or "502" in msg
        or "503" in msg
        or "504" in msg
        or "overloaded" in msg
    ):
        return ErrorCategory.TRANSIENT_NETWORK

    return ErrorCategory.UNKNOWN


@dataclass
class _CircuitState:
    consecutive_failures: int = 0
    opened_until: float = 0.0
    last_error_category: str | None = None


class ProviderCircuitBreaker:
    """Thread-safe per-(user, provider) circuit breaker with automatic cooldown recovery."""

    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_seconds: float = 30.0,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._circuits: dict[tuple[int | None, str], _CircuitState] = {}

    def is_open(self, user_id: int | None, provider: str) -> bool:
        key = (user_id, provider)
        with self._lock:
            state = self._circuits.get(key)
            if state is None:
                return False
            if state.opened_until > time.monotonic():
                return True
            if state.opened_until > 0.0:
                # Cooldown expired -> half-open/reset so provider can recover
                state.opened_until = 0.0
                state.consecutive_failures = 0
            return False

    def record_success(self, user_id: int | None, provider: str) -> None:
        key = (user_id, provider)
        with self._lock:
            self._circuits.pop(key, None)

    def record_failure(self, user_id: int | None, provider: str, category: str) -> None:
        key = (user_id, provider)
        with self._lock:
            state = self._circuits.setdefault(key, _CircuitState())
            state.consecutive_failures += 1
            state.last_error_category = category
            if state.consecutive_failures >= self._failure_threshold:
                state.opened_until = time.monotonic() + self._cooldown_seconds

    def reset(self) -> None:
        with self._lock:
            self._circuits.clear()


circuit_breaker = ProviderCircuitBreaker()


def execute_with_bounded_retry(
    fn: Callable[[], T],
    max_retries: int = 1,
    base_backoff_s: float = 0.25,
) -> T:
    """Execute a provider call with bounded exponential backoff on transient errors only."""
    attempt = 0
    while True:
        try:
            return fn()
        except Exception as exc:
            category = classify_provider_error(exc)
            if category != ErrorCategory.TRANSIENT_NETWORK or attempt >= max_retries:
                raise
            attempt += 1
            time.sleep(base_backoff_s * (2 ** (attempt - 1)))


def check_local_ollama_available(
    base_url: str = "http://127.0.0.1:11434",
    preferred_model: str = "llama3.2:3b",
) -> tuple[bool, str | None]:
    """Probe local Ollama daemon quickly (1s timeout) without external internet."""
    try:
        resp = requests.get(f"{base_url.rstrip('/')}/api/tags", timeout=1.0)
        if resp.status_code != 200:
            return False, None
        data = resp.json()
        models = [m.get("name") for m in data.get("models", []) if m.get("name")]
        if not models:
            return False, None
        if preferred_model in models:
            return True, preferred_model
        return True, models[0]
    except Exception:
        return False, None


def generate_with_local_ollama(
    prompt: str,
    model: str,
    base_url: str = "http://127.0.0.1:11434",
    messages: list[dict[str, str]] | None = None,
    timeout: float = 20.0,
) -> dict:
    """Generate a response using a local Ollama instance (/api/chat)."""
    chat_messages = messages or [{"role": "user", "content": prompt}]
    t0 = time.perf_counter()
    resp = requests.post(
        f"{base_url.rstrip('/')}/api/chat",
        json={
            "model": model,
            "messages": chat_messages,
            "stream": False,
        },
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Local Ollama error ({resp.status_code}): {resp.text[:200]}")

    latency_ms = int((time.perf_counter() - t0) * 1000)
    data = resp.json()
    output = (data.get("message") or {}).get("content", "") or data.get("response", "")
    input_tokens = int(data.get("prompt_eval_count") or 0)
    output_tokens = int(data.get("eval_count") or 0)
    return {
        "output": output,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "provider_latency_ms": latency_ms,
        "provider": "ollama",
        "model": model,
    }
