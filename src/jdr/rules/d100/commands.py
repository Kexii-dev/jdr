"""Commandes d100 sur une partie, au-dessus du service de partie générique."""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.state import GameState
from jdr.rules.d100.character import Character
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import (
    CharacterClaimed,
    CharacterCreated,
    ItemEquipped,
    ItemGiven,
    ItemRemoved,
    TestMade,
)
from jdr.rules.d100.rules import CHARACTERISTICS, DIFFICULTIES, MAX_RANK, SKILLS, resolve
from jdr.rules.d100.state import system_state

DEFAULT_REPRIEVE = 2


def wounds_for(characteristics: dict[str, int]) -> int:
    """Seuil de blessures : la carrure et le cran comptent, l'endurance deux fois."""
    c = characteristics
    return c["str"] // 10 + 2 * (c["end"] // 10) + c["wil"] // 10


class CharacterSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    character_id: str = Field(min_length=1, max_length=40)
    player_id: str | None = None
    name: str = Field(min_length=1, max_length=40)
    origin: str
    vocation: str
    characteristics: dict[str, int]
    skills: dict[str, int] = {}
    reprieve: int = Field(default=DEFAULT_REPRIEVE, ge=0, le=5)

    @model_validator(mode="after")
    def _check(self) -> "CharacterSpec":
        data = catalog()
        if self.origin not in data.origins:
            raise ValueError(f"Origine inconnue : {self.origin}.")
        if self.vocation not in data.vocations:
            raise ValueError(f"Vocation inconnue : {self.vocation}.")
        if set(self.characteristics) != set(CHARACTERISTICS):
            raise ValueError(f"Il faut les sept caractéristiques : {', '.join(CHARACTERISTICS)}.")
        if any(not 1 <= v <= 100 for v in self.characteristics.values()):
            raise ValueError("Une caractéristique va de 1 à 100.")
        for skill, rank in self.skills.items():
            if skill not in SKILLS:
                raise ValueError(f"Compétence inconnue : {skill}.")
            if not 1 <= rank <= MAX_RANK:
                raise ValueError(f"Un palier de compétence va de 1 à {MAX_RANK}.")
        return self


def build_spec(
    character_id: str,
    name: str,
    origin: str,
    vocation: str,
    base: dict[str, int],
    player_id: str | None = None,
) -> CharacterSpec:
    """Personnage à partir de caractéristiques de base, d'une origine et d'une vocation.

    L'origine ajoute ses bonus et une compétence au premier palier ; la vocation
    apporte ses compétences (les paliers s'additionnent, trois au plus).
    """
    data = catalog()
    if origin not in data.origins or vocation not in data.vocations:
        raise CommandError("Origine ou vocation inconnue.")
    o, v = data.origins[origin], data.vocations[vocation]
    stats = {k: base[k] + o.bonus.get(k, 0) for k in CHARACTERISTICS}
    skills = dict(v.skills)
    for s in o.skills:
        skills[s] = min(MAX_RANK, skills.get(s, 0) + 1)
    return CharacterSpec(
        character_id=character_id,
        player_id=player_id,
        name=name,
        origin=origin,
        vocation=vocation,
        characteristics=stats,
        skills=skills,
    )


class D100:
    """Commandes d100 : création, prise en main, tests."""

    def __init__(self, service: GameService) -> None:
        self.service = service

    def character(self, game_id: str, character_id: str) -> Character:
        c = system_state(self.service.load(game_id)).characters.get(character_id)
        if c is None:
            raise CommandError("Personnage introuvable.")
        return c

    def create_character(self, game_id: str, spec: CharacterSpec) -> Character:
        def decide(state: GameState, _: Roller) -> list[Event]:
            if spec.character_id in system_state(state).characters:
                raise CommandError("Ce personnage existe déjà.")
            return [
                CharacterCreated(
                    character_id=spec.character_id,
                    player_id=spec.player_id,
                    name=spec.name,
                    origin=spec.origin,
                    vocation=spec.vocation,
                    characteristics=dict(spec.characteristics),
                    skills=dict(spec.skills),
                    wounds_max=wounds_for(spec.characteristics),
                    reprieve=spec.reprieve,
                )
            ]

        self.service.execute(game_id, decide)
        return self.character(game_id, spec.character_id)

    def claim(self, game_id: str, character_id: str, player_id: str) -> None:
        def decide(state: GameState, _: Roller) -> list[Event]:
            if player_id not in state.players:
                raise CommandError("Ce joueur n'est pas dans la partie.")
            c = system_state(state).characters.get(character_id)
            if c is None:
                raise CommandError("Personnage introuvable.")
            if c.player_id not in (None, player_id):
                raise CommandError("Ce personnage est déjà pris.")
            return [CharacterClaimed(character_id=character_id, player_id=player_id)]

        self.service.execute(game_id, decide)

    def test(
        self,
        game_id: str,
        character_id: str,
        *,
        skill: str | None = None,
        characteristic: str | None = None,
        difficulty: str = "normal",
    ) -> TestMade:
        """Test d'une compétence (ou d'une caractéristique seule) au d100."""
        if skill is not None and skill not in SKILLS:
            raise CommandError(f"Compétence inconnue : {skill}. Compétences : {', '.join(SKILLS)}.")
        if skill is None and characteristic not in CHARACTERISTICS:
            raise CommandError(
                f"Caractéristique inconnue : {characteristic}. "
                f"Caractéristiques : {', '.join(CHARACTERISTICS)}."
            )
        if difficulty not in DIFFICULTIES:
            raise CommandError(f"Difficulté inconnue : {difficulty}.")
        made: list[TestMade] = []

        def decide(state: GameState, roller: Roller) -> list[Event]:
            c = system_state(state).characters.get(character_id)
            if c is None:
                raise CommandError("Personnage introuvable.")
            if not c.alive:
                raise CommandError(f"{c.name} est hors de combat.")
            base = SKILLS[skill] if skill else characteristic
            assert base is not None
            target = c.target(base, skill, difficulty)
            roll = roller.roll(character_id, "1d100", reason=skill or base).total
            out = resolve(roll, target)
            event = TestMade(
                character_id=character_id,
                characteristic=base,
                skill=skill,
                difficulty=difficulty,
                target=out.target,
                roll=out.roll,
                success=out.success,
                margin=out.margin,
                double=out.double,
            )
            made.append(event)
            return [event]

        self.service.execute(game_id, decide)
        return made[0]

    # --- Inventaire ------------------------------------------------------

    def _owned(self, state: GameState, character_id: str) -> Character:
        c = system_state(state).characters.get(character_id)
        if c is None:
            raise CommandError("Personnage introuvable.")
        return c

    def give_item(self, game_id: str, character_id: str, item_id: str, quantity: int = 1) -> None:
        if not catalog().is_item(item_id):
            raise CommandError(f"Objet inconnu : {item_id}. Utilise search_items.")
        if quantity < 1:
            raise CommandError("Quantité invalide.")

        def decide(state: GameState, _: Roller) -> list[Event]:
            self._owned(state, character_id)
            return [ItemGiven(character_id=character_id, item_id=item_id, quantity=quantity)]

        self.service.execute(game_id, decide)

    def remove_item(self, game_id: str, character_id: str, item_id: str, quantity: int = 1) -> None:
        def decide(state: GameState, _: Roller) -> list[Event]:
            c = self._owned(state, character_id)
            have = c.inventory.get(item_id)
            if have is None or have.quantity < quantity or quantity < 1:
                raise CommandError(f"{c.name} n'a pas cet objet en quantité suffisante.")
            return [ItemRemoved(character_id=character_id, item_id=item_id, quantity=quantity)]

        self.service.execute(game_id, decide)

    def equip(self, game_id: str, character_id: str, item_id: str, equipped: bool = True) -> None:
        data = catalog()
        if item_id not in data.weapons and item_id not in data.armor:
            raise CommandError("Seules les armes et les armures s'équipent.")

        def decide(state: GameState, _: Roller) -> list[Event]:
            c = self._owned(state, character_id)
            if item_id not in c.inventory:
                raise CommandError(f"{c.name} n'a pas cet objet.")
            return [ItemEquipped(character_id=character_id, item_id=item_id, equipped=equipped)]

        self.service.execute(game_id, decide)
