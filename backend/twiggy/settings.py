"""Settings come from environment variables or the .env file, never from code."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TWIGGY_", env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Vercel says by itself where the code runs. Everywhere else it is our own setting.
    environment: Literal["development", "test", "preview", "production"] = Field(
        default="development",
        validation_alias=AliasChoices("VERCEL_ENV", "TWIGGY_ENVIRONMENT"),
    )
    data_dir: Path = REPO_ROOT / "data"
    # Where people open the website. Assistants are sent there, for example to finish a profile.
    web_url: str = Field(
        default="http://localhost:3000",
        validation_alias=AliasChoices("TWIGGY_WEB_URL", "VERCEL_PROJECT_PRODUCTION_URL"),
    )

    # SecretStr keeps these out of logs and error messages.
    database_url: SecretStr | None = None
    # Tests work in their own temporary schema, so they never touch real data.
    database_schema: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*$")
    # Without a key Genie still searches and orders, but answers with fixed sentences.
    gemini_api_key: SecretStr | None = None
    # Tried in this order. Each has its own free limit, so the next one helps when one is used up.
    genie_models: str = "gemini-3.5-flash-lite, gemini-3.1-flash-lite"
    # For someone who is upset, corrects Genie or asks for many things at once.
    genie_careful_models: str = "gemini-3.8-flash, gemini-3.7-flash, gemini-3.6-flash"
    # More messages in 24 hours are answered without a model, so one person cannot use up the limit.
    genie_messages_per_day: int = 150
    # Only the middle of each city is sent there, never where a person lives. Empty: no weather.
    weather_url: str = "https://api.open-meteo.com/v1/forecast"

    @field_validator("database_url", "gemini_api_key", mode="before")
    @classmethod
    def blank_means_missing(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("web_url")
    @classmethod
    def with_https(cls, value: str) -> str:
        """Vercel gives only the name, such as "twiggy-genie.vercel.app"."""
        return value.rstrip("/") if "://" in value else f"https://{value}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
