"""Configuration lue dans l'environnement (préfixe JDR_)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JDR_", env_file=".env", extra="ignore")

    database_url: str = "postgresql://jdr:jdr@localhost:5432/jdr"
    default_locale: str = "fr"


@lru_cache
def get_settings() -> Settings:
    return Settings()
