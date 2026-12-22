"""Création libre d'un personnage d100 : vocation, origine et caractéristiques.

Les sept caractéristiques se répartissent par paliers de 5, entre 20 et 40, pour un
total de 225 : le niveau des personnages prêts à jouer.
"""

from jdr.core.events import AppearanceSet, Event, MoneyChanged
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.identity import Gender
from jdr.core.state import GameState
from jdr.ext import pregen_kit
from jdr.i18n import t
from jdr.rules.creation import (
    STARTING_PURSE,
    CreationForm,
    HeroDraft,
    Option,
    SkillInfo,
    StatRow,
    Stats,
    Step,
    Suggestion,
    new_hero_id,
)
from jdr.rules.d100.commands import build_spec, created_event
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import ItemEquipped, ItemGiven
from jdr.rules.d100.pregens import STARTING_MONEY
from jdr.rules.d100.rules import CHARACTERISTICS, SKILLS
from jdr.rules.d100.state import system_state
from jdr.rules.d100.views import gendered_label, label

GENDERS: tuple[Gender, ...] = ("f", "m")
LOWEST, HIGHEST, STEP = 20, 40, 5
TOTAL = 225
ARRAY = (40, 35, 35, 30, 30, 30, 25)
# Vocation : caractéristiques de la plus utile à la moins utile, et origine conseillée.
GUIDES: dict[str, tuple[str, str]] = {
    "sellsword": ("str end agi wil per pre int", "highlands"),
    "inquisitor": ("wil agi per int end pre str", "cloister"),
    "bonesetter": ("int per wil end agi pre str", "fenlands"),
    "cutpurse": ("agi per pre end wil int str", "lowcity"),
    "gravedigger": ("end str wil int per agi pre", "fenlands"),
}


def suggested_stats(vocation: str) -> dict[str, int]:
    return dict(zip(GUIDES[vocation][0].split(), ARRAY, strict=True))


def _labels(kind: str, key: str) -> dict[Gender, str]:
    return {g: gendered_label(kind, key, g) for g in GENDERS}


def _vocation(key: str) -> Option:
    skills = list(catalog().vocations[key].skills)
    return Option(
        id=key,
        labels=_labels("vocations", key),
        detail=" · ".join(label("skills", s) for s in skills),
        help=t(f"d100.help.vocations.{key}"),
        grants=skills,
        suggested=Suggestion(choices={"origin": GUIDES[key][1]}, stats=suggested_stats(key)),
    )


def _origin(key: str) -> Option:
    origin = catalog().origins[key]
    return Option(
        id=key,
        labels=_labels("origins", key),
        detail=" · ".join(label("skills", s) for s in origin.skills),
        help=t(f"d100.help.origins.{key}"),
        grants=origin.skills,
        bonuses=[origin.bonus],
    )


def creation_form() -> CreationForm:
    data = catalog()
    return CreationForm(
        steps=[
            Step(
                key="vocation",
                title="Vocation",
                hint="Ce que tu fais de ta vie, et ce que tu sais faire.",
                options=[_vocation(v) for v in data.vocations],
            ),
            Step(
                key="origin",
                title="Origine",
                hint="D'où tu viens : un bonus et une compétence.",
                options=[_origin(o) for o in data.origins],
            ),
        ],
        stats=Stats(
            hint="Les valeurs conseillées pour ta vocation sont déjà réparties. "
            "Baisse une valeur pour récupérer des points, puis monte celle que tu veux.",
            rows=[
                StatRow(
                    id=c,
                    label=label("characteristics", c),
                    help=t(f"d100.help.characteristics.{c}"),
                )
                for c in CHARACTERISTICS
            ],
            step=STEP,
            costs={v: v - LOWEST for v in range(LOWEST, HIGHEST + 1, STEP)},
            budget=TOTAL - LOWEST * len(CHARACTERISTICS),
        ),
        skills={
            s: SkillInfo(label=label("skills", s), help=t(f"d100.help.skills.{s}")) for s in SKILLS
        },
    )


def validate_stats(stats: dict[str, int]) -> None:
    if set(stats) != set(CHARACTERISTICS):
        raise CommandError("Il faut une valeur pour chacune des sept caractéristiques.")
    if any(not LOWEST <= v <= HIGHEST or v % STEP for v in stats.values()):
        raise CommandError(f"Chaque valeur va de {LOWEST} à {HIGHEST}, par paliers de {STEP}.")
    if sum(stats.values()) > TOTAL:
        raise CommandError(f"Le total des caractéristiques ne peut pas dépasser {TOTAL}.")


def create_hero(service: GameService, game_id: str, player_id: str, draft: HeroDraft) -> None:
    """Crée le personnage d'un joueur, équipé et prêt à jouer, en une seule commande."""
    validate_stats(draft.stats)
    vocation = draft.choice("vocation")

    def decide(state: GameState, _: Roller) -> list[Event]:
        if player_id not in state.players:
            raise CommandError("Ce joueur n'est pas dans la partie.")
        cid = new_hero_id(system_state(state).characters, state.purses)
        spec = build_spec(
            cid, draft.name, draft.choice("origin"), vocation, draft.stats, player_id, draft.gender
        )
        voc = catalog().vocations[vocation]
        extra, extra_equip = pregen_kit(state, "d100", vocation)
        given = [*voc.kit, *extra]
        equip = [*voc.equip, *extra_equip]
        events: list[Event] = [
            created_event(spec),
            *(ItemGiven(character_id=cid, item_id=i, quantity=n, starting=True) for i, n in given),
            *(ItemEquipped(character_id=cid, item_id=i) for i in equip),
            MoneyChanged(character_id=cid, amount=STARTING_MONEY, reason=STARTING_PURSE),
        ]
        if draft.appearance is not None:
            events.append(AppearanceSet(character_id=cid, appearance=draft.appearance))
        return events

    service.execute(game_id, decide)
