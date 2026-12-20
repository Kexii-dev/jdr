"""API HTTP et WebSocket du salon."""

import io
from typing import Annotated, Any

import segno
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from jdr.core.game import CommandError, GameService
from jdr.rules.dnd5e import Dnd5e
from jdr.rules.dnd5e.combat import Combat
from jdr.rules.dnd5e.pregens import create_pregens, start_ambush
from jdr.rules.dnd5e.state import system_state
from jdr.rules.dnd5e.views import tv_view
from jdr.server.hub import Client, Hub, journal
from jdr.server.tokens import device_token, new_room_code, read_token

router = APIRouter()


def get_service(request: Request) -> GameService:
    service: GameService = request.app.state.service
    return service


Service = Annotated[GameService, Depends(get_service)]


class NewGame(BaseModel):
    name: str = Field(default="Nouvelle partie", max_length=80)


class Join(BaseModel):
    name: str = Field(min_length=1, max_length=40)


def _existing(service: GameService, code: str) -> None:
    if not service.load(code).created:
        raise HTTPException(404, "Salon introuvable.")


@router.post("/api/games")
def create_game(body: NewGame, service: Service) -> dict[str, str]:
    for _ in range(10):
        code = new_room_code()
        if not service.load(code).created:
            service.create_game(body.name, game_id=code)
            return {"code": code}
    raise HTTPException(503, "Impossible de créer un salon.")


@router.get("/api/games/{code}")
def get_game(code: str, service: Service) -> dict[str, Any]:
    _existing(service, code)
    state = service.load(code)
    return tv_view(state, journal(service, state))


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


@router.post("/api/games/{code}/demo")
async def demo_setup(code: str, request: Request, service: Service) -> dict[str, str]:
    """Le MJ humain prépare les prétirés et lance l'embuscade de gobelins."""
    _existing(service, code)
    try:
        create_pregens(Dnd5e(service), code)
        enc = system_state(service.load(code)).encounter
        if enc is None or enc.over:
            start_ambush(Combat(service), code)
    except CommandError as exc:
        raise HTTPException(409, str(exc)) from exc
    await request.app.state.hub.broadcast(service, code)
    return {"status": "ok"}


def _owns(service: GameService, code: str, player_id: str, character_id: str) -> None:
    characters = system_state(service.load(code)).characters
    c = characters.get(character_id)
    if c is None or c.player_id != player_id:
        raise CommandError("Ce personnage n'est pas le tien.")


def run_player_command(
    service: GameService, code: str, player_id: str, msg: dict[str, Any]
) -> None:
    """Exécute une commande envoyée par un téléphone."""
    action = msg.get("action")
    cid = str(msg.get("character_id", ""))
    if action == "claim":
        Dnd5e(service).claim(code, cid, player_id)
        return
    _owns(service, code, player_id, cid)
    combat = Combat(service)
    match action:
        case "move":
            combat.move_to(code, cid, (int(msg["x"]), int(msg["y"])))
        case "attack":
            combat.attack(code, cid, str(msg["target"]))
        case "dash" | "dodge" | "disengage":
            combat.take_action(code, cid, action)
        case "end_turn":
            combat.end_turn(code, cid)
        case _:
            raise CommandError("Action inconnue.")


@router.websocket("/ws/{code}")
async def websocket(ws: WebSocket, code: str, token: str | None = None) -> None:
    app = ws.app
    service: GameService = app.state.service
    hub: Hub = app.state.hub
    if not service.load(code).created:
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
        await hub.broadcast(service, code)
        while True:
            msg = await ws.receive_json()
            if client.role != "player" or not isinstance(msg, dict):
                continue
            assert client.player_id is not None
            try:
                async with hub.lock:
                    await run_in_threadpool(
                        run_player_command, service, code, client.player_id, msg
                    )
            except (CommandError, KeyError, ValueError) as exc:
                await ws.send_json({"type": "error", "message": str(exc)})
                continue
            await hub.broadcast(service, code)
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(code, client)
