"""Application configuration and environment management."""
from __future__ import annotations
import os
from pathlib import Path
from pydantic import BaseModel, Field
from dotenv import load_dotenv

# Resolve project root: .../backend
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env")


def _parse_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "*").strip()
    if not raw:
        return ["*"]
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or ["*"]


class Settings(BaseModel):
    title: str = "FloodLab · WebGIS 3D"
    version: str = "0.1.0"
    description: str = "FastAPI backend: Layer 2 REST API + 3D Tiles server"
    api_v1_prefix: str = "/api/v1"

    # Path settings
    root_dir: Path = ROOT_DIR
    web_dir: Path = ROOT_DIR / "web"
    tiles_dir: Path = ROOT_DIR / "tiles"
    buildings_tiles_dir: Path = ROOT_DIR / "tiles" / "buildings"

    # Database settings
    database_url: str = Field(default_factory=lambda: os.getenv("DATABASE_URL", "").strip())
    db_connect_timeout: int = Field(
        default_factory=lambda: int(os.getenv("DB_CONNECT_TIMEOUT", "4") or "4")
    )
    db_statement_timeout_ms: int = Field(
        default_factory=lambda: int(os.getenv("DB_STATEMENT_TIMEOUT_MS", "5000") or "5000")
    )
    db_pool_min_size: int = 1
    db_pool_max_size: int = 10

    # CORS settings
    cors_origins: list[str] = Field(default_factory=_parse_cors_origins)

    @property
    def cors_allow_credentials(self) -> bool:
        """Follows CORS spec: credentials cannot be combined with wildcard '*' origin."""
        return "*" not in self.cors_origins

    @property
    def has_database(self) -> bool:
        return bool(self.database_url)


settings = Settings()
