"""Point d'entrée de l'application : API, WebSocket et écrans (TV, téléphone)."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import jdr.rules.d100
import jdr.rules.dnd5e  # noqa: F401  (enregistre le système 5e)
from jdr import __version__, db
from jdr.config import Settings, get_settings
from jdr.core.game import GameService
from jdr.core.store import EventStore, InMemoryEventStore, PostgresEventStore
from jdr.gm.orchestrator import GameMaster, GmConfig
from jdr.gm.tactics import ClaudeTactician, llm_monster_ai
from jdr.gm.usage import CostMeter
from jdr.i18n import t
from jdr.rules.dnd5e.combat.ai import monster_turn
from jdr.rules.dnd5e.combat.engine import MonsterTurn
from jdr.server.api import router
from jdr.server.desk import GmDesk
from jdr.server.hub import Hub
from jdr.tts import Narrator

STATIC = Path(__file__).parent / "static"


class Health(BaseModel):
    status: str
    version: str
    database: bool
    message: str


def show_logs() -> None:
    """Uvicorn ne règle que ses propres logs : sans ceci, ceux du jeu (coût du MJ) sont muets."""
    logger = logging.getLogger("jdr")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)


def build_gm(settings: Settings) -> tuple[GameMaster | None, MonsterTurn]:
    """Le MJ IA et l'IA des monstres, selon la configuration.

    Les identifiants Anthropic sont lus par le SDK : `ant auth login` ou
    `ANTHROPIC_API_KEY`. Sans eux, le MJ annonce qu'il est indisponible.
    """
    if settings.gm == "off":
        return None, monster_turn
    import anthropic

    config = GmConfig(model=settings.gm_model, effort=settings.gm_effort)
    meter = CostMeter()
    ai: MonsterTurn = monster_turn
    if settings.gm_tactics:
        tactician = ClaudeTactician(
            anthropic.Anthropic().beta.messages.create,
            model=settings.gm_tactics_model,
            effort=settings.gm_tactics_effort,
            meter=meter,
        )
        ai = llm_monster_ai(tactician)
    return GameMaster(anthropic.AsyncAnthropic().beta.messages.create, config, ai, meter), ai


def create_app(
    settings: Settings | None = None,
    store: EventStore | None = None,
    gm: GameMaster | None = None,
    narrator: Narrator | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    monster_ai: MonsterTurn = monster_turn
    if gm is None:
        gm, monster_ai = build_gm(settings)
    else:
        monster_ai = gm.monster_ai or monster_turn
    if store is None:
        if settings.store == "memory":
            store = InMemoryEventStore()
        else:
            store = PostgresEventStore(settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        show_logs()
        if isinstance(store, PostgresEventStore):
            store.migrate()
        yield

    app = FastAPI(title="JDR", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.service = GameService(store)
    app.state.hub = Hub()
    app.state.monster_ai = monster_ai
    app.state.desk = GmDesk(gm, app.state.hub, app.state.service)
    app.state.narrator = narrator or Narrator(Path(settings.voice_model))

    @app.get("/health")
    def health(settings: Annotated[Settings, Depends(get_settings)]) -> Health:
        database_ok = db.ping(settings.database_url)
        return Health(
            status="ok" if database_ok else "degraded",
            version=__version__,
            database=database_ok,
            message=t("health.ok" if database_ok else "health.db_down", settings.default_locale),
        )

    app.include_router(router)

    if (STATIC / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            """Les écrans sont une application Svelte : toute autre URL sert index.html."""
            return FileResponse(STATIC / "index.html")

    return app


app = create_app()
