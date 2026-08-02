from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_ROOT.parent / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: str = "development"
    app_timezone: str = "Asia/Shanghai"
    database_url: str = "sqlite:///./lis_frontier.db"
    log_level: str = "INFO"
    public_site_url: str = "http://localhost:3000"

    crossref_mailto: str = ""
    openalex_api_key: str = ""
    semantic_scholar_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = ""

    initial_backfill_days: int = Field(default=730, ge=1, le=3650)
    ingestion_overlap_days: int = Field(default=14, ge=1, le=90)
    max_results_per_journal: int = Field(default=1000, ge=1, le=10000)
    crossref_page_size: int = Field(default=100, ge=20, le=1000)
    request_timeout_seconds: float = Field(default=30.0, ge=3, le=120)
    request_max_attempts: int = Field(default=4, ge=1, le=8)
    method_tag_min_confidence: float = Field(default=0.85, ge=0.5, le=1.0)
    method_tag_batch_size: int = Field(default=10, ge=1, le=25)
    enrichment_batch_size: int = Field(default=100, ge=10, le=500)
    enrichment_idle_seconds: int = Field(default=300, ge=10, le=3600)
    enrichment_requeue_days: int = Field(default=180, ge=1, le=730)
    auto_backfill_on_empty: bool = True
    run_scheduled_ingestion: bool = True

    journals_path: Path = BACKEND_ROOT / "app" / "config" / "journals.json"
    profile_path: Path = BACKEND_ROOT / "app" / "config" / "profile.json"
    glossary_path: Path = BACKEND_ROOT / "app" / "config" / "glossary.json"
    network_methods_path: Path = BACKEND_ROOT / "app" / "config" / "network_methods.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
