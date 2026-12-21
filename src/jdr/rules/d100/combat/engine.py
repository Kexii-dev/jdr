"""Règles du combat d100.

Un tour : se déplacer (jusqu'à sa vitesse) et une action : attaquer, viser
(+10 à la prochaine attaque), se défendre (+20 en défense jusqu'à son tour)
ou courir (un second déplacement). Une attaque réussie peut être parée ou
esquivée une fois par round : test opposé. Le coup touche une zone (chiffres
du dé inversés) ; l'armure de la zone et l'endurance absorbent les dégâts.
À zéro blessure, une créature meurt ; un personnage s'effondre avec une
séquelle, qui peut être fatale.
"""

from collections import deque
from collections.abc import Callable
from typing import Literal

from jdr.core.draft import Draft
from jdr.core.game import CommandError
from jdr.core.grid import Cell, footprint, rect_gap
from jdr.core.state import GameState
from jdr.i18n import t
from jdr.rules.d100.combat.events import (
    AttackResolved,
    EncounterEnded,
    FighterDown,
    Moved,
    PressureChanged,
    StanceTaken,
    TurnStarted,
)
from jdr.rules.d100.combat.model import Encounter, Fighter, Injury, Severity, cells_between
from jdr.rules.d100.combat.reducers import encounter
from jdr.rules.d100.data import Location, Weapon, catalog
from jdr.rules.d100.events import ItemRemoved, ReprieveSpent, XpGained
from jdr.rules.d100.rules import Outcome, clamp, opposed, resolve
from jdr.rules.d100.state import system_state

NEIGHBOURS = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx, dy) != (0, 0)]
AIM_BONUS = 10
DEFEND_BONUS = 20
SHOOT_IN_MELEE = -20
DODGE_MISSILE = -20
PARRY_BONUS = 10
SPREAD_BONUS = 20  # tromblon : la gerbe de plombs pardonne

FighterTurn = Callable[[Draft, str], None]


# --- Localisation et séquelles -------------------------------------------------


def hit_location(roll: int) -> Location:
    """Zone touchée : les chiffres du dé d'attaque, inversés.

    01-15 tête, 16-35 bras, 36-80 torse, 81-00 jambes.
    """
    flipped = (roll % 10) * 10 + (roll // 10) % 10
    flipped = flipped or 100
    if flipped <= 15:
        return "head"
    if flipped <= 35:
        return "arms"
    if flipped <= 80:
        return "torso"
    return "legs"


def severity(score: int) -> Severity:
    if score <= 50:
        return "light"
    if score <= 90:
        return "grave"
    return "fatal"


def injury(location: Location, sev: Severity) -> Injury:
    return Injury(location=location, severity=sev, name=t(f"d100.injuries.{location}.{sev}"))


# --- Grille --------------------------------------------------------------------


def _passable(enc: Encounter, mover: Fighter, cell: Cell) -> bool:
    """`mover` peut-il passer avec sa case en haut à gauche sur `cell` ?"""
    for c in footprint(cell, mover.size):
        if not enc.inside(c) or c in enc.walls:
            return False
        o = enc.at(c)
        foe = o is not None and o.fighter_id != mover.fighter_id and o.team != mover.team
        if foe and o is not None and o.can_act:
            return False
    return True


def _free(enc: Encounter, mover: Fighter, cell: Cell) -> bool:
    """`mover` peut-il s'arrêter là (aucune de ses cases prise par un autre) ?"""
    for c in footprint(cell, mover.size):
        o = enc.at(c)
        if o is not None and o.fighter_id != mover.fighter_id:
            return False
    return True


def reachable(enc: Encounter, mover: Fighter) -> list[Cell]:
    """Cases libres où `mover` peut finir son déplacement."""
    steps = mover.moves_left
    seen: dict[Cell, int] = {mover.pos: 0}
    queue = deque([mover.pos])
    while queue:
        cell = queue.popleft()
        if seen[cell] >= steps:
            continue
        for dx, dy in NEIGHBOURS:
            nxt = (cell[0] + dx, cell[1] + dy)
            if nxt not in seen and _passable(enc, mover, nxt):
                seen[nxt] = seen[cell] + 1
                queue.append(nxt)
    return sorted(c for c in seen if c != mover.pos and _free(enc, mover, c))


def find_path(enc: Encounter, mover: Fighter, goal: Callable[[Cell], bool]) -> list[Cell] | None:
    """Plus court chemin vers une case libre qui satisfait `goal`."""
    prev: dict[Cell, Cell | None] = {mover.pos: None}
    queue = deque([mover.pos])
    while queue:
        cell = queue.popleft()
        if goal(cell) and _free(enc, mover, cell):
            path: list[Cell] = []
            step: Cell | None = cell
            while step is not None and prev[step] is not None:
                path.append(step)
                step = prev[step]
            return path[::-1]
        for dx, dy in NEIGHBOURS:
            nxt = (cell[0] + dx, cell[1] + dy)
            if nxt not in prev and _passable(enc, mover, nxt):
                prev[nxt] = cell
                queue.append(nxt)
    return None


def move(draft: Draft, fighter_id: str, path: list[Cell]) -> None:
    enc = encounter(draft.state)
    f = enc.fighters[fighter_id]
    if not path:
        return
    if len(path) > f.moves_left:
        raise CommandError("Pas assez de mouvement.")
    here = f.pos
    for step in path:
        if cells_between(here, step) != 1 or not _passable(enc, f, step):
            raise CommandError("Case infranchissable.")
        here = step
    if not _free(enc, f, path[-1]):
        raise CommandError("Impossible de finir son déplacement sur une case occupée.")
    draft.emit(Moved(fighter_id=fighter_id, path=path))


# --- Attaque -------------------------------------------------------------------


def weapon_of(f: Fighter) -> Weapon:
    return catalog().weapons[f.weapon]


def in_reach(attacker: Fighter, target: Fighter) -> bool:
    return attacker.gap(target) <= weapon_of(attacker).reach


def targets(enc: Encounter, f: Fighter) -> list[Fighter]:
    return [o for o in enc.fighters.values() if o.team != f.team and not o.dead and in_reach(f, o)]


def _roll(draft: Draft, who: str, reason: str) -> int:
    return draft.roll(who, "1d100", reason=reason).total


def _defence(
    draft: Draft, enc: Encounter, attacker: Fighter, target: Fighter, attack: Outcome
) -> tuple[Literal["dodge", "parry", "none"], Outcome | None]:
    """La cible pare ou esquive (une fois par round), si elle le peut."""
    if not target.can_act or (target.defended and not target.defending):
        return "none", None
    ranged = weapon_of(attacker).skill == "ranged"
    bonus = DEFEND_BONUS if target.defending else 0
    dodge = target.dodge + (DODGE_MISSILE if ranged else 0) + bonus
    options: list[tuple[Literal["dodge", "parry"], int]] = [("dodge", dodge)]
    if not ranged and weapon_of(target).skill == "melee":
        parry = target.melee + (PARRY_BONUS if "parry" in weapon_of(target).qualities else 0)
        options.append(("parry", parry + bonus))
    kind, value = max(options, key=lambda o: o[1])
    if value <= 0:
        return "none", None
    return kind, resolve(_roll(draft, target.fighter_id, kind), value)


def attack(draft: Draft, attacker_id: str, target_id: str) -> None:
    enc = encounter(draft.state)
    a, d = enc.fighters[attacker_id], enc.fighters.get(target_id)
    if d is None or d.dead or d.team == a.team:
        raise CommandError("Cible invalide.")
    if a.action_used:
        raise CommandError("Action déjà utilisée ce tour.")
    if not in_reach(a, d):
        raise CommandError(f"{d.name} est hors de portée.")
    w = weapon_of(a)
    if a.weapon in a.jammed:
        raise CommandError("Ton arme est enrayée : désenraye-la d'abord.")
    if a.weapon in a.unloaded:
        raise CommandError("Ton arme est vide : recharge-la d'abord.")
    _spend_ammo(draft, a, w)
    value = a.ranged if w.skill == "ranged" else a.melee
    if a.aiming:
        value += AIM_BONUS
    if "spread" in w.qualities:
        value += SPREAD_BONUS
    if w.skill == "ranged" and any(a.gap(o) == 1 for o in enc.foes_of(a)):
        value += SHOOT_IN_MELEE
    value = clamp(value)
    out = resolve(_roll(draft, attacker_id, f"attaque ({a.weapon})"), value)
    missed = AttackResolved(
        attacker_id=attacker_id,
        target_id=target_id,
        weapon=a.weapon,
        roll=out.roll,
        target_value=out.target,
        success=out.success,
        margin=out.margin,
        hit=False,
        jammed=out.fiasco and "misfire" in w.qualities,
    )
    if out.fiasco and a.pressure > 0:
        # Un fiasco fait aussi lâcher la soupape d'une armure à vapeur.
        draft.emit(PressureChanged(fighter_id=attacker_id, pressure=0, reason="overheat"))
    if not out.success:
        draft.emit(missed)
        return
    kind, parried = _defence(draft, enc, a, d, out)
    if parried is not None:
        missed = missed.model_copy(
            update={
                "defence": kind,
                "defence_roll": parried.roll,
                "defence_value": parried.target,
                "defence_success": parried.success,
            }
        )
        if opposed(out, parried) != "a":
            draft.emit(missed)
            return
    location = hit_location(out.roll)
    strength = a.might if w.skill == "melee" else 0
    armor = d.armor.get(location, 0)
    if "penetrating" in w.qualities:
        armor //= 2
    soak = armor + d.shield + d.toughness
    damage = max(0, w.damage + strength + out.margin - soak)
    after = d.wounds - damage
    draft.emit(
        missed.model_copy(
            update={"hit": True, "location": location, "damage": damage, "wounds_after": after}
        )
    )
    if after <= 0 and damage > 0:
        collapse(draft, d, location, after)


def steam_tick(draft: Draft, fid: str) -> None:
    """Début de tour : l'armure à vapeur perd un round de pression."""
    f = encounter(draft.state).fighters[fid]
    if f.pressure > 0 and f.can_act:
        draft.emit(PressureChanged(fighter_id=fid, pressure=f.pressure - 1))


def ammo_left(state: GameState, f: Fighter) -> int | None:
    """Munitions d'un personnage pour son arme à feu ; None si l'arme n'en use pas."""
    w = weapon_of(f)
    if f.kind != "pc" or "firearm" not in w.qualities or w.ammo is None:
        return None
    c = system_state(state).characters.get(f.ref)
    item = c.inventory.get(w.ammo) if c else None
    return item.quantity if item else 0


def _spend_ammo(draft: Draft, f: Fighter, w: Weapon) -> None:
    left = ammo_left(draft.state, f)
    if left is None:
        return
    if left <= 0:
        raise CommandError("Plus de munitions pour cette arme.")
    assert w.ammo is not None
    draft.emit(ItemRemoved(character_id=f.ref, item_id=w.ammo))


def collapse(draft: Draft, f: Fighter, location: Location, after: int) -> None:
    if f.kind == "creature":
        draft.emit(FighterDown(fighter_id=f.fighter_id, dead=True))
        return
    score = _roll(draft, f.fighter_id, "séquelle") + 10 * -after
    sev = severity(score)
    pc = system_state(draft.state).characters.get(f.ref)
    if sev == "fatal" and pc is not None and pc.reprieve > 0:
        # Un point de sursis arrache le personnage à la mort : la séquelle reste grave.
        draft.emit(ReprieveSpent(character_id=pc.character_id, reason="death"))
        sev = "grave"
    draft.emit(
        FighterDown(fighter_id=f.fighter_id, dead=sev == "fatal", injury=injury(location, sev))
    )


# --- Tours ---------------------------------------------------------------------


def check_end(draft: Draft) -> bool:
    enc = encounter(draft.state)
    if enc.over:
        return True
    for team, other in (("party", "enemies"), ("enemies", "party")):
        if not any(f.can_act for f in enc.fighters.values() if f.team == team):
            draft.emit(EncounterEnded(winner=other))  # type: ignore[arg-type]
            if other == "party":
                _reward(draft, enc)
            return True
    return False


def _reward(draft: Draft, enc: Encounter) -> None:
    """Victoire : chaque survivant gagne l'XP des créatures abattues."""
    creatures = catalog().creatures
    total = sum(
        creatures[f.ref].xp
        for f in enc.fighters.values()
        if f.kind == "creature" and (f.down or f.dead) and f.ref in creatures
    )
    if not total:
        return
    characters = system_state(draft.state).characters
    for f in enc.fighters.values():
        if f.kind == "pc" and not f.dead and f.ref in characters:
            draft.emit(XpGained(character_id=f.ref, amount=total, reason="victoire"))


def advance(draft: Draft, creature_turn: FighterTurn) -> None:
    """Passe au combattant suivant ; joue les créatures jusqu'au prochain joueur."""
    for _ in range(1000):
        if check_end(draft):
            return
        enc = encounter(draft.state)
        turn, round_ = enc.turn + 1, enc.round
        if turn >= len(enc.order):
            turn, round_ = 0, round_ + 1
        fid = enc.order[turn]
        draft.emit(TurnStarted(fighter_id=fid, round=round_, turn=turn))
        steam_tick(draft, fid)
        f = encounter(draft.state).fighters[fid]
        if not f.can_act:
            continue
        if f.kind == "pc":
            return
        creature_turn(draft, fid)
    raise RuntimeError("Combat sans fin")


def creature_turn(draft: Draft, fid: str) -> None:
    """Une créature fonce sur l'ennemi debout le plus proche et frappe."""
    enc = encounter(draft.state)
    me = enc.fighters[fid]
    foes = sorted(enc.foes_of(me), key=lambda o: me.gap(o))
    if not foes:
        return
    if not me.ready:
        draft.emit(StanceTaken(fighter_id=fid, stance="reload"))
        return
    if not any(in_reach(me, o) for o in foes):
        reach = weapon_of(me).reach
        path = find_path(
            enc, me, lambda c: any(rect_gap(c, me.size, o.pos, o.size) <= reach for o in foes)
        )
        path = (path or [])[: me.moves_left]
        while path and not _free(enc, me, path[-1]):
            path.pop()  # on ne s'arrête pas sur un allié
        if path:
            move(draft, fid, path)
    enc = encounter(draft.state)
    me = enc.fighters[fid]
    in_range = [o for o in enc.foes_of(me) if in_reach(me, o)]
    if in_range:
        weakest = min(in_range, key=lambda o: o.wounds)
        attack(draft, fid, weakest.fighter_id)
