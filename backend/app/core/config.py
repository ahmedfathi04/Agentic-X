"""Application and DuckDB database configuration for X-AgenticDB."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR: Path = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_prefix="AGENTIC_X_",
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="X-AgenticDB API", description="FastAPI application name.")
    environment: Literal["development", "test", "production"] = Field(
        default="development",
        description="Runtime environment identifier.",
    )
    duckdb_path: str = Field(
        default="data/agentic_x.duckdb",
        description="Local DuckDB file path (relative to backend root) or ':memory:'.",
    )
    duckdb_read_only: bool = Field(
        default=False,
        description="Open DuckDB in read-only mode when True.",
    )

    @model_validator(mode="after")
    def validate_database_settings(self) -> "Settings":
        """Validate DuckDB path and read-only mode settings."""
        if not self.duckdb_path or not self.duckdb_path.strip():
            raise ValueError("duckdb_path must not be empty.")
        if self.is_in_memory and self.duckdb_read_only:
            raise ValueError("In-memory DuckDB databases cannot be opened in read-only mode.")
        return self

    @property
    def is_in_memory(self) -> bool:
        """Return True if configured to use an in-memory DuckDB database."""
        return self.duckdb_path.strip().lower() == ":memory:"

    @property
    def resolved_duckdb_path(self) -> str:
        """Return ':memory:' or a resolved local file path for DuckDB."""
        if self.is_in_memory:
            return ":memory:"
        candidate = Path(self.duckdb_path.strip())
        if not candidate.is_absolute():
            candidate = BACKEND_DIR / candidate
        return str(candidate.resolve())


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
