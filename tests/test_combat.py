import pytest

from jdr.core.draft import Draft
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.store import EventStore, InMemoryEventStore
from jdr.rules.dnd5e import CharacterSpec, Dnd5e
from jdr.rules.dnd5e.combat import Combat, CombatantSpec, MapSpec
from jdr.rules.dnd5e.combat.engine import apply_damage, find_path
from jdr.rules.dnd5e.combat.events import AttackMade, DeathSaveMade, EncounterEnded
from jdr.rules.dnd5e.combat.model import distance
from jdr.rules.dnd5e.views import inventory_view

ARIA = CharacterSpec(
    character_id="aria",
    player_id=None,
    name="Aria",
    class_id="fighter",
    species_id="human",
    background_id="soldier",
    base_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
    ability_bonus={"str": 2, "con": 1},
    class_skills=["perception", "survival"],
)
CARTE = MapSpec(width=10, height=6, walls=[(4, 0), (4, 1), (4, 2), (4, 3)])


def partie(store: EventStore | None = None, seed: int = 1) -> tuple[Combat, Dnd5e, str]:
    service = GameService(store or InMemoryEventStore())
    gid = service.create_game("Test", seed=seed).game_id
    rules = Dnd5e(service)
    rules.create_character(gid, ARIA)
    for item in ("chain-mail", "longsword", "shield"):
        rules.give_item(gid, "aria", item)
        rules.equip(gid, "aria", item)
    return Combat(service), rules, gid


def debut(combat: Combat, gid: str, aria: tuple[int, int], *monstres: CombatantSpec) -> None:
    combat.start(
        gid,
        CARTE,
        [
            CombatantSpec(combatant_id="aria", character_id="aria", pos=aria, initiative=30),
            *monstres,
        ],
    )


def loup(cid: str, pos: tuple[int, int]) -> CombatantSpec:
    return CombatantSpec(combatant_id=cid, monster_id="wolf", pos=pos, initiative=1)


def events_of[T](combat: Combat, gid: str, cls: type[T]) -> list[T]:
    return [s.event for s in combat.service.store.load(gid) if isinstance(s.event, cls)]


def test_distance_en_pieds() -> None:
    assert distance((0, 0), (1, 1)) == 5
    assert distance((0, 0), (3, 1)) == 15


def test_debut_initiative_et_tour_du_joueur() -> None:
    combat, _, gid = partie()
    debut(combat, gid, (0, 5), loup("w1", (9, 0)))
    enc = combat.encounter(gid)
    assert enc.order == ["aria", "w1"]
    assert enc.active.combatant_id == "aria"
    assert enc.combatants["aria"].ac == 18
    assert enc.combatants["aria"].movement_left == 30
    assert enc.combatants["w1"].hp == 11


def test_initiative_tiree_aux_des() -> None:
    combat, _, gid = partie()
    combat.start(
        gid,
        CARTE,
        [
            CombatantSpec(combatant_id="aria", character_id="aria", pos=(0, 5)),
            CombatantSpec(combatant_id="w1", monster_id="wolf", pos=(9, 0)),
        ],
    )
    enc = combat.encounter(gid)
    assert sorted(enc.order) == ["aria", "w1"]
    first, second = (enc.combatants[c].initiative for c in enc.order)
    assert first >= second


def test_deplacement_et_refus() -> None:
    combat, _, gid = partie()
    debut(combat, gid, (0, 5), loup("w1", (9, 0)))
    combat.move(gid, "aria", [(1, 5), (2, 4)])
    assert combat.encounter(gid).combatants["aria"].pos == (2, 4)
    assert combat.encounter(gid).combatants["aria"].movement_left == 20
    with pytest.raises(CommandError, match="une case à la fois"):
        combat.move(gid, "aria", [(4, 4)])
    with pytest.raises(CommandError, match="infranchissable"):
        combat.move(gid, "aria", [(3, 3), (4, 3)])
    with pytest.raises(CommandError, match="mouvement"):
        combat.move(gid, "aria", [(3, 4), (4, 4), (5, 4), (6, 4), (7, 4)])
    with pytest.raises(CommandError, match="tour"):
        combat.move(gid, "w1", [(8, 0)])


def test_chemin_contourne_le_mur() -> None:
    combat, _, gid = partie()
    debut(combat, gid, (2, 0), loup("w1", (9, 0)))
    enc = combat.encounter(gid)
    path = find_path(enc, enc.combatants["aria"], lambda c: c == (6, 0))
    assert path is not None and (4, 4) in path and path[-1] == (6, 0)


def test_attaque_hors_de_portee_et_action_unique() -> None:
    combat, _, gid = partie()
    ogre = CombatantSpec(combatant_id="w1", monster_id="ogre", pos=(9, 5), initiative=1)
    debut(combat, gid, (5, 5), ogre)
    with pytest.raises(CommandError, match="atteindre"):
        combat.attack(gid, "aria", "w1")
    combat.move(gid, "aria", [(6, 5), (7, 5), (8, 5)])
    combat.attack(gid, "aria", "w1")
    with pytest.raises(CommandError, match="déjà utilisée"):
        combat.attack(gid, "aria", "w1")
    attack = events_of(combat, gid, AttackMade)[-1]
    assert attack.bonus == 5 and attack.total == attack.natural + 5


def test_attaque_d_opportunite_et_desengagement() -> None:
    combat, _, gid = partie()
    debut(combat, gid, (5, 5), loup("w1", (6, 5)))
    combat.move(gid, "aria", [(4, 5)])
    opportunites = [a for a in events_of(combat, gid, AttackMade) if a.opportunity]
    assert len(opportunites) == 1 and opportunites[0].attacker_id == "w1"
    assert combat.encounter(gid).combatants["w1"].reaction_used

    combat2, _, gid2 = partie()
    debut(combat2, gid2, (5, 5), loup("w1", (6, 5)))
    combat2.take_action(gid2, "aria", "disengage")
    combat2.move(gid2, "aria", [(4, 5)])
    assert not [a for a in events_of(combat2, gid2, AttackMade) if a.opportunity]


def _degats(combat: Combat, gid: str, target: str, amount: int, critical: bool = False) -> None:
    def decide(state, roller: Roller):  # type: ignore[no-untyped-def]
        apply_damage(Draft(state, roller), target, amount, "slashing", critical)
        return []

    combat.service.execute(gid, decide)


def test_degats_inconscience_et_sauvegardes_contre_la_mort() -> None:
    combat, _, gid = partie()
    debut(combat, gid, (0, 5), loup("w1", (9, 0)))
    _degats(combat, gid, "aria", 12)
    aria = combat.encounter(gid).combatants["aria"]
    assert aria.hp == 0 and "unconscious" in aria.conditions and not aria.dead
    _degats(combat, gid, "aria", 3, critical=True)
    assert events_of(combat, gid, DeathSaveMade)[-1].failures == 2
    _degats(combat, gid, "aria", 3)
    assert combat.encounter(gid).combatants["aria"].dead


def test_degats_massifs_tuent_net() -> None:
    combat, _, gid = partie()
    debut(combat, gid, (0, 5), loup("w1", (9, 0)))
    _degats(combat, gid, "aria", 24)  # 12 PV + 12 au-delà = PV max
    assert combat.encounter(gid).combatants["aria"].dead


def test_victoire_et_pv_reportes_sur_la_fiche() -> None:
    combat, rules, gid = partie()
    debut(combat, gid, (0, 5), loup("w1", (9, 0)))
    _degats(combat, gid, "aria", 5)
    _degats(combat, gid, "w1", 50)
    enc = combat.encounter(gid)
    assert enc.over and enc.winner == "party"
    assert events_of(combat, gid, EncounterEnded)[-1].winner == "party"
    assert rules.character(gid, "aria").hp == 7
    with pytest.raises(CommandError, match="terminée"):
        combat.end_turn(gid, "aria")


def test_le_monstre_approche_et_attaque() -> None:
    combat, _, gid = partie()
    debut(combat, gid, (5, 5), loup("w1", (9, 5)))
    combat.end_turn(gid, "aria")
    enc = combat.encounter(gid)
    assert distance(enc.combatants["w1"].pos, (5, 5)) == 5
    assert events_of(combat, gid, AttackMade)[-1].attacker_id == "w1"
    assert enc.active.combatant_id == "aria" and enc.round == 2


@pytest.mark.parametrize("seed", range(1, 9))
def test_combat_complet_rejoue_a_l_identique(store: EventStore, seed: int) -> None:
    combat, _, gid = partie(store, seed)
    debut(combat, gid, (2, 4), loup("w1", (8, 1)), loup("w2", (8, 4)))
    for _ in range(200):
        enc = combat.encounter(gid)
        if enc.over:
            break
        me = enc.combatants["aria"]
        target = min(enc.enemies_of(me), key=lambda t: distance(me.pos, t.pos))
        try:
            combat.attack(gid, "aria", target.combatant_id)
        except CommandError:
            path = find_path(enc, me, lambda c, t=target: distance(c, t.pos) <= 5) or []
            if path[: me.movement_left // 5]:
                combat.move(gid, "aria", path[: me.movement_left // 5])
        if not combat.encounter(gid).over:
            combat.end_turn(gid, "aria")
    assert combat.encounter(gid).over
    assert GameService(store).load(gid) == combat.service.load(gid)


def test_cases_accessibles_pour_le_telephone() -> None:
    from jdr.core.game import GameService
    from jdr.core.store import InMemoryEventStore
    from jdr.rules.dnd5e import Dnd5e
    from jdr.rules.dnd5e.combat.engine import reachable
    from jdr.rules.dnd5e.pregens import create_pregens, start_ambush

    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", seed=1).game_id
    create_pregens(Dnd5e(service), game)
    enc = start_ambush(Combat(service), game)
    me = enc.active
    cells = reachable(enc, me)
    assert cells and me.pos not in cells
    steps = me.movement_left // 5
    assert all(max(abs(x - me.pos[0]), abs(y - me.pos[1])) <= steps for x, y in cells)
    assert not set(cells) & set(enc.walls)
    assert all(enc.at(c) is None for c in cells)


def test_le_decor_habille_la_carte_et_bloque_le_passage() -> None:
    from jdr.rules.dnd5e.combat.engine import reachable
    from jdr.rules.dnd5e.combat.model import Decor
    from jdr.rules.dnd5e.views import encounter_view

    carte = MapSpec(
        width=6,
        height=3,
        decor=[Decor(kind="barrel", at=(1, 1)), Decor(kind="door", at=(1, 0))],
    )
    assert carte.blocked == [(1, 1)]
    combat, _, gid = partie()
    combat.start(
        gid,
        carte,
        [
            CombatantSpec(combatant_id="aria", character_id="aria", pos=(0, 1), initiative=30),
            loup("w1", (5, 2)),
        ],
    )
    enc = combat.encounter(gid)
    assert (1, 1) not in reachable(enc, enc.active)
    assert (1, 0) in reachable(enc, enc.active)
    view = encounter_view(enc)
    assert {"kind": "barrel", "x": 1, "y": 1} in view["decor"]
    assert [1, 1] in view["walls"] or (1, 1) in view["walls"]


# --- Potions, échanges et inventaire au téléphone ---

BRANN = CharacterSpec(
    character_id="brann",
    player_id=None,
    name="Brann",
    class_id="ranger",
    species_id="dwarf",
    background_id="criminal",
    base_scores={"str": 12, "dex": 15, "con": 14, "int": 10, "wis": 13, "cha": 8},
    ability_bonus={"dex": 2, "con": 1},
    class_skills=["perception", "survival", "nature"],
)


def test_boire_une_potion_hors_combat() -> None:
    _, rules, gid = partie()
    rules.give_item(gid, "aria", "potion-of-healing", 2)
    aria = rules.character(gid, "aria")
    assert aria.hp == aria.hp_max
    healed = rules.use_item(gid, "aria", "potion-of-healing")
    assert healed.amount == 0 and healed.hp_after == aria.hp_max  # déjà au max : rien de plus
    assert rules.character(gid, "aria").inventory["potion-of-healing"].quantity == 1
    with pytest.raises(CommandError, match="ne s'utilise pas"):
        rules.use_item(gid, "aria", "longsword")


def test_potion_en_combat_action_bonus_et_relever_un_allie() -> None:
    combat, rules, gid = partie()
    rules.create_character(gid, BRANN)
    rules.give_item(gid, "aria", "potion-of-healing", 2)
    debut(
        combat,
        gid,
        (0, 5),
        loup("w1", (9, 0)),
        CombatantSpec(combatant_id="brann", character_id="brann", pos=(1, 5), initiative=2),
    )
    _degats(combat, gid, "brann", 14)
    brann = combat.encounter(gid).combatants["brann"]
    assert brann.hp == 0 and "unconscious" in brann.conditions
    healed = rules.use_item(gid, "aria", "potion-of-healing", "brann")
    brann = combat.encounter(gid).combatants["brann"]
    assert brann.hp == healed.amount and "unconscious" not in brann.conditions
    assert brann.death_failures == 0
    # Une seule action bonus par tour.
    with pytest.raises(CommandError, match="action bonus"):
        rules.use_item(gid, "aria", "potion-of-healing")
    # L'action reste libre : Aria peut encore foncer.
    combat.take_action(gid, "aria", "dash")


def test_potion_trop_loin_en_combat() -> None:
    combat, rules, gid = partie()
    rules.create_character(gid, BRANN)
    rules.give_item(gid, "aria", "potion-of-healing")
    debut(
        combat,
        gid,
        (0, 5),
        loup("w1", (9, 0)),
        CombatantSpec(combatant_id="brann", character_id="brann", pos=(3, 5), initiative=2),
    )
    with pytest.raises(CommandError, match="trop loin"):
        rules.use_item(gid, "aria", "potion-of-healing", "brann")


def test_donner_un_objet_hors_combat_seulement() -> None:
    combat, rules, gid = partie()
    rules.create_character(gid, BRANN)
    rules.hand_over(gid, "aria", "longsword", "brann")
    assert "longsword" not in rules.character(gid, "aria").inventory
    assert not rules.character(gid, "brann").inventory["longsword"].equipped
    debut(combat, gid, (0, 5), loup("w1", (9, 0)))
    with pytest.raises(CommandError, match="pendant le combat"):
        rules.hand_over(gid, "aria", "shield", "brann")


def test_inventaire_au_telephone() -> None:
    combat, rules, gid = partie()
    rules.create_character(gid, BRANN)
    rules.give_item(gid, "aria", "potion-of-healing")
    state = rules.service.load(gid)
    items = {i["id"]: i for i in inventory_view(state, rules.character(gid, "aria"))}
    potion = items["potion-of-healing"]
    assert potion["label"] == "Potion de soins" and potion["note"] == "Rend 2d4+2 PV"
    ops = {a["op"] for a in potion["actions"]}
    assert ops == {"use", "give"}
    assert {a["op"] for a in items["shield"]["actions"]} == {"unequip", "give"}
    debut(combat, gid, (0, 5), loup("w1", (9, 0)))
    state = rules.service.load(gid)
    items = {i["id"]: i for i in inventory_view(state, rules.character(gid, "aria"))}
    assert [a["op"] for a in items["potion-of-healing"]["actions"]] == ["use"]
    assert items["shield"]["actions"] == []


# --- Expérience et niveaux ---


def test_la_victoire_rapporte_l_xp_des_monstres() -> None:
    combat, rules, gid = partie()
    debut(combat, gid, (0, 5), loup("w1", (9, 0)), loup("w2", (9, 1)))
    _degats(combat, gid, "w1", 50)
    _degats(combat, gid, "w2", 50)
    assert combat.encounter(gid).over
    assert rules.character(gid, "aria").xp == 100  # 2 loups à 50 XP


def test_recompense_et_montee_de_niveau() -> None:
    _, rules, gid = partie()
    aria = rules.character(gid, "aria")
    assert aria.level == 1 and aria.hp_max == 12
    aria = rules.award_xp(gid, "aria", 350, "le pont sauvé")
    # Guerrier : d10 -> 6 + Con (+2) = 8 PV par niveau.
    assert aria.level == 2 and aria.xp == 350 and aria.hp_max == 20 and aria.hp == 20
    aria = rules.award_xp(gid, "aria", 3000)
    assert aria.level == 4 and aria.proficiency == 2 and aria.hp_max == 36
    aria = rules.award_xp(gid, "aria", 3200)
    assert aria.level == 5 and aria.proficiency == 3
    with pytest.raises(CommandError):
        rules.award_xp(gid, "aria", 0)


# --- Capacités de soin et portée ------------------------------------------------


def test_second_souffle_action_bonus_sur_soi_et_limite() -> None:
    combat, rules, gid = partie()
    rules.create_character(gid, BRANN)
    debut(
        combat,
        gid,
        (0, 5),
        loup("w1", (9, 0)),
        CombatantSpec(combatant_id="brann", character_id="brann", pos=(1, 5), initiative=2),
    )
    _degats(combat, gid, "aria", 8)
    with pytest.raises(CommandError, match="que toi"):
        rules.use_feature(gid, "aria", "second_wind", "brann")
    with pytest.raises(CommandError, match="ne connaît pas"):
        rules.use_feature(gid, "aria", "cure_wounds", "brann")
    healed = rules.use_feature(gid, "aria", "second_wind")
    assert healed.amount >= 2 and combat.encounter(gid).combatants["aria"].bonus_used
    assert rules.character(gid, "aria").spent == {"second_wind": 1}
    with pytest.raises(CommandError, match="action bonus"):
        rules.use_feature(gid, "aria", "second_wind")


def test_sorts_de_soin_emplacements_et_repos() -> None:
    _, rules, gid = partie()
    rules.create_character(gid, BRANN)  # rôdeur de niveau 1 : 2 emplacements
    rules.use_feature(gid, "brann", "cure_wounds", "aria")
    rules.use_feature(gid, "brann", "cure_wounds", "aria")
    with pytest.raises(CommandError, match="plus d'utilisation"):
        rules.use_feature(gid, "brann", "cure_wounds", "aria")
    rules.rest(gid, "short")
    assert rules.character(gid, "brann").spent == {"spell_slots": 2}
    rules.rest(gid, "long")
    assert rules.character(gid, "brann").spent == {}
    rules.use_feature(gid, "brann", "cure_wounds")


def test_portee_et_sources_de_soin_au_telephone() -> None:
    from jdr.rules.dnd5e.views import player_view

    combat, rules, gid = partie()
    rules.give_item(gid, "aria", "potion-of-healing")
    service = combat.service
    service.join(gid, "p1", "David")
    rules.claim(gid, "aria", "p1")
    debut(combat, gid, (2, 2), loup("w1", (9, 0)))
    me = player_view(service.load(gid), "p1")["characters"][0]
    assert [3, 3] in me["combat"]["attack_zone"] and [4, 2] not in me["combat"]["attack_zone"]
    heal = next(a for a in me["actions"] if a["id"] == "heal")
    values = {s["value"]: s for s in heal["sources"]}
    assert set(values) == {"item:potion-of-healing", "ability:second_wind"}
    assert values["ability:second_wind"]["zone"] == [[2, 2]]
    assert values["ability:second_wind"]["targets"] == ["aria"]
    assert me["actions"][-1]["id"] == "end_turn"
    rules.use_feature(gid, "aria", "second_wind")
    me = player_view(service.load(gid), "p1")["characters"][0]
    assert not any(a["id"] == "heal" for a in me["actions"])  # action bonus dépensée


def _fuite_mortelle(seed: int) -> tuple[Combat, str]:
    """Aria et Brann face à trois kobolds ; Aria, presque morte, est au contact des trois."""
    combat, rules, gid = partie(seed=seed)
    rules.create_character(gid, ARIA.model_copy(update={"character_id": "brann", "name": "Brann"}))
    kobolds = [
        CombatantSpec(combatant_id=f"k{i}", monster_id="kobold-warrior", pos=pos, initiative=1)
        for i, pos in enumerate([(6, 4), (6, 5), (5, 4)])
    ]
    brann = CombatantSpec(combatant_id="brann", character_id="brann", pos=(0, 0), initiative=20)
    debut(combat, gid, (5, 5), brann, *kobolds)
    _degats(combat, gid, "aria", combat.encounter(gid).combatants["aria"].hp - 1)
    return combat, gid


def test_tomber_pendant_son_tour_passe_au_suivant() -> None:
    """Une attaque d'opportunité met le personnage actif à terre : le combat continue."""
    tombees = 0
    for seed in range(20):
        combat, gid = _fuite_mortelle(seed)
        combat.move(gid, "aria", [(4, 5), (3, 5)])
        enc = combat.encounter(gid)
        if not enc.combatants["aria"].down:
            assert enc.active.combatant_id == "aria"  # indemne, elle garde son tour
            continue
        tombees += 1
        assert enc.active.combatant_id == "brann" and enc.round == 1
        assert not events_of(combat, gid, DeathSaveMade)  # pas avant son prochain tour
        combat.end_turn(gid, "brann")
        enc = combat.encounter(gid)
        assert enc.over or enc.active.can_act
    assert tombees
