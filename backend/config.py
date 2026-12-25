from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
APP_VERSION = "1.0.0"
PLACEHOLDER_KEY = "your_existing_omniroute_api_key"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8-sig", extra="ignore")

    omniroute_base_url: str = "http://localhost:20128/v1"
    omniroute_api_key: str = ""
    omniroute_model: str = ""
    ai_timeout_seconds: float = 120
    api_timeout_seconds: float = 15
    cache_seconds: float = 300

    store_path: Path = ROOT / "data" / "store"
    catalogue_path: Path = ROOT / "data" / "catalogue.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
