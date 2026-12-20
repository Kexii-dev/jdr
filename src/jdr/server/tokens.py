"""Codes de salon et jetons d'appareil.

Le code de salon (6 lettres) sert aussi d'identifiant de partie. Un jeton
d'appareil est signé par le serveur : le téléphone le garde et se reconnecte
tout seul après une mise en veille, sans compte ni mot de passe.
"""

import base64
import hashlib
import hmac
import secrets

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # sans I ni O, faciles à confondre


def new_room_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(6))


def _sign(secret: str, payload: str) -> str:
    mac = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:18]).decode()


def device_token(secret: str, game_id: str, player_id: str) -> str:
    return f"{game_id}.{player_id}.{_sign(secret, f'{game_id}:{player_id}')}"


def read_token(secret: str, token: str) -> tuple[str, str] | None:
    """Renvoie (partie, joueur) si le jeton est authentique."""
    try:
        game_id, player_id, signature = token.split(".")
    except ValueError:
        return None
    expected = _sign(secret, f"{game_id}:{player_id}")
    if not hmac.compare_digest(signature, expected):
        return None
    return game_id, player_id
