from collections.abc import Callable
import logging
import time

import requests
from openai import APIError, OpenAI

from app.core.config import settings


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
    ) -> tuple[bool, str]:
        try:
            normalized_provider = self.normalize_provider(provider)
        except ValueError as exc:
            return False, str(exc)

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
    def describe_error(error: Exception) -> str:
        if isinstance(error, (requests.RequestException, APIError)):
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
            message = "Anthropic API rate limit exceeded. Please retry later."
        elif "overloaded" in msg_lower:
            message = "Anthropic Claude API is temporarily overloaded. Please retry later."
        elif "invalid api key" in msg_lower and "groq" in msg_lower:
            message = "Groq API key is invalid or unauthorized."
        elif "invalid api key" in msg_lower and "openai" in msg_lower:
            message = "OpenAI API key is invalid or unauthorized."

        for secret in (
            settings.gemini_api_key,
            settings.anthropic_api_key,
            settings.cloudflare_api_token,
            settings.ollama_api_key,
            settings.groq_api_key,
            settings.openai_api_key,
        ):
            if secret:
                message = message.replace(secret, "[REDACTED]")
        return message[:500]

    def generate(
        self,
        provider: str,
        model: str,
        prompt: str,
        temperature: float = 0.0,
        max_tokens: int = 256,
        on_request_start: Callable[[], None] | None = None,
    ) -> dict:

        normalized_provider = self.normalize_provider(provider)

        if normalized_provider == "ollama":
            result = self._generate_ollama(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
            )

        elif normalized_provider == "gemini":
            result = self._generate_gemini(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
            )

        elif normalized_provider == "claude":
            result = self._generate_claude(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
            )

        elif normalized_provider == "cloudflare":
            result = self._generate_cloudflare(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
            )

        elif normalized_provider == "groq":
            result = self._generate_groq(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
            )

        elif normalized_provider == "openai":
            result = self._generate_openai(
                model=model,
                prompt=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                on_request_start=on_request_start,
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
    ) -> dict:
        """Generate a response using Ollama Cloud API (OpenAI-compatible /v1).

        Base URL defaults to https://ollama.com.
        Endpoint: https://ollama.com/v1/chat/completions
        Authentication: Bearer {settings.ollama_api_key}
        """
        if not settings.ollama_api_key.strip():
            raise ValueError("Ollama API key is not configured.")

        # Ensure base URL points to /v1
        base_url = settings.ollama_base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"

        client = OpenAI(
            api_key=settings.ollama_api_key,
            base_url=base_url,
            timeout=settings.ollama_timeout,
            max_retries=0,
        )

        messages = [{"role": "user", "content": prompt}]

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()

        response = client.chat.completions.create(
            model=model,
            messages=messages,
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
    ) -> dict:
        """Generate a response using the Groq Cloud API (OpenAI-compatible).

        Groq serves as the Tier 1 secondary fallback.
        Base URL: https://api.groq.com/openai/v1
        Authentication: Bearer {settings.groq_api_key}
        """
        if not settings.groq_api_key.strip():
            raise ValueError("Groq API key is not configured.")

        client = OpenAI(
            api_key=settings.groq_api_key,
            base_url="https://api.groq.com/openai/v1",
            timeout=settings.groq_timeout,
            max_retries=0,
        )

        messages = [{"role": "user", "content": prompt}]

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()

        response = client.chat.completions.create(
            model=model,
            messages=messages,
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
    ) -> dict:
        """Generate a response using the official OpenAI API.

        OpenAI serves as the Tier 2 secondary fallback.
        Authentication: Bearer {settings.openai_api_key}
        """
        if not settings.openai_api_key.strip():
            raise ValueError("OpenAI API key is not configured.")

        client = OpenAI(
            api_key=settings.openai_api_key,
            timeout=settings.openai_timeout,
            max_retries=0,
        )

        messages = [{"role": "user", "content": prompt}]

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()

        response = client.chat.completions.create(
            model=model,
            messages=messages,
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
    ) -> dict:

        client = OpenAI(
            api_key=settings.gemini_api_key,
            base_url=(
                "https://generativelanguage.googleapis.com/"
                "v1beta/openai/"
            ),
            timeout=12.0,
            max_retries=0,
        )

        messages = [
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
                    messages=messages,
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
    ) -> dict:
        if not settings.anthropic_api_key.strip():
            raise ValueError("Anthropic API key is not configured.")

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
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        if on_request_start is not None:
            on_request_start()

        start_time = time.perf_counter()
        last_error = None

        for candidate_model in candidates:
            payload = {
                "model": candidate_model,
                "messages": [{"role": "user", "content": prompt}],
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
        if not settings.cloudflare_account_id.strip() or not settings.cloudflare_api_token.strip():
            raise ValueError("Cloudflare account ID or API token is not configured.")

        url = (
            f"https://api.cloudflare.com/client/v4/accounts/"
            f"{settings.cloudflare_account_id}/ai/run/{model}"
        )
        headers = {
            "Authorization": f"Bearer {settings.cloudflare_api_token}",
            "Content-Type": "application/json",
        }
        effective_max_tokens = min(max_tokens, 2048)
        payload: dict = {
            "messages": [{"role": "user", "content": prompt}],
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