"""Lightweight in-memory sliding-window rate limiter for public cloud deployment."""
from __future__ import annotations

from collections import defaultdict, deque
import os
import threading
import time

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int, name: str) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.name = name
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        """Record a hit for `key` and raise HTTP 429 if limit is exceeded."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded for {self.name}. Please retry shortly.",
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


auth_limiter = SlidingWindowRateLimiter(max_requests=25, window_seconds=60, name="auth")
completions_limiter = SlidingWindowRateLimiter(max_requests=40, window_seconds=60, name="completions")
api_key_test_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60, name="api_key_test")


def _client_key(request: Request, scope: str) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    ip = forwarded or (request.client.host if request.client else "unknown")
    return f"{scope}:{ip}"


def _rate_limiting_enabled() -> bool:
    if os.getenv("PYTEST_CURRENT_TEST"):
        return False
    return os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() != "false"


def rate_limit_auth(request: Request) -> None:
    if _rate_limiting_enabled():
        auth_limiter.check(_client_key(request, "auth"))


def rate_limit_completions(request: Request) -> None:
    if _rate_limiting_enabled():
        completions_limiter.check(_client_key(request, "completions"))


def rate_limit_api_key_test(request: Request) -> None:
    if _rate_limiting_enabled():
        api_key_test_limiter.check(_client_key(request, "api_key_test"))
