"""Greffons de règles : ce que le serveur et le MJ IA demandent à un système de jeu.

Le salon, les écrans et le MJ IA ne connaissent que cette interface. Chaque
système (5e, d100…) l'implémente dans son paquet et s'enregistre à l'import ;
une partie choisit le sien à sa création (`GameCreated.rules_system`).
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import cache
from importlib import resources
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from pydantic import BaseModel

from jdr.core.draft import Draft
from jdr.core.events import Event
from jdr.core.game import CommandError, GameService
from jdr.core.identity import Gender
from jdr.core.state import GameState
from jdr.rules.battle import Tallies
from jdr.rules.creation import CreationForm, HeroDraft

if TYPE_CHECKING:
    from jdr.gm.scenes import Scene

# Joue le tour d'un monstre (règles simples, ou Claude en tacticien).
MonsterTurn = Callable[[Draft, str], None]
StoryKind = Literal["roll", "info"]
# Une caractéristique affichée : libellé et valeur.
Fact = dict[str, str]


def fact(label: str, value: str) -> Fact:
    return {"label": label, "value": value}


# Au-delà, un dé est trop ancien pour être encore animé par un écran.
RECENT_EVENTS = 200
RECENT_ROLLS = 12


@dataclass(frozen=True)
class ShownRoll:
    """Un dé décisif (test, attaque) que les écrans font rouler avant d'en donner l'issue."""

    sides: Literal[20, 100]
    value: int
    text: str
    ok: bool | None = None  # None : le MJ juge du résultat


@dataclass(frozen=True)
class CharacterRef:
    """Ce que le salon et le MJ doivent savoir d'un personnage, quel que soit le système."""

    character_id: str
    name: str
    player_id: str | None
    alive: bool = True


@dataclass(frozen=True)
class GmContext:
    """Ce dont les outils du MJ ont besoin pour agir sur une partie."""

    service: GameService
    game_id: str
    scene: "Scene | None"
    monster_ai: MonsterTurn | None = None


# Un outil du MJ propre au système : le modèle de ses paramètres et ce qu'il fait.
GmHandler = tuple[type[BaseModel], Callable[[Any], str]]


class RuleSystem(ABC):
    system_id: ClassVar[str]
    title: ClassVar[str]
    pitch: ClassVar[str] = ""

    # --- Lecture -----------------------------------------------------------

    @abstractmethod
    def characters(self, state: GameState) -> list[CharacterRef]: ...

    @abstractmethod
    def in_combat(self, state: GameState) -> bool:
        """Un combat est-il en cours (et pas encore terminé) ?"""

    @abstractmethod
    def tv_view(self, state: GameState, log: list[str]) -> dict[str, Any]: ...

    @abstractmethod
    def player_view(self, state: GameState, player_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def battle_log(self, service: GameService, state: GameState) -> list[str]:
        """Narration de la dernière rencontre, pour la TV."""

    def battle_tallies(self, state: GameState, events: list[Event]) -> Tallies:
        """Bilan et résultats de la dernière rencontre ; vide sans combat."""
        return Tallies([])

    def shown_roll(self, state: GameState, event: Event) -> ShownRoll | None:
        """Le dé à animer pour cet événement, s'il en contient un."""
        return None

    def recent_rolls(self, state: GameState, events: list[Event]) -> list[dict[str, Any]]:
        """Derniers dés, du plus ancien au plus récent ; `id` : position dans la partie."""
        start = max(0, len(events) - RECENT_EVENTS)
        rolls = [
            {"id": at, **asdict(roll)}
            for at, event in enumerate(events[start:], start)
            if (roll := self.shown_roll(state, event)) is not None
        ]
        return rolls[-RECENT_ROLLS:]

    @abstractmethod
    def story_line(
        self, state: GameState, event: Event, in_scene: bool
    ) -> tuple[StoryKind, str] | None:
        """Ligne du récit pour un événement du système (jet, objet, début de combat…).

        `in_scene` est faux avant la première scène (préparation des prétirés).
        """

    # --- Commandes ---------------------------------------------------------

    @abstractmethod
    def create_pregens(self, service: GameService, game_id: str) -> None:
        """Crée les personnages prêts à jouer, s'ils n'existent pas encore."""

    @abstractmethod
    def claim(self, service: GameService, game_id: str, character_id: str, player_id: str) -> None:
        """Un joueur prend un personnage libre."""

    def creation_form(self) -> CreationForm:
        """Les choix offerts à un joueur qui crée son personnage."""
        raise CommandError("Pas de création libre avec ce système.")

    def create_hero(
        self, service: GameService, game_id: str, player_id: str, draft: HeroDraft
    ) -> None:
        """Crée le personnage d'un joueur, équipé, à partir de ses choix."""
        raise CommandError("Pas de création libre avec ce système.")

    def release_events(self, character_id: str) -> list[Event]:
        """Le joueur rend son personnage : libre s'il est prétiré, effacé s'il l'a créé."""
        raise CommandError("On ne peut pas rendre son personnage avec ce système.")

    @abstractmethod
    def player_action(
        self,
        service: GameService,
        game_id: str,
        character_id: str,
        msg: dict[str, Any],
        monster_ai: MonsterTurn | None,
    ) -> None:
        """Action de jeu envoyée par un téléphone (déplacement, attaque…)."""

    def blocked(self, state: GameState) -> bool:
        """Le combat attend-il un personnage qui ne peut plus jouer ?"""
        return False

    def unblock(self, service: GameService, game_id: str, monster_ai: MonsterTurn | None) -> None:
        """Relance un combat bloqué ; sans effet sur un combat normal."""
        return None

    def start_demo(
        self, service: GameService, game_id: str, monster_ai: MonsterTurn | None
    ) -> None:
        raise CommandError("Pas de démo pour ce système.")

    # --- MJ IA -------------------------------------------------------------

    @abstractmethod
    def gm_rules(self, locale: str) -> str:
        """Consignes du MJ propres aux règles (ajoutées aux consignes communes)."""

    @abstractmethod
    def gm_state(self, state: GameState) -> list[str]:
        """Lignes « État de la partie » du prompt : personnages, combat."""

    @abstractmethod
    def gm_tool_definitions(self, locale: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def gm_tools(self, ctx: GmContext) -> dict[str, GmHandler]: ...

    # --- Commerce (argent, butin, boutiques) --------------------------------

    def item_price(self, item_id: str) -> int | None:
        """Prix de l'objet dans l'unité de monnaie du système ; None s'il ne se vend pas."""
        return None

    def item_label(self, item_id: str) -> str:
        return item_id

    def item_facts(self, state: GameState, character_id: str, item_id: str) -> list[Fact]:
        """Caractéristiques de l'objet pour ce personnage ; vide s'il n'a pas d'effet chiffré."""
        return []

    def money_label(self, amount: int) -> str:
        """Somme lisible (« 12 po 5 pa », « 30 sous »)."""
        return str(amount)

    def inventory(self, state: GameState, character_id: str) -> dict[str, tuple[int, bool]]:
        """Objets portés : quantité, et s'ils sont équipés."""
        return {}

    def item_events(self, character_id: str, item_id: str, quantity: int) -> list[Event]:
        """Événements qui ajoutent (quantité positive) ou retirent un objet."""
        raise CommandError("Ce système ne gère pas le commerce.")

    # --- Aides -------------------------------------------------------------

    def character(self, state: GameState, character_id: str) -> CharacterRef:
        for c in self.characters(state):
            if c.character_id == character_id:
                return c
        raise CommandError(f"Personnage inconnu : {character_id}.")


def gender_note(gender: Gender | None) -> str:
    """Précision pour le MJ (« une femme, »), vide si le genre n'est pas connu."""
    return {"f": "une femme, ", "m": "un homme, "}.get(gender or "", "")


_RULES: dict[str, RuleSystem] = {}


def register_rules(system: RuleSystem) -> None:
    _RULES[system.system_id] = system


def rule_systems() -> dict[str, RuleSystem]:
    return dict(_RULES)


def rules_for(state: GameState) -> RuleSystem:
    system = _RULES.get(state.rules_system)
    if system is None:
        raise CommandError(f"Système de règles inconnu : {state.rules_system or 'aucun'}.")
    return system


@cache
def package_text(package: str, name: str, locale: str = "fr") -> str:
    """Texte fixe d'un paquet (`<paquet>/prompts/<langue>/<name>`), repli sur le français."""
    folder = resources.files(package).joinpath("prompts")
    path = folder.joinpath(locale, name)
    if not path.is_file():
        path = folder.joinpath("fr", name)
    return path.read_text(encoding="utf-8")


# --- Schémas des outils du MJ ------------------------------------------------

NULLABLE_STR: dict[str, Any] = {"type": ["string", "null"]}


def obj_schema(properties: dict[str, Any]) -> dict[str, Any]:
    """Objet JSON strict : toutes les propriétés requises, aucune autre."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _describe(schema: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
    """Ajoute les descriptions traduites aux propriétés (récursivement)."""
    out = dict(schema)
    if "properties" in schema:
        out["properties"] = {}
        for key, sub in schema["properties"].items():
            sub = _describe(sub, params)
            if key in params:
                sub = {**sub, "description": params[key]}
            out["properties"][key] = sub
    if "items" in schema:
        out["items"] = _describe(schema["items"], params)
    return out


def tool_definitions(
    schemas: dict[str, dict[str, Any]], texts: dict[str, Any]
) -> list[dict[str, Any]]:
    """Définitions d'outils pour l'API, dans l'ordre des schémas (stable, pour le cache).

    Pas de `strict` : avec une trentaine d'outils, la grammaire compilée dépasse la limite
    de l'API (400 « compiled grammar is too large »). Les arguments sont validés côté
    serveur par pydantic, et une erreur est renvoyée au modèle, qui corrige son appel.
    """
    return [
        {
            "name": name,
            "description": texts[name]["description"],
            "input_schema": _describe(schema, texts[name]["params"]),
        }
        for name, schema in schemas.items()
    ]
