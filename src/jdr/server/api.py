"""API HTTP et WebSocket du salon."""

import io
from typing import Annotated, Any

import segno
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError, field_validator

from jdr.core.appearance import Appearance
from jdr.core.events import AppearanceSet, Event, IdentitySet
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.identity import Gender, clean_name
from jdr.core.state import GameState
from jdr.ext import check as check_extensions
from jdr.ext import for_system
from jdr.gm.events import PlayerSpoke, SceneStarted
from jdr.gm.scenes import DEFAULT_ADVENTURE, adventures
from jdr.gm.story import build_story
from jdr.rules import trade
from jdr.rules.creation import MAX_PARTY, HeroDraft
from jdr.rules.system import MonsterTurn, rule_systems, rules_for
from jdr.server.desk import GmDesk
from jdr.server.hub import Client, Hub, journal
from jdr.server.saves import SaveView, list_saves
from jdr.server.tokens import device_token, new_room_code, read_token
from jdr.tts import MAX_TEXT, Narrator

router = APIRouter()
MAX_SPEECH = 500


def get_service(request: Request) -> GameService:
    service: GameService = request.app.state.service
    return service


Service = Annotated[GameService, Depends(get_service)]


class NewGame(BaseModel):
    name: str = Field(default="Nouvelle partie", max_length=80)
    rules_system: str = "dnd5e"
    extensions: list[str] = Field(default_factory=list, max_length=8)


class Join(BaseModel):
    name: str = Field(min_length=1, max_length=40)


def _existing(service: GameService, code: str) -> None:
    if not service.load(code).created:
        raise HTTPException(404, "Salon introuvable.")


@router.post("/api/games")
def create_game(body: NewGame, service: Service) -> dict[str, str]:
    if body.rules_system not in rule_systems():
        raise HTTPException(400, "Système de règles inconnu.")
    try:
        chosen = check_extensions(body.rules_system, body.extensions)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    for _ in range(10):
        code = new_room_code()
        if not service.load(code).created:
            service.create_game(
                body.name, game_id=code, rules_system=body.rules_system, extensions=chosen
            )
            # Prêts dès le salon : chacun choisit et personnalise le sien avant l'aventure.
            rule_systems()[body.rules_system].create_pregens(service, code)
            return {"code": code}
    raise HTTPException(503, "Impossible de créer un salon.")


@router.get("/api/games")
def saved_games(service: Service) -> list[SaveView]:
    """Les parties enregistrées sur ce serveur, la dernière jouée d'abord."""
    return list_saves(service)


@router.delete("/api/games/{code}", status_code=204)
async def delete_game(code: str, request: Request, service: Service) -> None:
    """Efface une partie pour de bon ; ses écrans encore ouverts sont prévenus."""
    hub: Hub = request.app.state.hub
    desk: GmDesk = request.app.state.desk
    async with hub.lock:
        try:
            await run_in_threadpool(service.delete, code)
        except CommandError as exc:
            raise HTTPException(404, str(exc)) from exc
    await desk.stop(code)
    await hub.close(code)


@router.get("/api/games/{code}")
def get_game(code: str, service: Service) -> dict[str, Any]:
    _existing(service, code)
    state = service.load(code)
    system = rules_for(state)
    return {
        **system.tv_view(state, journal(service, state)),
        "system": system.system_id,
        "extensions": list(state.extensions),
    }


@router.get("/api/systems/{system_id}/creation")
def creation(system_id: str) -> dict[str, Any]:
    """Les choix offerts à qui crée son personnage avec ces règles."""
    system = rule_systems().get(system_id)
    if system is None:
        raise HTTPException(404, "Système de règles inconnu.")
    try:
        return system.creation_form().model_dump(mode="json")
    except CommandError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/api/systems")
def list_systems() -> list[dict[str, Any]]:
    return [
        {
            "id": s.system_id,
            "title": s.title,
            "pitch": s.pitch,
            "extensions": [
                {"id": e.extension_id, "title": e.title, "pitch": e.pitch}
                for e in for_system(s.system_id)
            ],
        }
        for s in rule_systems().values()
    ]


@router.get("/api/server")
def server_info(request: Request) -> dict[str, int | bool | None]:
    """Ce que les écrans doivent savoir du serveur : port https, voix du MJ."""
    return {
        "https_port": request.app.state.settings.https_port,
        "voice": request.app.state.narrator.available,
    }


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)


@router.post("/api/tts")
def tts(body: Speech, request: Request) -> Response:
    """Lit un texte avec la voix du MJ (WAV), pour les TV qui ne savent pas parler."""
    narrator: Narrator = request.app.state.narrator
    if not narrator.available:
        raise HTTPException(503, "Aucune voix installée sur le serveur.")
    return Response(narrator.speak(body.text), media_type="audio/wav")


@router.get("/api/games/{code}/qr.svg")
def qr_code(code: str, url: str) -> Response:
    if not url.startswith(("http://", "https://")) or len(url) > 300:
        raise HTTPException(400, "URL invalide.")
    buffer = io.BytesIO()
    segno.make(url, error="m").save(
        buffer, kind="svg", scale=8, border=2, dark="#111", light="#fff"
    )
    return Response(buffer.getvalue(), media_type="image/svg+xml")


@router.post("/api/games/{code}/join")
async def join(code: str, body: Join, request: Request, service: Service) -> dict[str, str]:
    _existing(service, code)
    state = service.load(code)
    player_id = f"p{len(state.players) + 1}"
    while player_id in state.players:
        player_id += "x"
    try:
        service.join(code, player_id, body.name)
    except CommandError as exc:
        raise HTTPException(409, str(exc)) from exc
    await request.app.state.hub.broadcast(service, code)
    secret = request.app.state.settings.secret_key
    return {"player_id": player_id, "token": device_token(secret, code, player_id)}


class StartAdventure(BaseModel):
    adventure_id: str = DEFAULT_ADVENTURE


@router.get("/api/adventures")
def list_adventures(system: str | None = None, ext: str = "") -> list[dict[str, Any]]:
    """Aventures jouables avec ces règles et ces extensions (`ext` : séparées par des virgules).

    Celles d'une extension cochée passent en premier.
    """
    chosen = tuple(e for e in ext.split(",") if e)
    found = [a for a in adventures().values() if system is None or a.playable(system, chosen)]
    found.sort(key=lambda a: not a.extensions)
    return [
        {
            "id": a.adventure_id,
            "title": a.title,
            "pitch": a.pitch,
            "players": a.players,
            "system": a.rules_system,
            "extensions": a.extensions,
        }
        for a in found
    ]


@router.post("/api/games/{code}/adventure")
async def adventure(
    code: str, request: Request, service: Service, body: StartAdventure | None = None
) -> dict[str, str]:
    """Prépare les prétirés et confie l'aventure choisie au MJ IA."""
    _existing(service, code)
    chosen = adventures().get((body or StartAdventure()).adventure_id)
    if chosen is None:
        raise HTTPException(404, "Aventure inconnue.")
    desk: GmDesk = request.app.state.desk
    if not desk.enabled:
        raise HTTPException(409, "Le MJ IA est désactivé sur ce serveur (JDR_GM=off).")
    state = service.load(code)
    if not chosen.playable(state.rules_system, state.extensions):
        raise HTTPException(409, "Cette aventure n'est pas faite pour les règles de ce salon.")
    events = [s.event for s in service.store.load(code)]
    if build_story(state, events).scene_id is None:
        rules_for(state).create_pregens(service, code)
        start = SceneStarted(scene_id=chosen.first_scene, adventure_id=chosen.adventure_id)
        service.execute(code, lambda _s, _r: [start])
        desk.request(code, "start")
    await request.app.state.hub.broadcast(service, code)
    return {"status": "ok"}


@router.post("/api/games/{code}/demo")
async def demo_setup(code: str, request: Request, service: Service) -> dict[str, str]:
    """Le MJ humain prépare les prétirés et lance l'embuscade de gobelins."""
    _existing(service, code)
    try:
        state = service.load(code)
        rules_for(state).start_demo(service, code, request.app.state.monster_ai)
    except CommandError as exc:
        raise HTTPException(409, str(exc)) from exc
    await request.app.state.hub.broadcast(service, code)
    return {"status": "ok"}


def _fighting(service: GameService, code: str) -> bool:
    state = service.load(code)
    return rules_for(state).in_combat(state)


def _owns(service: GameService, code: str, player_id: str, character_id: str) -> None:
    state = service.load(code)
    mine = any(
        c.character_id == character_id and c.player_id == player_id
        for c in rules_for(state).characters(state)
    )
    if not mine:
        raise CommandError("Ce personnage n'est pas le tien.")


def say(service: GameService, code: str, player_id: str, cid: str, text: str) -> None:
    """Un joueur écrit au MJ ce que fait ou dit son personnage (hors combat)."""
    text = text.strip()
    if not text or len(text) > MAX_SPEECH:
        raise CommandError(f"Message vide ou trop long ({MAX_SPEECH} caractères au plus).")
    if _fighting(service, code):
        raise CommandError("Pendant le combat, joue ton tour avec les boutons.")
    event = PlayerSpoke(player_id=player_id, character_id=cid, text=text)
    service.execute(code, lambda _s, _r: [event])


class Identity(BaseModel):
    name: str
    gender: Gender

    @field_validator("name")
    @classmethod
    def _clean(cls, name: str) -> str:
        return clean_name(name)


def _name_is_free(state: GameState, name: str, but: str | None = None) -> None:
    for other in rules_for(state).characters(state):
        if other.character_id != but and other.name.casefold() == name.casefold():
            raise CommandError(f"Un autre personnage s'appelle déjà {other.name}.")


def _first_problem(exc: ValidationError) -> str:
    return str(exc.errors()[0]["msg"]).removeprefix("Value error, ")


def create_hero(service: GameService, code: str, player_id: str, raw: Any) -> None:
    """Un joueur crée son propre personnage."""
    try:
        draft = HeroDraft.model_validate(raw)
    except ValidationError as exc:
        raise CommandError(_first_problem(exc)) from exc
    state = service.load(code)
    system = rules_for(state)
    if system.in_combat(state):
        raise CommandError("Attends la fin du combat pour créer un personnage.")
    if sum(c.player_id is not None for c in system.characters(state)) >= MAX_PARTY:
        raise CommandError(f"Le groupe est complet ({MAX_PARTY} personnages).")
    _name_is_free(state, draft.name)
    system.create_hero(service, code, player_id, draft)


def started(service: GameService, code: str) -> bool:
    """L'aventure (ou un combat) a-t-elle commencé ?"""
    state = service.load(code)
    events = [s.event for s in service.store.load(code)]
    return rules_for(state).in_combat(state) or build_story(state, events).scene_id is not None


def release(service: GameService, code: str, cid: str) -> None:
    """Au salon, un joueur rend son personnage pour en prendre ou en créer un autre."""
    if started(service, code):
        raise CommandError("L'aventure a commencé : on ne change plus de personnage.")
    service.execute(code, lambda state, _: rules_for(state).release_events(cid))


def set_identity(service: GameService, code: str, cid: str, name: str, gender: str) -> None:
    """Un joueur choisit le nom et le genre de son personnage."""
    try:
        chosen = Identity.model_validate({"name": name, "gender": gender})
    except ValidationError as exc:
        raise CommandError(_first_problem(exc)) from exc

    def decide(state: GameState, _: Roller) -> list[Event]:
        system = rules_for(state)
        _name_is_free(state, chosen.name, cid)
        previous = system.character(state, cid).name
        return [
            IdentitySet(
                character_id=cid,
                name=chosen.name,
                gender=chosen.gender,
                previous_name=previous,
            )
        ]

    service.execute(code, decide)


def run_player_command(
    service: GameService,
    code: str,
    player_id: str,
    msg: dict[str, Any],
    monster_ai: MonsterTurn | None = None,
) -> None:
    """Exécute une commande envoyée par un téléphone."""
    action = msg.get("action")
    cid = str(msg.get("character_id", ""))
    system = rules_for(service.load(code))
    if action == "claim":
        system.claim(service, code, cid, player_id)
        return
    if action == "create":
        create_hero(service, code, player_id, msg.get("hero"))
        return
    _owns(service, code, player_id, cid)
    if action == "release":
        release(service, code, cid)
        return
    if action == "say":
        say(service, code, player_id, cid, str(msg.get("text", "")))
        return
    if action == "identity":
        set_identity(service, code, cid, str(msg.get("name", "")), str(msg.get("gender", "")))
        return
    if action == "appearance":
        try:
            look = Appearance.model_validate(msg.get("appearance"))
        except ValidationError as exc:
            raise CommandError("Apparence invalide.") from exc
        event = AppearanceSet(character_id=cid, appearance=look)
        service.execute(code, lambda _s, _r: [event])
        return
    if action in ("buy", "sell"):
        deal = trade.buy if action == "buy" else trade.sell
        deal(service, code, cid, str(msg.get("item", "")))
        return
    system.player_action(service, code, cid, msg, monster_ai)


async def unblock(app: Any, code: str) -> None:
    """À l'ouverture d'un écran, relance un combat resté sur le tour d'un personnage à terre."""
    service: GameService = app.state.service
    hub: Hub = app.state.hub
    desk: GmDesk = app.state.desk
    state = service.load(code)
    system = rules_for(state)
    # Vérifié d'abord sans le verrou : les monstres peuvent le garder plusieurs secondes.
    if not system.blocked(state):
        return
    async with hub.lock:
        fighting = _fighting(service, code)
        await run_in_threadpool(system.unblock, service, code, app.state.monster_ai)
        over = fighting and not _fighting(service, code)
    if over:
        desk.request(code, "encounter_over")


@router.websocket("/ws/{code}")
async def websocket(ws: WebSocket, code: str, token: str | None = None) -> None:
    app = ws.app
    service: GameService = app.state.service
    hub: Hub = app.state.hub
    desk: GmDesk = app.state.desk
    monster_ai: MonsterTurn = app.state.monster_ai
    if not service.load(code).created:
        # Accepter d'abord : sinon le navigateur ne voit pas le code et réessaie sans fin.
        await ws.accept()
        await ws.close(code=4404)
        return
    client = Client(ws=ws, role="tv")
    if token is not None:
        identity = read_token(app.state.settings.secret_key, token)
        if identity is None or identity[0] != code or identity[1] not in service.load(code).players:
            await ws.close(code=4401)
            return
        client = Client(ws=ws, role="player", player_id=identity[1])
    await ws.accept()
    hub.add(code, client)
    try:
        await unblock(app, code)
        await hub.broadcast(service, code)
        while True:
            msg = await ws.receive_json()
            if client.role != "player" or not isinstance(msg, dict):
                continue
            assert client.player_id is not None
            try:
                async with hub.lock:
                    fighting = _fighting(service, code)
                    await run_in_threadpool(
                        run_player_command, service, code, client.player_id, msg, monster_ai
                    )
                    over = fighting and not _fighting(service, code)
            except (CommandError, KeyError, ValueError) as exc:
                await ws.send_json({"type": "error", "message": str(exc)})
                continue
            await hub.broadcast(service, code)
            if msg.get("action") == "say":
                desk.request(code, "players")
            elif over:
                desk.request(code, "encounter_over")
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(code, client)
