"""Vues du système d100 pour les écrans : la TV (publique) et le téléphone (privé).

Même format que les vues 5e : le téléphone affiche des sections et des actions.
"""

from typing import Any

from jdr.core.state import GameState
from jdr.i18n import t
from jdr.rules.d100.character import Character
from jdr.rules.d100.rules import CHARACTERISTICS, SKILLS
from jdr.rules.d100.state import system_state

View = dict[str, Any]


def label(kind: str, key: str) -> str:
    """Nom traduit (`d100.<kind>.<key>`), ou la clé elle-même s'il manque."""
    full = f"d100.{kind}.{key}"
    text = t(full)
    return key if text == full else text


def _look(state: GameState, character_id: str) -> View | None:
    a = state.appearances.get(character_id)
    return a.model_dump() if a else None


def _title(c: Character) -> str:
    return f"{label('origins', c.origin)}, {label('vocations', c.vocation)}"


def tv_view(state: GameState, log: list[str]) -> View:
    sys = system_state(state)
    return {
        "game": {"id": state.game_id, "name": state.name},
        "players": [{"id": p.player_id, "name": p.name} for p in state.players.values()],
        "characters": [
            {
                "id": c.character_id,
                "name": c.name,
                "player_id": c.player_id,
                "class": label("vocations", c.vocation),
                "hp": c.wounds,
                "hp_max": c.wounds_max,
                "appearance": _look(state, c.character_id),
            }
            for c in sys.characters.values()
        ],
        "encounter": None,
        "log": log[-40:],
    }


def _skill_help(c: Character, s: str) -> str:
    base = label("characteristics", SKILLS[s])
    what = t(f"d100.help.skills.{s}")
    if c.skills.get(s):
        return t("d100.help.skill", what=what, characteristic=base)
    return t("d100.help.untrained", what=what, characteristic=base)


def sheet(c: Character) -> list[View]:
    trained = sorted((s for s in SKILLS if c.skills.get(s)), key=lambda s: label("skills", s))
    untrained = sorted((s for s in SKILLS if not c.skills.get(s)), key=lambda s: label("skills", s))
    return [
        {
            "title": _title(c),
            "fields": [
                {
                    "label": "Blessures",
                    "value": f"{c.wounds}/{c.wounds_max}",
                    "help": t("d100.help.wounds"),
                },
                {"label": "Sursis", "value": c.reprieve, "help": t("d100.help.reprieve")},
            ],
        },
        {
            "title": "Caractéristiques",
            "fields": [
                {
                    "label": label("characteristics", k),
                    "value": c.characteristics[k],
                    "help": t(
                        "d100.help.characteristic",
                        name=label("characteristics", k),
                        what=t(f"d100.help.characteristics.{k}"),
                    ),
                }
                for k in CHARACTERISTICS
            ],
        },
        {
            "title": "Compétences",
            "fields": [
                {
                    "label": label("skills", s) + " " + "●" * c.skills[s],
                    "value": c.skill_value(s),
                    "help": _skill_help(c, s),
                }
                for s in trained
            ],
        },
        {
            "title": "Sans formation",
            "fields": [
                {
                    "label": label("skills", s),
                    "value": c.skill_value(s),
                    "help": _skill_help(c, s),
                }
                for s in untrained
            ],
        },
    ]


def player_view(state: GameState, player_id: str) -> View:
    sys = system_state(state)
    mine = [c for c in sys.characters.values() if c.player_id == player_id]
    free = [c for c in sys.characters.values() if c.player_id is None]
    return {
        "player": {"id": player_id, "name": state.players[player_id].name},
        "characters": [
            {
                "id": c.character_id,
                "name": c.name,
                "appearance": _look(state, c.character_id),
                "sections": sheet(c),
                "combat": None,
                "your_turn": False,
                "actions": [],
            }
            for c in mine
        ],
        "claimable": [
            {"id": c.character_id, "name": c.name, "class": label("vocations", c.vocation)}
            for c in free
        ],
        "encounter": None,
    }
