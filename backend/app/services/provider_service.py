from __future__ import annotations

from collections.abc import Callable
import logging
import time
from typing import TYPE_CHECKING

import requests
from openai import APIError, OpenAI

from app.core.config import settings

if TYPE_CHECKING:
    from app.services.api_key_service import ProviderCredentials


logger = logging.getLogger(__name__)


class ProviderService:
    PROVIDER_ALIASES = {
        "ollama": "ollama",
        "gemini": "gemini",
        "google": "gemini",
        "google_gemini": "gemini",
        "claude": "claude",
        "anthropic": "claude",
        "cloudflare": "cloudflare",
        "cf": "cloudflare",
        "groq": "groq",
        "openai": "openai",
    }

    @classmethod
    def normalize_provider(cls, provider: str) -> str:
        normalized = provider.strip().lower().replace("-", "_")
        try:
            return cls.PROVIDER_ALIASES[normalized]
        except KeyError as exc:
            raise ValueError(f"Unsupported provider: {provider}") from exc

    def check_availability(
        self,
        provider: str,
        model: str,
        credentials: ProviderCredentials | None = None,
    ) -> tuple[bool, str]:
        try:
            normalized_provider = self.normalize_provider(provider)
        except ValueError as exc:
            return False, str(exc)

        if credentials is not None:
            if not (credentials.api_key or "").strip():
                return False, f"Configure your API keys to use {normalized_provider}."
            if normalized_provider == "cloudflare" and not (credentials.account_id or "").strip():
                return False, "Cloudflare Account ID is required."
            return True, f"{normalized_provider} user API key is configured."

        if not settings.allow_env_provider_fallback:
            return False, f"Configure your API keys to use {normalized_provider}."

        if normalized_provider == "ollama":
            if not settings.ollama_api_key.strip():
                return False, "Ollama API key is not configured."
            return True, "Ollama Cloud API key is configured."

        if normalized_provider == "groq":
            if not settings.groq_api_key.strip():
                return False, "Groq API key is not configured."
            return True, "Groq API key is configured."

        if normalized_provider == "openai":
            if not settings.openai_api_key.strip():
                return False, "OpenAI API key is not configured."
            return True, "OpenAI API key is configured."

        if normalized_provider == "cloudflare":
            if not settings.cloudflare_account_id.strip() or not settings.cloudflare_api_token.strip():
                return False, "Cloudflare account ID or API token is not configured."
            return True, "Cloudflare credentials are configured."

        api_key = (
            settings.gemini_api_key
            if normalized_provider == "gemini"
            else settings.anthropic_api_key
        )
        if not api_key.strip():
            return False, f"{normalized_provider} API key is not configured."

        return True, f"{normalized_provider} API key is configured."

    @staticmethod
    def describe_error(
        error: Exception,
        extra_secrets: list[str] | None = None,
    ) -> str:
        if isinstance(error, (requests.RequestException, APIError, ValueError)):
            message = str(error).strip() or type(error).__name__
        else:
            message = type(error).__name__

        msg_lower = message.lower()
        if "credit balance is too low" in msg_lower or "plans & billing" in msg_lower:
            message = (
                "Anthropic API credit balance is too low. "
                "Please add credits at https://console.anthropic.com/settings/plans."
            )
        elif "invalid x-api-key" in msg_lower or "authentication_error" in msg_lower:
            message = "Anthropic API key is invalid or unauthorized."
        elif "rate_limit_error" in msg_lower or "rate limit" in msg_lower:
            message = "API rate limit exceeded. Please retry later."
        elif "overloaded" in msg_lower:
            message = "Anthropic Claude API is temporarily overloaded. Please retry later."
        elif "invalid api key" in msg_lower and "groq" in msg_lower:
            message = "Groq API key is invalid or unauthorized."
        elif ("invalid_api_key" in msg_lower or "incorrect api key" in msg_lower) and "openai" in msg_lower:
            message = "OpenAI API key is invalid or unauthorized."
        elif "api_key_invalid" in msg_lower or "api key not valid" in msg_lower:
            message = "Google Gemini API key is invalid or unauthorized."

        secrets_to_redact = [
            settings.gemini_api_key,
            settings.anthropic_api_key,
            settings.cloudflare_api_token,
            settings.ollama_api_key,
            settings.groq_api_key,
            settings.openai_api_key,
        ]
        if extra_secrets:
            secrets_to_redact.extend(extra_secrets)

        for secret in secrets_to_redact:
            if secret and secret.strip():
                message = message.replace(secret.strip(), "[REDACTED]")
        return message[:500]

    @staticmethod
    def _resolve_key(
        credentials: ProviderCredentials | None,
        env_value: str,
        provider_label: str,
    ) -> str:
        if credentials is not None:
            key = (credentials.api_key or "").strip()
        elif settings.allow_env_provider_fallback:
            key = (env_value or "").strip()
        else:
            key = ""
        if not key:
            raise ValueError(f"{provider_label} API key is not configured.")
        return key

    def test_connection(
        self,
        provider: str,
        credentials: ProviderCredentials,
    ) -> tuple[bool, str]:
        """Validate provider credentials using the smallest practical request."""
        norm = self.normalize_provider(provider)
        api_key = (credentials.api_key or "").strip()
        if not api_key:
            return False, "API key is required."

        secrets = [api_key]
        if credentials.account_id:
            secrets.append(credentials.account_id.strip())

        try:
            if norm == "openai":
                resp = requests.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    return True, "OpenAI API key verified successfully."
                if resp.status_code in (401, 403):
                    return False, "Invalid or unauthorized OpenAI API key."
                return False, f"OpenAI validation failed ({resp.status_code})."

            if norm == "groq":
                resp = requests.get(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    return True, "Groq API key verified successfully."
                if resp.status_code in (401, 403):
                    return False, "Invalid or unauthorized Groq API key."
                return False, f"Groq validation failed ({resp.status_code})."

            if norm == "gemini":
                resp = requests.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"key": api_key, "pageSize": 1},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    return True, "Google Gemini API key verified successfully."
                if resp.status_code in (400, 401, 403):
                    return False, "Invalid or unauthorized Google Gemini API key."
                return False, f"Gemini validation failed ({resp.status_code})."

            if norm == "ollama":
                base_url = (
                    (credentials.base_url or settings.ollama_base_url or "https://ollama.com")
                    .strip()
                    .rstrip("/")
                )
                models_url = f"{base_url}/v1/models" if not base_url.endswith("/v1") else f"{base_url}/models"
                resp = requests.get(
                    models_url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    return True, "Ollama Cloud API key verified successfully."
                if resp.status_code in (401, 403):
                    return False, "Invalid or unauthorized Ollama Cloud API key."
                return False, f"Ollama validation failed ({resp.status_code})."

            if norm == "cloudflare":
                account_id = (credentials.account_id or "").strip()
                if not account_id:
                    return False, "Cloudflare Account ID is required."
                resp = requests.get(
                    f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/models/search",
                    params={"per_page": 1},
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=10.0,
                )
                if resp.status_code == 200 and resp.json().get("success"):
                    return True, "Cloudflare Workers AI credentials verified successfully."
                if resp.status_code in (401, 403):
                    return False, "Invalid or unauthorized Cloudflare API token or Account ID."
                return False, f"Cloudflare validation failed ({resp.status_code})."

            if norm == "claude":
                resp = requests.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": "claude-3-haiku-20240307",
                        "max_tokens": 1,
                        "messages": [{"role": "user", "content": "hi"}],
                    },
                    timeout=12.0,
                )
                if resp.status_code == 200:
                    return True, "Anthropic Claude API key verified successfully."
                err_msg = ""
                try:
                    err_msg = resp.json().get("error", {}).get("message", "")
                except Exception:
                    err_msg = resp.text[:200]
                err_lower = err_msg.lower()
                if "credit balance" in err_lower or "plans & billing" in err_lower:
                    return False, "Anthropic API credit balance is too low."
                if resp.status_code in (401, 403) or "authentication" in err_lower:
                    return False, "Invalid or unauthorized Anthropic Claude API key."
                return False, f"Anthropic validation failed ({resp.status_code})."

            return False, f"Unsupported provider: {provider}"
        except requests.Timeout:
            return False, f"Connection to {norm} timed out."
        except Exception as exc:
            return False, self.describe_error(exc, extra_secrets=secrets)

    def generate(
        self,
        provider: str,
        model: str,
        prompt: str,
        temperature: float = 0.0,
        max_tokens: int = 256,
        on_request_start: Callable[[], None] | None = None,
        credentials: ProviderCredentials | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> dict:

        normalized_provider = self.normalize_provider(provider)
        chat_messages = messages if messages else [{"role": "user", "content": prompt}]

        if normalized_provider == "ollama":
            result = self._generate_ollama(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
                credentials=credentials,
                messages=chat_messages,
            )

        elif normalized_provider == "gemini":
            result = self._generate_gemini(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
                credentials=credentials,
                messages=chat_messages,
            )

        elif normalized_provider == "claude":
            result = self._generate_claude(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
                credentials=credentials,
                messages=chat_messages,
            )

        elif normalized_provider == "cloudflare":
            result = self._generate_cloudflare(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
                credentials=credentials,
                messages=chat_messages,
            )

        elif normalized_provider == "groq":
            result = self._generate_groq(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
                credentials=credentials,
                messages=chat_messages,
            )

        elif normalized_provider == "openai":
            result = self._generate_openai(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
                credentials=credentials,
                messages=chat_messages,
            )

        else:
            raise ValueError(f"Unsupported provider after normalization: {normalized_provider}")

        result["provider"] = normalized_provider
        result["model"] = model

        return result

    def _generate_ollama(
        self,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        on_request_start: Callable[[], None] | None,
        credentials: ProviderCredentials | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> dict:
        """Generate a response using Ollama Cloud API (OpenAI-compatible /v1).

        Base URL defaults to https://ollama.com.
        Endpoint: https://ollama.com/v1/chat/completions
        Authentication: Bearer {api_key}
        """
        api_key = self._resolve_key(credentials, settings.ollama_api_key, "Ollama")

        # Ensure base URL points to /v1
        raw_base = (
            credentials.base_url
            if (credentials is not None and credentials.base_url)
            else settings.ollama_base_url
        )
        base_url = raw_base.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"

        client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=settings.ollama_timeout,
            max_retries=0,
        )

        chat_messages = messages or [{"role": "user", "content": prompt}]

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()

        response = client.chat.completions.create(
            model=model,
            messages=chat_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        response_received_at = time.perf_counter()

        output = response.choices[0].message.content or ""
        usage = response.usage
        input_tokens = usage.prompt_tokens if usage else 0
        output_tokens = usage.completion_tokens if usage else 0

        return {
            "output": output,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "provider_latency_ms": int((response_received_at - start_time) * 1000),
            "_response_received_at": response_received_at,
        }

    def _generate_groq(
        self,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        on_request_start: Callable[[], None] | None,
        credentials: ProviderCredentials | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> dict:
        """Generate a response using the Groq Cloud API (OpenAI-compatible).

        Groq serves as the Tier 1 secondary fallback.
        Base URL: https://api.groq.com/openai/v1
        Authentication: Bearer {api_key}
        """
        api_key = self._resolve_key(credentials, settings.groq_api_key, "Groq")

        client = OpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            timeout=settings.groq_timeout,
            max_retries=0,
        )

        chat_messages = messages or [{"role": "user", "content": prompt}]

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()

        response = client.chat.completions.create(
            model=model,
            messages=chat_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        response_received_at = time.perf_counter()

        output = response.choices[0].message.content or ""
        usage = response.usage
        input_tokens = usage.prompt_tokens if usage else 0
        output_tokens = usage.completion_tokens if usage else 0

        return {
            "output": output,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "provider_latency_ms": int((response_received_at - start_time) * 1000),
            "_response_received_at": response_received_at,
        }

    def _generate_openai(
        self,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        on_request_start: Callable[[], None] | None,
        credentials: ProviderCredentials | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> dict:
        """Generate a response using the official OpenAI API.

        OpenAI serves as the Tier 2 secondary fallback.
        Authentication: Bearer {api_key}
        """
        api_key = self._resolve_key(credentials, settings.openai_api_key, "OpenAI")

        client = OpenAI(
            api_key=api_key,
            timeout=settings.openai_timeout,
            max_retries=0,
        )

        chat_messages = messages or [{"role": "user", "content": prompt}]

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()

        response = client.chat.completions.create(
            model=model,
            messages=chat_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        response_received_at = time.perf_counter()

        output = response.choices[0].message.content or ""
        usage = response.usage
        input_tokens = usage.prompt_tokens if usage else 0
        output_tokens = usage.completion_tokens if usage else 0

        return {
            "output": output,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "provider_latency_ms": int((response_received_at - start_time) * 1000),
            "_response_received_at": response_received_at,
        }

    def _generate_gemini(
        self,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        on_request_start: Callable[[], None] | None,
        credentials: ProviderCredentials | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> dict:
        api_key = self._resolve_key(credentials, settings.gemini_api_key, "Gemini")

        client = OpenAI(
            api_key=api_key,
            base_url=(
                "https://generativelanguage.googleapis.com/"
                "v1beta/openai/"
            ),
            timeout=12.0,
            max_retries=0,
        )

        chat_messages = messages or [
            {
                "role": "user",
                "content": prompt,
            }
        ]

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()

        fallback_candidates = [model]
        for candidate in ("gemini-3.1-flash-lite", "gemini-3-flash-preview"):
            if candidate not in fallback_candidates:
                fallback_candidates.append(candidate)

        last_error = None
        for candidate_model in fallback_candidates:
            try:
                response = client.chat.completions.create(
                    model=candidate_model,
                    messages=chat_messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                response_received_at = time.perf_counter()

                output = response.choices[0].message.content or ""

                usage = response.usage

                input_tokens = usage.prompt_tokens if usage else 0
                output_tokens = usage.completion_tokens if usage else 0

                return {
                    "output": output,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": input_tokens + output_tokens,
                    "provider_latency_ms": int(
                        (response_received_at - start_time) * 1000
                    ),
                    "_response_received_at": response_received_at,
                }
            except Exception as exc:
                last_error = exc
                err_str = str(exc)
                if (
                    "503" in err_str
                    or "high demand" in err_str.lower()
                    or "404" in err_str
                    or "timed out" in err_str.lower()
                ):
                    logger.warning(
                        "Gemini model '%s' failed (%s). Trying fallback candidate.",
                        candidate_model,
                        err_str[:120],
                    )
                    continue
                raise exc

        if last_error:
            raise last_error

    def _generate_claude(
        self,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        on_request_start: Callable[[], None] | None,
        credentials: ProviderCredentials | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> dict:
        api_key = self._resolve_key(credentials, settings.anthropic_api_key, "Anthropic")

        # Candidate Anthropic models to support both requested alias and canonical Claude models
        candidates = [model]
        for canonical in (
            "claude-3-7-sonnet-latest",
            "claude-3-5-sonnet-latest",
            "claude-3-5-sonnet-20241022",
            "claude-3-haiku-20240307",
        ):
            if canonical not in candidates:
                candidates.append(canonical)

        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()
        last_error = None

        chat_messages = messages or [{"role": "user", "content": prompt}]
        for candidate_model in candidates:
            payload = {
                "model": candidate_model,
                "messages": chat_messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
            try:
                resp = requests.post(
                    "https://api.anthropic.com/v1/messages",
                    headers=headers,
                    json=payload,
                    timeout=30.0,
                )
                response_received_at = time.perf_counter()

                if resp.status_code == 200:
                    data = resp.json()
                    content_blocks = data.get("content", [])
                    output = "".join(
                        b.get("text", "")
                        for b in content_blocks
                        if b.get("type") == "text"
                    )
                    usage = data.get("usage", {})
                    input_tokens = usage.get("input_tokens", 0)
                    output_tokens = usage.get("output_tokens", 0)

                    return {
                        "output": output,
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                        "total_tokens": input_tokens + output_tokens,
                        "provider_latency_ms": int(
                            (response_received_at - start_time) * 1000
                        ),
                        "_response_received_at": response_received_at,
                    }

                err_msg = resp.text
                try:
                    err_json = resp.json()
                    if "error" in err_json and "message" in err_json["error"]:
                        err_msg = err_json["error"]["message"]
                except Exception:
                    pass

                # If model not found (404), try next candidate
                if resp.status_code == 404 and "not_found" in err_msg.lower():
                    logger.warning(
                        "Claude model '%s' not found (%s). Trying next candidate.",
                        candidate_model,
                        err_msg[:120],
                    )
                    continue

                http_err = requests.HTTPError(
                    f"Anthropic API error ({resp.status_code}): {err_msg}",
                    response=resp,
                )
                last_error = http_err

                # Non-retryable billing / auth errors should abort candidate iteration immediately
                err_lower = err_msg.lower()
                if (
                    "credit balance" in err_lower
                    or "plans & billing" in err_lower
                    or resp.status_code in (401, 403)
                ):
                    raise http_err

            except requests.RequestException as exc:
                last_error = exc
                err_str = str(exc).lower()
                if "credit balance" in err_str or "plans & billing" in err_str:
                    raise exc

        if last_error:
            raise last_error
        raise RuntimeError("Claude failed to generate a response.")

    def _generate_cloudflare(
        self,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        on_request_start: Callable[[], None] | None,
        credentials: ProviderCredentials | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> dict:
        """Generate a response using the Cloudflare Workers AI REST API.

        GLM-4.7-Flash (@cf/zai-org/glm-4.7-flash) is the designated Tier 3
        fallback for complex tasks when Claude is unavailable, times out, or
        returns a provider error.

        Endpoint:
            POST https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}
        Auth:
            Authorization: Bearer {cloudflare_api_token}
        Response:
            {"result": {"response": "...", "usage": {...}}, "success": true}
        """
        api_token = (
            (credentials.api_key or "").strip()
            if credentials is not None
            else (settings.cloudflare_api_token.strip() if settings.allow_env_provider_fallback else "")
        )
        account_id = (
            (credentials.account_id or "").strip()
            if credentials is not None
            else (settings.cloudflare_account_id.strip() if settings.allow_env_provider_fallback else "")
        )
        if not account_id or not api_token:
            raise ValueError("Cloudflare account ID or API token is not configured.")

        url = (
            f"https://api.cloudflare.com/client/v4/accounts/"
            f"{account_id}/ai/run/{model}"
        )
        headers = {
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        }
        effective_max_tokens = min(max_tokens, 2048)
        payload: dict = {
            "messages": messages or [{"role": "user", "content": prompt}],
            "max_tokens": effective_max_tokens,
        }

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()

        try:
            resp = requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=settings.cloudflare_timeout,
            )
        except requests.Timeout as exc:
            raise requests.Timeout(
                f"Cloudflare GLM request timed out after {settings.cloudflare_timeout}s"
            ) from exc

        response_received_at = time.perf_counter()

        if resp.status_code != 200:
            err_msg = resp.text[:300]
            try:
                err_json = resp.json()
                if err_json.get("errors"):
                    err_msg = str(err_json["errors"][0])
            except Exception:
                pass
            raise requests.HTTPError(
                f"Cloudflare API error ({resp.status_code}): {err_msg}",
                response=resp,
            )

        data = resp.json()
        if not data.get("success"):
            errors = data.get("errors", [])
            raise RuntimeError(f"Cloudflare API returned success=false: {errors}")

        result_data = data.get("result", {})
        output = result_data.get("response", "") or ""
        if not output:
            # Some Cloudflare models use OpenAI-compatible choices format
            choices = result_data.get("choices", [])
            if choices:
                msg = choices[0].get("message", {})
                output = msg.get("content") or msg.get("reasoning") or msg.get("reasoning_content") or ""
        if not output:
            # Some Cloudflare models use generated_text
            output = result_data.get("generated_text", "") or ""

        usage = result_data.get("usage", {}) or {}
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)

        return {
            "output": output,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "provider_latency_ms": int((response_received_at - start_time) * 1000),
            "_response_received_at": response_received_at,
        }


provider_service = ProviderService()