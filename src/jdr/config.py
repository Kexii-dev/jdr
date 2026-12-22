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
    gm_tactics_model: str = Field(
        default="claude-haiku-5-5", description="Modèle des monstres : le moteur valide ses choix"
    )
    gm_tactics_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    port: int = Field(default=8000, description="Port http du salon")
    https_port: int | None = Field(
        default=None,
        description="Port https (certificat local auto-signé) ; nécessaire à la dictée",
    )
    https_hosts: list[str] = Field(
        default_factory=list,
        description="Noms ou adresses IP en plus dans le certificat (ex. l'IP du PC sur le Wi-Fi)",
    )
    cert_dir: str = Field(default="certs", description="Dossier du certificat local")
    voice_model: str = Field(
        default="voices/fr_FR-tom-medium.onnx",
        description="Voix Piper du MJ sur la TV (absente : la TV essaie sa propre voix)",
    )
    secret_key: str = Field(
        default="dev-change-me", description="Signe les jetons d'appareil (à changer en prod)"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
