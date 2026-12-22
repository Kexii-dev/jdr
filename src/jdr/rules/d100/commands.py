"""Commandes d100 sur une partie, au-dessus du service de partie générique."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.identity import Gender
from jdr.core.state import GameState
from jdr.i18n import t
from jdr.rules.d100.abilities import TALENTS, remaining, talents_of
from jdr.rules.d100.character import Character
from jdr.rules.d100.combat.model import cells_between
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import (
    CharacterClaimed,
    CharacterCreated,
    DreadEased,
    DreadGained,
    Healed,
    ItemEquipped,
    ItemGiven,
    ItemRemoved,
    ItemUsed,
    ReprieveSpent,
    Rested,
    TaintGained,
    TalentUsed,
    TestMade,
    XpGained,
)
from jdr.rules.d100.progression import advance_event, wounds_for
from jdr.rules.d100.rules import CHARACTERISTICS, DIFFICULTIES, MAX_RANK, SKILLS, resolve
from jdr.rules.d100.state import system_state

DEFAULT_REPRIEVE = 2
STIGMA_EVERY = 5
TABLE_SIZE = 6

Intensity = Literal["minor", "serious", "terrible"]
# Difficulté du test et prix d'un échec, selon l'intensité de l'horreur.
INTENSITIES: dict[str, tuple[str, int]] = {
    "minor": ("normal", 1),
    "serious": ("hard", 2),
    "terrible": ("harsh", 3),
}


class CharacterSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    character_id: str = Field(min_length=1, max_length=40)
    player_id: str | None = None
    name: str = Field(min_length=1, max_length=40)
    gender: Gender | None = None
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
    gender: Gender | None = None,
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
        gender=gender,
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
                    gender=spec.gender,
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

    def _roll_test(
        self, roller: Roller, c: Character, characteristic: str, skill: str | None, difficulty: str
    ) -> TestMade:
        target = c.target(characteristic, skill, difficulty)
        out = resolve(
            roller.roll(c.character_id, "1d100", reason=skill or characteristic).total, target
        )
        return TestMade(
            character_id=c.character_id,
            characteristic=characteristic,
            skill=skill,
            difficulty=difficulty,
            target=out.target,
            roll=out.roll,
            success=out.success,
            margin=out.margin,
            double=out.double,
        )

    def fear_test(self, game_id: str, character_id: str, intensity: Intensity) -> list[Event]:
        """Test de Sang-froid face à l'horreur ; un échec nourrit l'effroi."""
        difficulty, cost = INTENSITIES[intensity]
        produced: list[Event] = []

        def decide(state: GameState, roller: Roller) -> list[Event]:
            c = self._owned(state, character_id)
            made = self._roll_test(roller, c, "wil", "resolve", difficulty)
            events: list[Event] = [made]
            if not made.success:
                amount = cost + (1 if made.double else 0)
                total = c.dread + amount
                trouble = None
                if total >= c.dread_threshold:
                    n = roller.roll(character_id, f"1d{TABLE_SIZE}", reason="trouble").total
                    trouble, total = t(f"d100.troubles.{n}"), 0
                events.append(
                    DreadGained(
                        character_id=character_id, amount=amount, total=total, trouble=trouble
                    )
                )
            produced.extend(events)
            return events

        self.service.execute(game_id, decide)
        return produced

    def taint_test(self, game_id: str, character_id: str, intensity: Intensity) -> list[Event]:
        """Test de Volonté face aux ténèbres ; un échec souille."""
        difficulty, cost = INTENSITIES[intensity]
        produced: list[Event] = []

        def decide(state: GameState, roller: Roller) -> list[Event]:
            c = self._owned(state, character_id)
            made = self._roll_test(roller, c, "wil", None, difficulty)
            events: list[Event] = [made]
            if not made.success:
                amount = cost + (1 if made.double else 0)
                total = c.taint + amount
                stigma = None
                if total // STIGMA_EVERY > c.taint // STIGMA_EVERY:
                    n = roller.roll(character_id, f"1d{TABLE_SIZE}", reason="stigmate").total
                    stigma = t(f"d100.stigmas.{n}")
                events.append(
                    TaintGained(
                        character_id=character_id, amount=amount, total=total, stigma=stigma
                    )
                )
            produced.extend(events)
            return events

        self.service.execute(game_id, decide)
        return produced

    def reroll(self, game_id: str, character_id: str) -> TestMade:
        """Dépense un point de sursis pour relancer le dernier test raté du personnage."""
        made: list[TestMade] = []

        def decide(state: GameState, roller: Roller) -> list[Event]:
            c = self._owned(state, character_id)
            last = system_state(state).last_test
            if c.reprieve < 1:
                raise CommandError(f"{c.name} n'a plus de sursis.")
            if last is None or last.character_id != character_id or last.success or last.reroll:
                raise CommandError("Seul le dernier test raté peut être relancé, une fois.")
            again = self._roll_test(roller, c, last.characteristic, last.skill, last.difficulty)
            again = again.model_copy(update={"reroll": True})
            made.append(again)
            return [ReprieveSpent(character_id=character_id, reason="reroll"), again]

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

    # --- Objets utilisés par les joueurs -----------------------------------------

    def use_item(
        self, game_id: str, character_id: str, item_id: str, target_id: str | None = None
    ) -> list[Event]:
        """Panser, soigner ou réconforter. En combat : l'action du tour, cible au contact."""
        effect = catalog().consumables.get(item_id)
        if effect is None:
            raise CommandError("Cet objet ne s'utilise pas ainsi.")
        target_id = target_id or character_id
        made: list[Event] = []

        def decide(state: GameState, roller: Roller) -> list[Event]:
            sys = system_state(state)
            user = self._owned(state, character_id)
            target = sys.characters.get(target_id)
            if target is None:
                raise CommandError("Personnage introuvable.")
            if item_id not in user.inventory:
                raise CommandError(f"{user.name} n'a pas cet objet.")
            wounds = target.wounds
            enc = sys.encounter
            if enc is not None and not enc.over and character_id in enc.fighters:
                me = enc.fighters[character_id]
                if enc.active.fighter_id != character_id or not me.can_act:
                    raise CommandError("Ce n'est pas ton tour.")
                if me.action_used:
                    raise CommandError("Tu as déjà agi ce tour-ci.")
                other = enc.fighters.get(target_id)
                if other is not None:
                    if cells_between(me.pos, other.pos) > 1:
                        raise CommandError(f"{other.name} est trop loin : il faut être au contact.")
                    if other.dead:
                        raise CommandError(f"{other.name} est mort.")
                    wounds = other.wounds
            elif not user.alive:
                raise CommandError(f"{user.name} est hors de combat.")
            events: list[Event] = [
                ItemUsed(character_id=character_id, item_id=item_id, target_id=target_id)
            ]
            amount = 0
            if effect.skill is not None:
                test = self._roll_test(roller, user, SKILLS[effect.skill], effect.skill, "normal")
                events.append(test)
                amount = 1 + test.margin if test.success else 0
            elif effect.heal is not None:
                amount = roller.roll(character_id, effect.heal, reason=item_id).total
            after = min(target.wounds_max, max(0, wounds) + amount)
            if after > max(0, wounds):
                events.append(
                    Healed(
                        character_id=target_id,
                        amount=after - max(0, wounds),
                        wounds_after=after,
                        by_id=character_id,
                        source=item_id,
                    )
                )
            if effect.calm and target.dread > 0:
                eased = min(effect.calm, target.dread)
                events.append(
                    DreadEased(
                        character_id=target_id,
                        amount=eased,
                        dread_after=target.dread - eased,
                        by_id=character_id,
                        source=item_id,
                    )
                )
            made.extend(events)
            return events

        self.service.execute(game_id, decide)
        return made

    def use_talent(
        self, game_id: str, character_id: str, talent_id: str, target_id: str | None = None
    ) -> list[Event]:
        """Talent de vocation : remettre les os, prier contre l'effroi. En combat : l'action."""
        talent = TALENTS.get(talent_id)
        if talent is None:
            raise CommandError("Talent inconnu.")
        target_id = target_id or character_id
        made: list[Event] = []

        def decide(state: GameState, roller: Roller) -> list[Event]:
            sys = system_state(state)
            user = self._owned(state, character_id)
            target = sys.characters.get(target_id)
            if target is None:
                raise CommandError("Personnage introuvable.")
            if talent not in talents_of(user):
                raise CommandError(f"{user.name} n'a pas ce talent.")
            if talent.reach == 0 and target_id != character_id:
                raise CommandError("Ce talent ne s'applique qu'à toi.")
            if remaining(user, talent) < 1:
                raise CommandError(f"{talent.label} : plus d'utilisation avant un repos.")
            if not user.alive:
                raise CommandError(f"{user.name} est hors de combat.")
            wounds = target.wounds
            enc = sys.encounter
            if enc is not None and not enc.over and character_id in enc.fighters:
                me = enc.fighters[character_id]
                if enc.active.fighter_id != character_id or not me.can_act:
                    raise CommandError("Ce n'est pas ton tour.")
                if me.action_used:
                    raise CommandError("Tu as déjà agi ce tour-ci.")
                other = enc.fighters.get(target_id)
                if other is not None:
                    if cells_between(me.pos, other.pos) > talent.reach:
                        raise CommandError(f"{other.name} est hors de portée.")
                    if other.dead:
                        raise CommandError(f"{other.name} est mort.")
                    wounds = other.wounds
            test = self._roll_test(roller, user, SKILLS[talent.skill], talent.skill, "normal")
            events: list[Event] = [
                TalentUsed(character_id=character_id, talent_id=talent_id, target_id=target_id),
                test,
            ]
            amount = 1 + test.margin if test.success else 0
            if talent.effect == "wounds":
                after = min(target.wounds_max, max(0, wounds) + amount)
                if after > max(0, wounds):
                    events.append(
                        Healed(
                            character_id=target_id,
                            amount=after - max(0, wounds),
                            wounds_after=after,
                            by_id=character_id,
                            source=talent_id,
                        )
                    )
            elif amount and target.dread > 0:
                eased = min(amount, target.dread)
                events.append(
                    DreadEased(
                        character_id=target_id,
                        amount=eased,
                        dread_after=target.dread - eased,
                        by_id=character_id,
                        source=talent_id,
                    )
                )
            made.extend(events)
            return events

        self.service.execute(game_id, decide)
        return made

    def rest(self, game_id: str, kind: Literal["short", "long"]) -> None:
        def decide(state: GameState, _: Roller) -> list[Event]:
            enc = system_state(state).encounter
            if enc is not None and not enc.over:
                raise CommandError("On ne se repose pas en plein combat.")
            return [Rested(kind=kind)]

        self.service.execute(game_id, decide)

    def hand_over(
        self, game_id: str, character_id: str, item_id: str, target_id: str, quantity: int = 1
    ) -> None:
        """Donner un objet à un autre personnage, hors combat."""

        def decide(state: GameState, _: Roller) -> list[Event]:
            sys = system_state(state)
            if sys.encounter is not None and not sys.encounter.over:
                raise CommandError("Pas d'échange d'objets pendant le combat.")
            user = self._owned(state, character_id)
            if target_id not in sys.characters or target_id == character_id:
                raise CommandError("Destinataire introuvable.")
            held = user.inventory.get(item_id)
            if held is None or held.quantity < quantity or quantity < 1:
                raise CommandError(f"{user.name} n'a pas cet objet en quantité suffisante.")
            events: list[Event] = []
            if held.equipped and held.quantity == quantity:
                events.append(
                    ItemEquipped(character_id=character_id, item_id=item_id, equipped=False)
                )
            return [
                *events,
                ItemRemoved(character_id=character_id, item_id=item_id, quantity=quantity),
                ItemGiven(character_id=target_id, item_id=item_id, quantity=quantity),
            ]

        self.service.execute(game_id, decide)

    # --- Expérience ----------------------------------------------------------------

    def award_xp(self, game_id: str, character_id: str, amount: int, reason: str = "") -> None:
        if amount < 1:
            raise CommandError("L'expérience donnée doit être positive.")

        def decide(state: GameState, _: Roller) -> list[Event]:
            self._owned(state, character_id)
            return [XpGained(character_id=character_id, amount=amount, reason=reason)]

        self.service.execute(game_id, decide)

    def advance(self, game_id: str, character_id: str, kind: str, key: str) -> None:
        """Le joueur dépense son XP : un rang de compétence ou +5 à une caractéristique."""

        def decide(state: GameState, _: Roller) -> list[Event]:
            sys = system_state(state)
            c = self._owned(state, character_id)
            if sys.encounter is not None and not sys.encounter.over:
                raise CommandError("On progresse entre les combats, pas pendant.")
            event = advance_event(c, kind, key)
            if event is None:
                raise CommandError("Achat impossible : pas assez d'XP ou déjà au maximum.")
            return [event]

        self.service.execute(game_id, decide)
