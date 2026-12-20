"""Configuration lue dans l'environnement (préfixe JDR_)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JDR_", env_file=".env", extra="ignore")

    database_url: str = "postgresql://jdr:jdr@localhost:5432/jdr"
    default_locale: str = "fr"
    store: Literal["postgres", "memory"] = "postgres"
    secret_key: str = Field(
        default="dev-change-me", description="Signe les jetons d'appareil (à changer en prod)"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
