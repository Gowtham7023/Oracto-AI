from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    app_name: str = "Oracto API"
    app_version: str = "1.0.0"
    debug: bool = True

    # BYOK Encryption & Credential Policy
    oracto_encryption_key: str = ""
    allow_env_provider_fallback: bool = True

    # Gemini
    gemini_api_key: str = ""

    # Anthropic Claude
    anthropic_api_key: str = ""

    # Cloudflare Workers AI (GLM-4.7-Flash – Tier 3 fallback)
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_glm_model: str = "@cf/zai-org/glm-4.7-flash"
    cloudflare_timeout: float = 60.0

    # Ollama Cloud API (Tier 1 primary)
    ollama_api_key: str = ""
    ollama_base_url: str = "https://ollama.com"
    ollama_model: str = "llama3.2:3b"
    ollama_timeout: float = 30.0

    # Groq API (Tier 1 secondary fallback)
    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    groq_timeout: float = 30.0

    # OpenAI API (Tier 2 secondary fallback)
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_timeout: float = 30.0

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_ENV_FILE), str(BACKEND_ENV_FILE)),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()