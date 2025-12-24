from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Google
    GCP_PROJECT_ID: str = ""
    GCP_REGION: str = "us-central1"
    VERTEX_MODEL: str = "gemini-1.5-flash"

    # Datadog
    DD_API_KEY: str = ""
    DD_APP_KEY: str = ""
    DD_SITE: str = "datadoghq.com"
    DD_SERVICE: str = "llm-sentinel"
    DD_ENV: str = "dev"
    DD_VERSION: str = "0.1.0"
    DD_LLMOBS_ENABLED: int = 1
    DD_LLMOBS_AGENTLESS_ENABLED: int = 1
    DD_LLMOBS_ML_APP: str = "llm-sentinel"

    # Webhook + app URL
    APP_PUBLIC_URL: str = ""
    DD_WEBHOOK_TOKEN: str = "change-me"

    # Optional runtime tuning
    REQUEST_TIMEOUT_S: int = Field(default=30, ge=1, le=300)
    MAX_OUTPUT_TOKENS: int = Field(default=512, ge=1, le=8192)

    @property
    def dd_api_base(self) -> str:
        return f"https://api.{self.DD_SITE}"

    @property
    def dd_logs_intake(self) -> str:
        return f"https://http-intake.logs.{self.DD_SITE}/api/v2/logs"

