"""Règles du combat, appliquées sur un brouillon de commande.

Toutes ces fonctions lisent `draft.state`, lancent les dés avec `draft.roll`
et émettent des événements avec `draft.emit`. Elles ne décident jamais à la
place d'un joueur : c'est le rôle des commandes et de l'IA des monstres.
"""

import re
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from jdr.core.draft import Draft
from jdr.core.game import CommandError
from jdr.core.grid import footprint, rect_gap
from jdr.rules.dnd5e.combat.events import (
    AttackMade,
    ConditionChanged,
    DamageDealt,
    DeathSaveMade,
    EncounterEnded,
    Moved,
    PressureChanged,
    ReactionUsed,
    TurnStarted,
    WeaponJammed,
)
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, Cell, Combatant, Encounter
from jdr.rules.dnd5e.combat.reducers import encounter
from jdr.rules.dnd5e.data import srd
from jdr.rules.dnd5e.events import ItemRemoved
from jdr.rules.dnd5e.features import CANTRIPS
from jdr.rules.dnd5e.progression import xp_events
from jdr.rules.dnd5e.rules import modifier
from jdr.rules.dnd5e.state import system_state

GoalTest = Callable[[Cell], bool]
MonsterTurn = Callable[[Draft, str], None]

NEIGHBOURS = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx, dy) != (0, 0)]


@dataclass(frozen=True)
class AttackProfile:
    weapon: str
    name: str
    kind: Literal["melee", "ranged"]
    to_hit: int
    dice: str
    damage_bonus: int
    damage_type: str | None
    reach: int = 5
    normal_range: int | None = None
    long_range: int | None = None
    ammo: str | None = None  # munition consommée à chaque tir
    misfire: bool = False  # s'enraye sur un 1 naturel


def _split_damage(expression: str) -> tuple[str, int]:
    """`1d6 + 2` -> (`1d6`, 2)."""
    expr = expression.replace(" ", "")
    m = re.fullmatch(r"(\d*d\d+)([+-]\d+)?", expr)
    if m is None:
        return ("0", int(expr)) if expr.lstrip("-").isdigit() else ("1d4", 0)
    return m.group(1), int(m.group(2) or 0)


def attack_profiles(state_enc: Encounter, c: Combatant, char_state: object) -> list[AttackProfile]:
    """Les attaques possibles d'un combattant, de la plus naturelle à la moins."""
    data = srd()
    if c.kind == "monster":
        out = []
        for a in data.monsters[c.ref].actions:
            if a.attack not in ("melee", "ranged") or a.to_hit is None or a.damage is None:
                continue
            dice, bonus = _split_damage(a.damage)
            out.append(
                AttackProfile(
                    weapon=a.id,
                    name=a.name,
                    kind="ranged" if a.attack == "ranged" else "melee",
                    to_hit=a.to_hit,
                    dice=dice,
                    damage_bonus=bonus,
                    damage_type=a.damage_type,
                    reach=a.reach or 5,
                    normal_range=a.normal_range,
                    long_range=a.long_range or a.normal_range,
                )
            )
        return out
    characters = getattr(char_state, "characters", {})
    pc = characters[c.ref]
    cls = data.classes[pc.class_id]
    out = []
    if (cantrip := CANTRIPS.get(pc.class_id)) is not None and cls.spellcasting_ability:
        feet = cantrip.reach_feet
        out.append(
            AttackProfile(
                weapon=cantrip.spell_id,
                name=data.spells[cantrip.spell_id].name,
                kind="ranged",
                to_hit=pc.mod(cls.spellcasting_ability) + pc.proficiency,
                dice=cantrip.dice(pc.level),
                damage_bonus=0,
                damage_type=cantrip.damage_type,
                normal_range=feet,
                long_range=feet,
            )
        )
    for item in pc.inventory.values():
        w = data.weapons.get(item.item_id)
        if w is None or not item.equipped or w.damage is None or w.id in c.jammed:
            continue
        if w.ammo is not None and not _has(pc, w.ammo):
            continue
        if w.kind == "ranged":
            ability = "dex"
        elif "finesse" in w.properties or (pc.class_id == "monk" and w.category == "simple"):
            ability = "dex" if pc.mod("dex") > pc.mod("str") else "str"
        else:
            ability = "str"
        mod = pc.mod(ability)
        prof = pc.proficiency if w.category in cls.weapons else 0
        dice, bonus = _split_damage(w.damage)
        reach = 10 if "reach" in w.properties else 5
        out.append(
            AttackProfile(
                weapon=w.id,
                name=w.name,
                kind="ranged" if w.kind == "ranged" else "melee",
                to_hit=mod + prof,
                dice=dice,
                damage_bonus=bonus + mod,
                damage_type=w.damage_type,
                reach=reach,
                normal_range=w.normal_range,
                long_range=w.long_range,
                ammo=w.ammo,
                misfire=w.misfire,
            )
        )
    mod = max(pc.mod("str"), pc.mod("dex")) if pc.class_id == "monk" else pc.mod("str")
    out.append(
        AttackProfile(
            "unarmed", "Unarmed Strike", "melee", mod + pc.proficiency, "0", 1 + mod, "bludgeoning"
        )
    )
    return out


def _has(pc: object, item_id: str) -> bool:
    item = getattr(pc, "inventory", {}).get(item_id)
    return item is not None and item.quantity > 0


def profiles(draft: Draft, c: Combatant) -> list[AttackProfile]:
    return attack_profiles(encounter(draft.state), c, system_state(draft.state))


def in_reach(attacker: Combatant, target: Combatant, p: AttackProfile) -> bool:
    d = attacker.feet_to(target)
    if p.kind == "melee":
        thrown = p.long_range is not None
        return d <= p.reach or (thrown and d <= p.long_range)  # type: ignore[operator]
    return p.long_range is not None and d <= p.long_range


def check_end(draft: Draft) -> bool:
    enc = encounter(draft.state)
    if enc.over:
        return True
    for team, other in (("party", "enemies"), ("enemies", "party")):
        if not any(c.team == other and not c.down for c in enc.combatants.values()):
            draft.emit(EncounterEnded(winner=team))  # type: ignore[arg-type]
            if team == "party":
                share_xp(draft, enc)
            return True
    return False


def share_xp(draft: Draft, enc: Encounter) -> None:
    """Victoire : l'XP des monstres vaincus est partagée entre les survivants."""
    data = srd()
    total = sum(
        data.monsters[c.ref].xp or 0
        for c in enc.combatants.values()
        if c.kind == "monster" and c.down and c.ref in data.monsters
    )
    sys = system_state(draft.state)
    survivors = [
        sys.characters[c.ref]
        for c in enc.combatants.values()
        if c.kind == "pc" and not c.dead and c.ref in sys.characters
    ]
    if not total or not survivors:
        return
    for c in survivors:
        for event in xp_events(c, total // len(survivors), "victoire"):
            draft.emit(event)


def _apply_damage(
    draft: Draft, target_id: str, amount: int, damage_type: str | None, critical: bool = False
) -> None:
    t = encounter(draft.state).combatants[target_id]
    if t.dead:
        return
    if t.hp <= 0:
        # Dégâts sur un personnage à 0 PV : échec(s) au jet de sauvegarde contre la mort.
        failures = t.death_failures + (2 if critical else 1)
        draft.emit(
            DeathSaveMade(
                combatant_id=t.combatant_id,
                natural=0,
                successes=t.death_successes,
                failures=min(failures, 3),
            )
        )
        if failures >= 3:
            draft.emit(
                ConditionChanged(combatant_id=t.combatant_id, condition="dead", present=True)
            )
        return
    hp_after = max(0, t.hp - amount)
    draft.emit(
        DamageDealt(
            target_id=t.combatant_id, amount=amount, damage_type=damage_type, hp_after=hp_after
        )
    )
    if hp_after > 0:
        return
    if t.kind == "monster" or amount - t.hp >= t.hp_max:
        draft.emit(ConditionChanged(combatant_id=t.combatant_id, condition="dead", present=True))
    else:
        draft.emit(
            ConditionChanged(combatant_id=t.combatant_id, condition="unconscious", present=True)
        )


def apply_damage(
    draft: Draft, target_id: str, amount: int, damage_type: str | None, critical: bool = False
) -> None:
    """Inflige des dégâts, gère inconscience, mort et fin de rencontre."""
    _apply_damage(draft, target_id, amount, damage_type, critical)
    check_end(draft)


def resolve_attack(
    draft: Draft, attacker_id: str, target_id: str, p: AttackProfile, opportunity: bool = False
) -> AttackMade:
    enc = encounter(draft.state)
    a, t = enc.combatants[attacker_id], enc.combatants[target_id]
    d = a.feet_to(t)
    adv, dis = False, False
    ranged = p.kind == "ranged" or d > p.reach
    if ranged:
        if p.normal_range is not None and d > p.normal_range:
            dis = True
        if any(a.feet_to(e) <= FEET_PER_CELL for e in enc.enemies_of(a)):
            dis = True
    if "dodging" in t.conditions:
        dis = True
    if "unconscious" in t.conditions:
        adv = True
    expr = "1d20" if adv == dis else ("2d20kh1" if adv else "2d20kl1")
    if p.ammo is not None and a.kind == "pc":
        draft.emit(ItemRemoved(character_id=a.ref, item_id=p.ammo))
    natural = draft.roll(attacker_id, expr, reason=f"attaque:{p.weapon}").total
    total = natural + p.to_hit
    critical = natural == 20 or (
        natural != 1
        and total >= t.ac + t.shield
        and "unconscious" in t.conditions
        and d <= FEET_PER_CELL
    )
    ac = t.ac + t.shield
    hit = natural != 1 and (natural == 20 or total >= ac)
    made = AttackMade(
        attacker_id=attacker_id,
        target_id=target_id,
        weapon=p.weapon,
        natural=natural,
        bonus=p.to_hit,
        total=total,
        target_ac=ac,
        hit=hit,
        critical=critical,
        opportunity=opportunity,
    )
    draft.emit(made)
    if natural == 1 and a.pressure > 0:
        draft.emit(PressureChanged(combatant_id=attacker_id, pressure=0, reason="overheat"))
    if natural == 1 and p.misfire:
        draft.emit(WeaponJammed(combatant_id=attacker_id, weapon=p.weapon))
    if hit:
        dice = p.dice
        if critical and dice != "0":
            count, sides = dice.split("d")
            dice = f"{2 * int(count or 1)}d{sides}"
        rolled = 0 if dice == "0" else draft.roll(attacker_id, dice, reason="dégâts").total
        # Une armure à vapeur sous pression appuie les coups au corps à corps.
        steam = a.boost if a.pressure > 0 and p.kind == "melee" else 0
        damage = max(0, rolled + p.damage_bonus + steam)
        apply_damage(draft, target_id, damage, p.damage_type, critical)
        check_end(draft)
    return made


def best_melee(draft: Draft, c: Combatant) -> AttackProfile | None:
    return next((p for p in profiles(draft, c) if p.kind == "melee"), None)


def move(draft: Draft, mover_id: str, path: list[Cell]) -> None:
    """Déplace case par case ; quitter l'allonge d'un ennemi provoque son attaque d'opportunité."""
    pending: list[Cell] = []
    for step in path:
        enc = encounter(draft.state)
        m = enc.combatants[mover_id]
        here = pending[-1] if pending else m.pos
        if max(abs(step[0] - here[0]), abs(step[1] - here[1])) != 1:
            raise CommandError("Le chemin doit avancer d'une case à la fois.")
        for cell in footprint(step, m.size):
            if not enc.inside(cell) or cell in enc.walls:
                raise CommandError("Case infranchissable.")
            occupant = enc.at(cell)
            if occupant is not None and occupant.team != m.team and not occupant.down:
                raise CommandError("Impossible de traverser la case d'un ennemi.")
        cost = (len(pending) + 1) * FEET_PER_CELL
        if cost > m.movement_left:
            raise CommandError("Pas assez de mouvement.")
        if "disengaged" not in m.conditions:
            for e in enc.enemies_of(m):
                p = best_melee(draft, e) if not e.reaction_used else None
                before = rect_gap(e.pos, e.size, here, m.size) * FEET_PER_CELL
                after = rect_gap(e.pos, e.size, step, m.size) * FEET_PER_CELL
                if p and before <= p.reach < after:
                    if pending:
                        draft.emit(
                            Moved(
                                combatant_id=mover_id,
                                path=pending,
                                cost=len(pending) * FEET_PER_CELL,
                            )
                        )
                        pending = []
                    draft.emit(ReactionUsed(combatant_id=e.combatant_id))
                    resolve_attack(draft, e.combatant_id, mover_id, p, opportunity=True)
                    if encounter(draft.state).combatants[mover_id].down:
                        return
        pending.append(step)
    if pending and not free_at(encounter(draft.state), mover_id, pending[-1]):
        raise CommandError("Impossible de finir son déplacement sur une case occupée.")
    if pending:
        draft.emit(Moved(combatant_id=mover_id, path=pending, cost=len(pending) * FEET_PER_CELL))


def free_at(enc: Encounter, mover_id: str, anchor: Cell) -> bool:
    """Le combattant peut-il s'arrêter là (aucune de ses cases prise par un autre debout) ?"""
    size = enc.combatants[mover_id].size
    for cell in footprint(anchor, size):
        o = enc.at(cell)
        if o is not None and o.combatant_id != mover_id and not o.down:
            return False
    return True


def _passable(enc: Encounter, mover: Combatant, anchor: Cell) -> bool:
    """Le combattant peut-il passer par là (ni mur, ni ennemi debout sous lui) ?"""
    for cell in footprint(anchor, mover.size):
        if not enc.inside(cell) or cell in enc.walls:
            return False
        o = enc.at(cell)
        if o is not None and o.team != mover.team and not o.down:
            return False
    return True


def find_path(enc: Encounter, mover: Combatant, goal_ok: GoalTest) -> list[Cell] | None:
    """Plus court chemin (8 directions) vers une case libre qui satisfait `goal_ok`."""
    start = mover.pos
    prev: dict[Cell, Cell | None] = {start: None}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        if goal_ok(cell) and free_at(enc, mover.combatant_id, cell):
            path = []
            while prev[cell] is not None:
                path.append(cell)
                cell = prev[cell]  # type: ignore[assignment]
            return path[::-1]
        for dx, dy in NEIGHBOURS:
            nxt = (cell[0] + dx, cell[1] + dy)
            if nxt in prev or not _passable(enc, mover, nxt):
                continue
            prev[nxt] = cell
            queue.append(nxt)
    return None


def reachable(enc: Encounter, mover: Combatant) -> list[Cell]:
    """Cases libres où `mover` peut finir son déplacement avec le mouvement qui lui reste."""
    steps = mover.movement_left // FEET_PER_CELL
    seen: dict[Cell, int] = {mover.pos: 0}
    queue = deque([mover.pos])
    while queue:
        cell = queue.popleft()
        if seen[cell] >= steps:
            continue
        for dx, dy in NEIGHBOURS:
            nxt = (cell[0] + dx, cell[1] + dy)
            if nxt in seen or not _passable(enc, mover, nxt):
                continue
            seen[nxt] = seen[cell] + 1
            queue.append(nxt)
    return sorted(c for c in seen if c != mover.pos and free_at(enc, mover.combatant_id, c))


def death_save(draft: Draft, c: Combatant) -> None:
    natural = draft.roll(c.combatant_id, "1d20", reason="sauvegarde contre la mort").total
    if natural == 20:
        draft.emit(DeathSaveMade(combatant_id=c.combatant_id, natural=20, successes=0, failures=0))
        draft.emit(
            DamageDealt(target_id=c.combatant_id, amount=-1, damage_type="healing", hp_after=1)
        )
        draft.emit(
            ConditionChanged(combatant_id=c.combatant_id, condition="unconscious", present=False)
        )
        return
    successes = c.death_successes + (1 if natural >= 10 else 0)
    failures = c.death_failures + (2 if natural == 1 else 1 if natural < 10 else 0)
    draft.emit(
        DeathSaveMade(
            combatant_id=c.combatant_id,
            natural=natural,
            successes=min(successes, 3),
            failures=min(failures, 3),
        )
    )
    if failures >= 3:
        draft.emit(ConditionChanged(combatant_id=c.combatant_id, condition="dead", present=True))
    elif successes >= 3:
        draft.emit(ConditionChanged(combatant_id=c.combatant_id, condition="stable", present=True))


def start_turn(draft: Draft, combatant_id: str, round_: int) -> None:
    c = encounter(draft.state).combatants[combatant_id]
    if c.pressure > 0 and c.can_act:
        # L'armure à vapeur perd un round de pression (avant de compter le mouvement).
        draft.emit(PressureChanged(combatant_id=combatant_id, pressure=c.pressure - 1))
    draft.emit(TurnStarted(combatant_id=combatant_id, round=round_))
    c = encounter(draft.state).combatants[combatant_id]
    if c.kind == "pc" and not c.dead and c.hp <= 0 and "stable" not in c.conditions:
        death_save(draft, c)


def needs_input(c: Combatant) -> bool:
    """Le tour de ce combattant attend-il un joueur ?"""
    return c.kind == "pc" and c.can_act


def stuck(enc: Encounter) -> bool:
    """Le personnage dont c'est le tour est tombé : personne ne peut plus finir ce tour."""
    return not enc.over and enc.active.kind == "pc" and not enc.active.can_act


def advance(draft: Draft, monster_turn: MonsterTurn) -> None:
    """Passe au combattant suivant ; joue les tours automatiques jusqu'au prochain joueur.

    Les morts sont sautés sans événement.
    """
    enc = encounter(draft.state)
    turn, round_ = enc.turn, enc.round
    for _ in range(1000):
        if check_end(draft):
            return
        enc = encounter(draft.state)
        turn += 1
        if turn >= len(enc.order):
            turn, round_ = 0, round_ + 1
        cid = enc.order[turn]
        if enc.combatants[cid].dead:
            continue
        start_turn(draft, cid, round_)
        c = encounter(draft.state).combatants[cid]
        if needs_input(c) or check_end(draft):
            return
        if c.kind == "monster" and c.can_act:
            monster_turn(draft, cid)
    raise RuntimeError("Combat sans fin")


def initiative_bonus(c: Combatant, char_state: object) -> int:
    data = srd()
    if c.kind == "monster":
        m = data.monsters[c.ref]
        return m.initiative if m.initiative is not None else modifier(m.abilities["dex"])
    return getattr(char_state, "characters", {})[c.ref].mod("dex")  # type: ignore[no-any-return]
