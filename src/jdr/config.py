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
    gm: Literal["claude", "off"] = Field(
        default="claude", description="MJ IA : Claude via l'API Anthropic, ou désactivé"
    )
    gm_model: str = "claude-opus-5-5"
    gm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    gm_tactics: bool = Field(default=True, description="Les monstres jouent avec Claude")
    gm_tactics_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    secret_key: str = Field(
        default="dev-change-me", description="Signe les jetons d'appareil (à changer en prod)"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
