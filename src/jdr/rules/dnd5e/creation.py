"""Création libre d'un personnage 5e : classe, espèce, historique, valeurs, compétences.

Chaque classe a des réglages conseillés (valeurs, historique, compétences) pour qu'un
débutant n'ait qu'à valider, et un équipement de départ qu'elle sait manier.
"""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import permutations
from unicodedata import normalize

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
    Picks,
    SkillInfo,
    StatRow,
    Stats,
    Step,
    Suggestion,
    new_hero_id,
)
from jdr.rules.dnd5e.commands import SPECIES_SKILLS, CharacterSpec, build_character_event
from jdr.rules.dnd5e.data import gendered_label, label, srd
from jdr.rules.dnd5e.events import ItemEquipped, ItemGiven
from jdr.rules.dnd5e.pregens import STARTING_MONEY, STARTING_POTION
from jdr.rules.dnd5e.rules import (
    ABILITIES,
    POINT_BUY_BUDGET,
    POINT_BUY_COST,
    SKILLS,
    STANDARD_ARRAY,
    modifier,
)
from jdr.rules.dnd5e.state import system_state

GENDERS: tuple[Gender, ...] = ("f", "m")


@dataclass(frozen=True)
class ClassGuide:
    """Conseils et équipement de départ d'une classe."""

    abilities: str  # de la plus utile à la moins utile : reçoivent 15, 14, 13, 12, 10, 8
    background: str
    skills: tuple[str, ...]  # conseillées, dans l'ordre
    items: tuple[str, ...]  # tout est équipé


GUIDES: dict[str, ClassGuide] = {
    "barbarian": ClassGuide(
        "str con dex wis cha int",
        "soldier",
        ("perception", "survival"),
        ("greataxe", "handaxe"),
    ),
    "bard": ClassGuide(
        "cha dex con wis int str",
        "acolyte",
        ("persuasion", "performance", "perception", "deception"),
        ("leather", "light-crossbow", "dagger"),
    ),
    "cleric": ClassGuide(
        "wis con str cha dex int",
        "acolyte",
        ("medicine", "persuasion", "history"),
        ("chain-shirt", "shield", "mace"),
    ),
    "druid": ClassGuide(
        "wis con dex int cha str",
        "sage",
        ("nature", "perception", "survival"),
        ("leather", "shield", "quarterstaff"),
    ),
    "fighter": ClassGuide(
        "str con dex wis cha int",
        "soldier",
        ("perception", "survival"),
        ("chain-mail", "shield", "longsword"),
    ),
    "monk": ClassGuide(
        "dex wis con str int cha",
        "criminal",
        ("acrobatics", "insight", "athletics"),
        ("quarterstaff", "dart"),
    ),
    "paladin": ClassGuide(
        "str cha con wis dex int",
        "soldier",
        ("persuasion", "insight", "medicine"),
        ("chain-mail", "shield", "longsword"),
    ),
    "ranger": ClassGuide(
        "dex con wis str int cha",
        "criminal",
        ("perception", "survival", "nature"),
        ("leather", "longbow", "shortsword"),
    ),
    "rogue": ClassGuide(
        "dex con int cha wis str",
        "criminal",
        ("perception", "acrobatics", "investigation", "deception", "insight"),
        ("leather", "shortbow", "dagger"),
    ),
    "sorcerer": ClassGuide(
        "cha con dex wis int str",
        "acolyte",
        ("arcana", "persuasion", "deception"),
        ("quarterstaff",),
    ),
    "warlock": ClassGuide(
        "cha con dex wis int str",
        "acolyte",
        ("arcana", "deception", "investigation"),
        ("leather", "quarterstaff"),
    ),
    "wizard": ClassGuide(
        "int con dex wis cha str",
        "sage",
        ("investigation", "insight", "medicine"),
        ("quarterstaff",),
    ),
}


def suggested_scores(class_id: str) -> dict[str, int]:
    return dict(zip(GUIDES[class_id].abilities.split(), STANDARD_ARRAY, strict=True))


def _labels(kind: str, key: str) -> dict[Gender, str]:
    return {g: gendered_label(kind, key, g) for g in GENDERS}


def _advised_first(skills: list[str], advised: tuple[str, ...]) -> list[str]:
    return [*(s for s in advised if s in skills), *(s for s in skills if s not in advised)]


def _class_option(class_id: str) -> Option:
    cls, guide = srd().classes[class_id], GUIDES[class_id]
    main = label("abilities", guide.abilities.split()[0])
    return Option(
        id=class_id,
        labels=_labels("classes", class_id),
        detail=f"Dé de vie d{cls.hit_die} · {main}",
        help=t(f"dnd5e.help.classes.{class_id}"),
        picks=Picks(
            title="Compétences de classe",
            count=cls.skill_count,
            options=_advised_first(cls.skill_choices, guide.skills),
        ),
        suggested=Suggestion(
            choices={"background": guide.background}, stats=suggested_scores(class_id)
        ),
    )


def _species_option(species_id: str) -> Option:
    skills = SPECIES_SKILLS.get(species_id)
    return Option(
        id=species_id,
        labels=_labels("species", species_id),
        detail=f"Vitesse {srd().species[species_id].speed} pi",
        help=t(f"dnd5e.help.species.{species_id}"),
        picks=Picks(title="Compétence d'espèce", count=1, options=list(skills)) if skills else None,
    )


def _background_option(background_id: str) -> Option:
    bg = srd().backgrounds[background_id]
    options = bg.ability_options
    return Option(
        id=background_id,
        labels=_labels("backgrounds", background_id),
        detail=" · ".join(label("skills", s) for s in bg.skills),
        help=t(f"dnd5e.help.backgrounds.{background_id}"),
        grants=bg.skills,
        bonuses=[
            *({a: 2, b: 1} for a, b in permutations(options, 2)),
            dict.fromkeys(options, 1),
        ],
    )


def creation_form() -> CreationForm:
    data = srd()
    return CreationForm(
        steps=[
            Step(
                key="class",
                title="Classe",
                hint="Ta façon de te battre et d'aider le groupe.",
                options=[_class_option(c) for c in sorted(data.classes, key=_by("classes"))],
            ),
            Step(
                key="species",
                title="Espèce",
                hint="Le peuple dont tu viens.",
                options=[_species_option(s) for s in sorted(data.species, key=_by("species"))],
            ),
            Step(
                key="background",
                title="Historique",
                hint="Ta vie d'avant l'aventure : deux compétences et un bonus.",
                options=[_background_option(b) for b in data.backgrounds],
            ),
        ],
        stats=Stats(
            hint="Les valeurs conseillées pour ta classe sont déjà réparties. "
            "Baisse une valeur pour récupérer des points, puis monte celle que tu veux.",
            rows=[
                StatRow(
                    id=a,
                    label=label("abilities", a),
                    help=t(f"dnd5e.help.abilities.{a}"),
                )
                for a in ABILITIES
            ],
            step=1,
            costs=POINT_BUY_COST,
            budget=POINT_BUY_BUDGET,
            notes={v: f"{modifier(v):+d}" for v in range(8, 18)},
        ),
        skills={
            s: SkillInfo(label=label("skills", s), help=t(f"dnd5e.help.skills.{s}")) for s in SKILLS
        },
    )


def _by(kind: str) -> Callable[[str], str]:
    """Clé de tri alphabétique sur le nom français, sans tenir compte des accents."""
    return lambda key: normalize("NFD", label(kind, key))


def _gear(state: GameState, cid: str, class_id: str) -> list[Event]:
    """Équipement de départ de la classe, puis celui des extensions cochées."""
    armor = srd().armor
    items = [(item, 1) for item in GUIDES[class_id].items]
    extra, extra_equip = pregen_kit(state, "dnd5e", class_id)
    equip = [*GUIDES[class_id].items, *extra_equip]
    # Une seule armure à la fois : la dernière donnée remplace les autres.
    bodies = [i for i in equip if i in armor and armor[i].category != "shield"]
    given = [*items, (STARTING_POTION, 1), *extra]
    return [
        *(ItemGiven(character_id=cid, item_id=i, quantity=n, starting=True) for i, n in given),
        *(ItemEquipped(character_id=cid, item_id=i) for i in equip if i not in bodies[:-1]),
    ]


def create_hero(service: GameService, game_id: str, player_id: str, draft: HeroDraft) -> None:
    """Crée le personnage d'un joueur, équipé et prêt à jouer, en une seule commande."""
    class_id = draft.choice("class")
    species_id = draft.choice("species")
    wanted = 1 if species_id in SPECIES_SKILLS else 0
    if len(draft.skills.get("species", [])) != wanted:
        raise CommandError(f"Compétences d'espèce à choisir : {wanted}.")

    def decide(state: GameState, _: Roller) -> list[Event]:
        cid = new_hero_id(system_state(state).characters, state.purses)
        created = build_character_event(
            CharacterSpec(
                character_id=cid,
                player_id=player_id,
                name=draft.name,
                gender=draft.gender,
                class_id=class_id,
                species_id=species_id,
                background_id=draft.choice("background"),
                base_scores=draft.stats,
                ability_bonus=draft.bonus,
                class_skills=draft.skills.get("class", []),
                species_skills=draft.skills.get("species", []),
            ),
            state,
        )
        events: list[Event] = [
            created,
            *_gear(state, cid, class_id),
            MoneyChanged(character_id=cid, amount=STARTING_MONEY, reason=STARTING_PURSE),
        ]
        if draft.appearance is not None:
            events.append(AppearanceSet(character_id=cid, appearance=draft.appearance))
        return events

    service.execute(game_id, decide)
