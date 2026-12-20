"""Point d'entrée de l'API."""

from typing import Annotated

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from jdr import __version__, db
from jdr.config import Settings, get_settings
from jdr.i18n import t

app = FastAPI(title="JDR", version=__version__)


class Health(BaseModel):
    status: str
    version: str
    database: bool
    message: str


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> Health:
    database_ok = db.ping(settings.database_url)
    return Health(
        status="ok" if database_ok else "degraded",
        version=__version__,
        database=database_ok,
        message=t("health.ok" if database_ok else "health.db_down", settings.default_locale),
    )
