"""Commandes du système 5e : chacune valide puis produit des événements.

Ce sont ces commandes que le MJ IA appellera plus tard comme outils.
"""

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.identity import Gender
from jdr.core.state import GameState
from jdr.rules.dnd5e.character import Character
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, distance
from jdr.rules.dnd5e.data import srd
from jdr.rules.dnd5e.events import (
    AbilityUsed,
    CharacterClaimed,
    CharacterCreated,
    CheckMade,
    Healed,
    ItemEquipped,
    ItemGiven,
    ItemRemoved,
    ItemUnequipped,
    ItemUsed,
    Rested,
)
from jdr.rules.dnd5e.features import (
    FEATURES,
    LAY_ON_HANDS_CHUNK,
    features_of,
    heal_cost,
    heal_dice,
    remaining,
    usable,
)
from jdr.rules.dnd5e.progression import toughness, xp_events
from jdr.rules.dnd5e.rules import (
    ABILITIES,
    POINT_BUY_BUDGET,
    POINT_BUY_COST,
    SKILLS,
    STANDARD_ARRAY,
    modifier,
)
from jdr.rules.dnd5e.state import system_state

Advantage = Literal["advantage", "disadvantage"] | None
# Compétence au choix donnée par l'espèce : Sens aiguisés (elfe), Polyvalent (humain).
SPECIES_SKILLS: dict[str, tuple[str, ...]] = {
    "elf": ("perception", "insight", "survival"),
    "human": tuple(SKILLS),
}
CharacterDecision = Callable[[Character, Roller], list[Event]]


class CharacterSpec(BaseModel):
    """Les choix d'un joueur à la création d'un personnage de niveau 1."""

    model_config = ConfigDict(frozen=True)

    character_id: str
    name: str
    gender: Gender | None = None
    class_id: str
    species_id: str
    background_id: str
    base_scores: dict[str, int]
    ability_bonus: dict[str, int]
    class_skills: list[str]
    species_skills: list[str] = []
    player_id: str | None = None


def validate_scores(scores: dict[str, int]) -> None:
    if sorted(scores) != sorted(ABILITIES):
        raise CommandError("Il faut une valeur pour chacune des six caractéristiques.")
    values = sorted(scores.values(), reverse=True)
    if tuple(values) == STANDARD_ARRAY:
        return
    if any(v not in POINT_BUY_COST for v in values):
        raise CommandError("Achat de points : chaque valeur doit être entre 8 et 15.")
    cost = sum(POINT_BUY_COST[v] for v in values)
    if cost > POINT_BUY_BUDGET:
        raise CommandError(f"Achat de points : {cost} points dépensés sur {POINT_BUY_BUDGET}.")


def validate_bonus(bonus: dict[str, int], options: list[str]) -> None:
    if any(a not in options for a in bonus):
        raise CommandError(f"L'historique ne permet d'augmenter que : {', '.join(options)}.")
    if sorted(bonus.values()) not in ([1, 2], [1, 1, 1]):
        raise CommandError("Bonus d'historique : +2 et +1, ou +1 à trois caractéristiques.")


def build_character_event(spec: CharacterSpec, state: GameState) -> CharacterCreated:
    data = srd()
    if spec.character_id in system_state(state).characters:
        raise CommandError("Ce personnage existe déjà.")
    if spec.player_id is not None and spec.player_id not in state.players:
        raise CommandError("Ce joueur n'est pas dans la partie.")
    cls = data.classes.get(spec.class_id)
    species = data.species.get(spec.species_id)
    background = data.backgrounds.get(spec.background_id)
    if cls is None or species is None or background is None:
        raise CommandError("Classe, espèce ou historique inconnu.")
    validate_scores(spec.base_scores)
    validate_bonus(spec.ability_bonus, background.ability_options)

    skills = list(spec.class_skills)
    if len(skills) != cls.skill_count or len(set(skills)) != len(skills):
        raise CommandError(f"Choisis {cls.skill_count} compétences de classe différentes.")
    if any(s not in cls.skill_choices for s in skills):
        raise CommandError("Compétence hors de la liste de la classe.")
    if set(skills) & set(background.skills):
        raise CommandError("Ces compétences sont déjà données par l'historique.")
    extra = spec.species_skills
    if len(extra) > 1 or any(s not in SPECIES_SKILLS.get(species.id, ()) for s in extra):
        raise CommandError("Cette espèce ne donne pas cette compétence.")
    if set(extra) & {*skills, *background.skills}:
        raise CommandError("La compétence d'espèce est déjà connue : choisis-en une autre.")

    con = spec.base_scores["con"] + spec.ability_bonus.get("con", 0)
    return CharacterCreated(
        character_id=spec.character_id,
        player_id=spec.player_id,
        name=spec.name,
        gender=spec.gender,
        class_id=cls.id,
        species_id=species.id,
        background_id=background.id,
        base_scores=spec.base_scores,
        ability_bonus=spec.ability_bonus,
        skills=sorted([*background.skills, *skills, *extra]),
        hp_max=max(1, cls.hit_die + modifier(con)) + toughness(species.id),
    )


def d20(advantage: Advantage) -> str:
    return {"advantage": "2d20kh1", "disadvantage": "2d20kl1"}.get(advantage or "", "1d20")


class Dnd5e:
    """Commandes 5e sur une partie, au-dessus du service de partie générique."""

    def __init__(self, service: GameService) -> None:
        self.service = service

    def character(self, game_id: str, character_id: str) -> Character:
        state = self.service.load(game_id)
        try:
            return system_state(state).characters[character_id]
        except KeyError as exc:
            raise CommandError("Personnage introuvable.") from exc

    def create_character(self, game_id: str, spec: CharacterSpec) -> Character:
        def decide(state: GameState, _: Roller) -> list[Event]:
            return [build_character_event(spec, state)]

        self.service.execute(game_id, decide)
        return self.character(game_id, spec.character_id)

    def _execute_on(self, game_id: str, character_id: str, decide: CharacterDecision) -> GameState:
        def wrapped(state: GameState, roller: Roller) -> list[Event]:
            character = system_state(state).characters.get(character_id)
            if character is None:
                raise CommandError("Personnage introuvable.")
            return decide(character, roller)

        return self.service.execute(game_id, wrapped)

    def claim(self, game_id: str, character_id: str, player_id: str) -> None:
        """Attribue un personnage libre à un joueur."""

        def decide(c: Character, _: Roller) -> list[Event]:
            if c.player_id not in (None, player_id):
                raise CommandError("Ce personnage est déjà pris.")
            return [CharacterClaimed(character_id=c.character_id, player_id=player_id)]

        state = self.service.load(game_id)
        if player_id not in state.players:
            raise CommandError("Ce joueur n'est pas dans la partie.")
        self._execute_on(game_id, character_id, decide)

    # --- Inventaire ------------------------------------------------------

    def give_item(self, game_id: str, character_id: str, item_id: str, quantity: int = 1) -> None:
        if srd().item(item_id) is None:
            raise CommandError(f"Objet inconnu : {item_id}.")
        if quantity < 1:
            raise CommandError("La quantité doit être positive.")

        def decide(c: Character, _: Roller) -> list[Event]:
            return [ItemGiven(character_id=c.character_id, item_id=item_id, quantity=quantity)]

        self._execute_on(game_id, character_id, decide)

    def remove_item(self, game_id: str, character_id: str, item_id: str, quantity: int = 1) -> None:
        def decide(c: Character, _: Roller) -> list[Event]:
            held = c.inventory.get(item_id)
            if held is None or held.quantity < quantity or quantity < 1:
                raise CommandError("Le personnage n'a pas cet objet en quantité suffisante.")
            events: list[Event] = []
            if held.equipped and held.quantity == quantity:
                events.append(ItemUnequipped(character_id=c.character_id, item_id=item_id))
            events.append(
                ItemRemoved(character_id=c.character_id, item_id=item_id, quantity=quantity)
            )
            return events

        self._execute_on(game_id, character_id, decide)

    def equip(self, game_id: str, character_id: str, item_id: str) -> None:
        data = srd()

        def decide(c: Character, _: Roller) -> list[Event]:
            held = c.inventory.get(item_id)
            if held is None:
                raise CommandError("Le personnage n'a pas cet objet.")
            if held.equipped:
                return []
            if item_id not in data.armor and item_id not in data.weapons:
                raise CommandError("Seules les armes et les armures s'équipent.")
            events: list[Event] = []
            armor = data.armor.get(item_id)
            if armor is not None:
                # Une seule armure et un seul bouclier à la fois : on retire l'ancien.
                is_shield = armor.category == "shield"
                for other in c.equipped_armor():
                    if (other.category == "shield") == is_shield:
                        events.append(ItemUnequipped(character_id=c.character_id, item_id=other.id))
            events.append(ItemEquipped(character_id=c.character_id, item_id=item_id))
            return events

        self._execute_on(game_id, character_id, decide)

    def unequip(self, game_id: str, character_id: str, item_id: str) -> None:
        def decide(c: Character, _: Roller) -> list[Event]:
            held = c.inventory.get(item_id)
            if held is None or not held.equipped:
                raise CommandError("Cet objet n'est pas équipé.")
            return [ItemUnequipped(character_id=c.character_id, item_id=item_id)]

        self._execute_on(game_id, character_id, decide)

    def use_item(
        self, game_id: str, character_id: str, item_id: str, target_id: str | None = None
    ) -> Healed:
        """Boire ou faire boire une potion. En combat : action bonus, cible au contact."""
        potion = srd().consumables.get(item_id)
        if potion is None:
            raise CommandError("Cet objet ne s'utilise pas ainsi.")
        target_id = target_id or character_id
        healed: list[Healed] = []

        def decide(state: GameState, roller: Roller) -> list[Event]:
            sys = system_state(state)
            user = sys.characters.get(character_id)
            target = sys.characters.get(target_id)
            if user is None or target is None:
                raise CommandError("Personnage introuvable.")
            if item_id not in user.inventory:
                raise CommandError(f"{user.name} n'a pas cet objet.")
            hp = target.hp
            enc = sys.encounter
            if enc is not None and not enc.over and character_id in enc.combatants:
                me = enc.combatants[character_id]
                if enc.active.combatant_id != character_id or not me.can_act:
                    raise CommandError("Ce n'est pas ton tour.")
                if me.bonus_used:
                    raise CommandError("Tu as déjà utilisé ton action bonus ce tour-ci.")
                other = enc.combatants.get(target_id)
                if other is not None:
                    if distance(me.pos, other.pos) > FEET_PER_CELL:
                        raise CommandError(f"{other.name} est trop loin : il faut être au contact.")
                    if other.dead:
                        raise CommandError(f"{other.name} est mort.")
                    hp = other.hp
            rolled = roller.roll(character_id, potion.dice, reason=item_id).total
            hp_after = min(target.hp_max, max(0, hp) + rolled)
            event = Healed(
                character_id=target_id,
                amount=hp_after - max(0, hp),
                hp_after=hp_after,
                by_id=character_id,
                source=item_id,
            )
            healed.append(event)
            used = ItemUsed(character_id=character_id, item_id=item_id, target_id=target_id)
            return [used, event]

        self.service.execute(game_id, decide)
        return healed[0]

    def award_xp(self, game_id: str, character_id: str, amount: int, reason: str = "") -> Character:
        """Récompense du MJ (quête, idée brillante, épreuve surmontée)."""
        if amount < 1:
            raise CommandError("L'expérience donnée doit être positive.")

        def decide(c: Character, _: Roller) -> list[Event]:
            return xp_events(c, amount, reason)

        self._execute_on(game_id, character_id, decide)
        return self.character(game_id, character_id)

    def use_feature(
        self, game_id: str, character_id: str, feature_id: str, target_id: str | None = None
    ) -> Healed:
        """Capacité de soin de classe : Second souffle, Imposition des mains, sorts de soin."""
        feature = FEATURES.get(feature_id)
        if feature is None:
            raise CommandError("Capacité inconnue.")
        target_id = target_id or character_id
        healed: list[Healed] = []

        def decide(state: GameState, roller: Roller) -> list[Event]:
            sys = system_state(state)
            user = sys.characters.get(character_id)
            target = sys.characters.get(target_id)
            if user is None or target is None:
                raise CommandError("Personnage introuvable.")
            if feature not in features_of(user):
                raise CommandError(f"{user.name} ne connaît pas cette capacité.")
            if feature.reach_feet == 0 and target_id != character_id:
                raise CommandError("Cette capacité ne soigne que toi.")
            if not usable(user, feature):
                raise CommandError(f"{feature.label} : plus d'utilisation avant un repos.")
            hp = target.hp
            enc = sys.encounter
            if enc is not None and not enc.over and character_id in enc.combatants:
                me = enc.combatants[character_id]
                if enc.active.combatant_id != character_id or not me.can_act:
                    raise CommandError("Ce n'est pas ton tour.")
                if feature.timing == "bonus" and me.bonus_used:
                    raise CommandError("Tu as déjà utilisé ton action bonus ce tour-ci.")
                if feature.timing == "action" and me.action_used:
                    raise CommandError("Tu as déjà utilisé ton action ce tour-ci.")
                other = enc.combatants.get(target_id)
                if other is not None:
                    if distance(me.pos, other.pos) > max(feature.reach_feet, 0):
                        raise CommandError(f"{other.name} est hors de portée.")
                    if other.dead:
                        raise CommandError(f"{other.name} est mort.")
                    hp = other.hp
            missing = target.hp_max - max(0, hp)
            dice = heal_dice(user, feature)
            cost = heal_cost(feature)
            if dice is None:  # Imposition des mains : on puise dans la réserve
                cost = min(remaining(user, feature.resource), LAY_ON_HANDS_CHUNK, max(1, missing))
                rolled = cost
            else:
                rolled = max(0, roller.roll(character_id, dice, reason=feature_id).total)
            hp_after = min(target.hp_max, max(0, hp) + rolled)
            event = Healed(
                character_id=target_id,
                amount=hp_after - max(0, hp),
                hp_after=hp_after,
                by_id=character_id,
                source=feature_id,
            )
            healed.append(event)
            used = AbilityUsed(
                character_id=character_id,
                feature_id=feature_id,
                target_id=target_id,
                resource=feature.resource,
                cost=cost,
                timing=feature.timing,
            )
            return [used, event]

        self.service.execute(game_id, decide)
        return healed[0]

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
            user = sys.characters.get(character_id)
            if user is None or target_id not in sys.characters or target_id == character_id:
                raise CommandError("Destinataire introuvable.")
            held = user.inventory.get(item_id)
            if held is None or held.quantity < quantity or quantity < 1:
                raise CommandError(f"{user.name} n'a pas cet objet en quantité suffisante.")
            events: list[Event] = []
            if held.equipped and held.quantity == quantity:
                events.append(ItemUnequipped(character_id=character_id, item_id=item_id))
            return [
                *events,
                ItemRemoved(character_id=character_id, item_id=item_id, quantity=quantity),
                ItemGiven(character_id=target_id, item_id=item_id, quantity=quantity),
            ]

        self.service.execute(game_id, decide)

    # --- Jets ------------------------------------------------------------

    def check(
        self,
        game_id: str,
        character_id: str,
        ability: str | None = None,
        skill: str | None = None,
        dc: int | None = None,
        advantage: Advantage = None,
    ) -> CheckMade:
        """Jet de caractéristique (`ability`) ou de compétence (`skill`)."""
        if skill is not None:
            if skill not in SKILLS:
                raise CommandError(f"Compétence inconnue : {skill}.")
            ability = ability or SKILLS[skill]
        if ability not in ABILITIES:
            raise CommandError("Caractéristique inconnue.")
        kind: Literal["ability", "skill"] = "skill" if skill else "ability"
        return self._roll_check(game_id, character_id, kind, ability, skill, dc, advantage)

    def saving_throw(
        self,
        game_id: str,
        character_id: str,
        ability: str,
        dc: int | None = None,
        advantage: Advantage = None,
    ) -> CheckMade:
        if ability not in ABILITIES:
            raise CommandError("Caractéristique inconnue.")
        return self._roll_check(game_id, character_id, "save", ability, None, dc, advantage)

    def _roll_check(
        self,
        game_id: str,
        character_id: str,
        kind: Literal["ability", "skill", "save"],
        ability: str,
        skill: str | None,
        dc: int | None,
        advantage: Advantage,
    ) -> CheckMade:
        result: list[CheckMade] = []

        def decide(c: Character, roller: Roller) -> list[Event]:
            if kind == "save":
                bonus = c.save_bonus(ability)
            elif skill is not None:
                bonus = c.skill_bonus(skill) - c.mod(SKILLS[skill]) + c.mod(ability)
            else:
                bonus = c.mod(ability)
            label = skill or ability
            rolled = roller.roll(c.character_id, d20(advantage), reason=f"{kind}:{label}")
            natural = rolled.total
            total = natural + bonus
            event = CheckMade(
                character_id=c.character_id,
                kind=kind,
                ability=ability,
                skill=skill,
                bonus=bonus,
                total=total,
                dc=dc,
                success=None if dc is None else total >= dc,
                natural=natural,
            )
            result.append(event)
            return [event]

        self._execute_on(game_id, character_id, decide)
        return result[0]
