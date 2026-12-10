"""Application settings, loaded from environment variables or a .env file."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: Literal["claude", "gemini", "fake"] = "claude"
    # Read from .env too. Empty means the SDK falls back to `ant auth login` credentials.
    anthropic_api_key: str = ""
    claude_model: str = "claude-opus-5-5"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    # Tried in order when the main model is overloaded or out of free quota.
    gemini_fallback_models: str = "gemini-3.6-flash,gemini-3.5-flash-lite"

    linkedin_client_id: str = ""
    linkedin_client_secret: str = ""
    linkedin_redirect_uri: str = "http://localhost:8000/linkedin/callback"
    linkedin_api_version: str = "202611"

    database_url: str = "sqlite:///./hub.db"
    content_language: Literal["pt-BR", "en"] = "pt-BR"

    @property
    def linkedin_configured(self) -> bool:
        return bool(self.linkedin_client_id and self.linkedin_client_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
