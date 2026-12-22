"""Argent, butin et boutiques, communs aux systèmes de règles."""

import pytest

import jdr.rules.d100
import jdr.rules.dnd5e.plugin  # noqa: F401
from jdr.core.game import CommandError, GameService
from jdr.core.store import InMemoryEventStore
from jdr.rules import trade
from jdr.rules.d100.data import catalog
from jdr.rules.dnd5e.data import srd
from jdr.rules.system import rule_systems


def partie(system: str) -> tuple[GameService, str]:
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", rules_system=system).game_id
    rule_systems()[system].create_pregens(service, game)
    return service, game


def test_monnaie_affichee_par_systeme() -> None:
    dnd5e, d100 = rule_systems()["dnd5e"], rule_systems()["d100"]
    assert dnd5e.money_label(1525) == "15 po 2 pa 5 pc"
    assert dnd5e.money_label(0) == "0 po"
    assert dnd5e.item_price("potion-of-healing") == 5000
    assert d100.money_label(1) == "1 sou" and d100.money_label(20) == "20 sous"
    assert d100.item_price("sword") == 60 and d100.item_price("claws") is None


def test_bourse_de_depart_et_butin() -> None:
    service, game = partie("d100")
    assert service.load(game).purses["edda"] == 20
    assert trade.give_money(service, game, "edda", 15, "bourse du bandit") == 35
    assert trade.give_money(service, game, "edda", -5, "péage") == 30
    with pytest.raises(CommandError, match="n'a que"):
        trade.give_money(service, game, "edda", -100)


def test_acheter_et_vendre_en_boutique() -> None:
    service, game = partie("d100")
    with pytest.raises(CommandError, match="Aucune boutique"):
        trade.buy(service, game, "edda", "bandages")
    shop = trade.open_shop(service, game, "Chez Mère Ursule", ["bandages", "tonic", "mail"], 200)
    assert [i.price for i in shop.items] == [6, 30, 240]
    trade.buy(service, game, "edda", "bandages")
    state = service.load(game)
    assert state.purses["edda"] == 14
    assert rule_systems()["d100"].inventory(state, "edda")["bandages"] == (2, False)
    with pytest.raises(CommandError, match="Trop cher"):
        trade.buy(service, game, "edda", "mail")
    with pytest.raises(CommandError, match="pas en vente"):
        trade.buy(service, game, "edda", "sword")
    with pytest.raises(CommandError, match="Range d'abord"):
        trade.sell(service, game, "edda", "sword")
    trade.sell(service, game, "edda", "rations")  # 2 sous, revendu 1
    assert service.load(game).purses["edda"] == 15
    view = trade.character_trade_view(service.load(game), "edda")
    assert view["purse"] == "15 sous"
    assert view["shop"]["name"] == "Chez Mère Ursule"
    assert {b["id"]: b["affordable"] for b in view["shop"]["buy"]} == {
        "bandages": True,
        "tonic": False,
        "mail": False,
    }
    assert "sword" not in {s["id"] for s in view["shop"]["sell"]}
    trade.close_shop(service, game)
    assert trade.character_trade_view(service.load(game), "edda")["shop"] is None
    with pytest.raises(CommandError, match="Objet inconnu"):
        trade.open_shop(service, game, "Bazar", ["laser"])


def test_pas_d_emplettes_en_combat_5e() -> None:
    service, game = partie("dnd5e")
    assert service.load(game).purses["aria"] == 1500
    trade.open_shop(service, game, "Forge", ["potion-of-healing", "dagger"])
    trade.buy(service, game, "aria", "dagger")  # 2 po
    assert service.load(game).purses["aria"] == 1300
    rule_systems()["dnd5e"].start_demo(service, game, None)
    with pytest.raises(CommandError, match="combat"):
        trade.buy(service, game, "aria", "dagger")
    assert trade.character_trade_view(service.load(game), "aria")["shop"] is None


def test_tutoriel_premiers_pas_et_detroussage() -> None:
    from jdr.gm.scenes import adventures
    from jdr.gm.tools import ToolBox
    from jdr.rules.dnd5e.data import srd

    adv = adventures()["premiers-pas"]
    assert adv.rules_system == "dnd5e"
    for scene in adv.scenes:
        assert adv.brief(scene).startswith("# Scène")
        assert all(adv.scene(n) is not None for n in scene.next)
        for m in scene.maps:
            assert len(m.party_spawns) >= 2 and len(m.enemy_spawns) >= 4
            assert not set(m.spec.blocked) & set(m.party_spawns + m.enemy_spawns)
    for monster in ("giant-rat", "kobold-warrior", "bandit-captain", "berserker", "bandit"):
        assert monster in srd().monsters
    assert [s.scene_id for s in adv.scenes if s.ending] == ["retour"]

    service, game = partie("dnd5e")
    system = rule_systems()["dnd5e"]
    box = ToolBox(service, game, adv, adv.scene("retour"))
    trade.give_money(service, game, "aria", 9000, "butin")
    box.run("give_item", {"character_id": "aria", "item_id": "amulet", "quantity": 1})
    text, err = box.run(
        "start_encounter",
        {"map_id": "pont", "monsters": [{"monster_id": "bandit", "count": 4, "name": None}]},
    )
    assert not err, text
    text, err = box.run("rob", {"character_id": "aria", "keep": [], "reason": "x"})
    assert err and "fin du combat" in text
    from jdr.rules.dnd5e.combat.events import EncounterEnded

    service.execute(game, lambda _s, _r: [EncounterEnded(winner="enemies")])
    keep = ["chain-mail", "longsword", "shield"]
    text, err = box.run(
        "rob", {"character_id": "aria", "keep": keep, "reason": "dépouillé par les Loups"}
    )
    assert not err, text
    state = service.load(game)
    assert state.purses["aria"] == 0
    assert set(system.inventory(state, "aria")) == set(keep)
    assert system.inventory(state, "aria")["chain-mail"][1]  # toujours équipée


def test_outils_du_mj_sans_grammaire_stricte() -> None:
    """Trop d'outils stricts font refuser l'appel par l'API (grammaire trop grande)."""
    from jdr.gm.tools import all_tool_definitions

    for system in rule_systems().values():
        tools = all_tool_definitions(system)
        assert tools and not any(t.get("strict") for t in tools)


def faits(system: str, item_id: str, who: str) -> dict[str, str]:
    service, game = partie(system)
    rules = rule_systems()[system]
    return {f["label"]: f["value"] for f in rules.item_facts(service.load(game), who, item_id)}


def test_caracteristiques_des_objets_5e() -> None:
    dague = faits("dnd5e", "dagger", "aria")
    assert dague["Dégâts"] == "1d4 perforants"
    assert dague["Portée de lancer"] == "20 pi (4 cases)"
    assert dague["Maîtrisée par Aria"].startswith("oui")
    assert faits("dnd5e", "half-plate", "aria")["CA"] == "15 + Dextérité (+2 au plus)"
    assert faits("dnd5e", "shield", "aria")["CA"] == "+2"
    assert faits("dnd5e", "potion-of-healing", "aria")["Effet"] == "rend 2d4+2 PV"
    assert faits("dnd5e", "rope", "aria") == {}


def test_caracteristiques_des_objets_d100() -> None:
    epee = faits("d100", "sword", "edda")
    assert epee["Dégâts"] == "4 + bonus de Force" and epee["Particularité"] == "+10 pour parer"
    assert faits("d100", "mail", "edda")["Couvre"] == "torse, bras"
    assert faits("d100", "tonic", "edda")["Effet"] == "soigne 1d6 blessures"
    assert faits("d100", "arrows", "edda")["Pour"] == "Arc"


def test_la_boutique_montre_les_caracteristiques() -> None:
    service, game = partie("d100")
    trade.open_shop(service, game, "Forge", ["sword"])
    shop = trade.character_trade_view(service.load(game), "edda")["shop"]
    assert {"label": "Portée", "value": "au contact"} in shop["buy"][0]["facts"]
    assert all("facts" in line for line in shop["sell"])


@pytest.mark.parametrize("system", ["dnd5e", "d100"])
def test_tout_objet_vendable_a_des_caracteristiques_lisibles(system: str) -> None:
    """Aucun objet du catalogue ne plante ni n'affiche une clé de traduction brute."""
    service, game = partie(system)
    rules, state = rule_systems()[system], service.load(game)
    who = rules.characters(state)[0].character_id
    data = trade_catalog(system)
    assert data
    for item_id in data:
        for f in rules.item_facts(state, who, item_id):
            assert f["label"] and f["value"] and f"{system}." not in f["value"], item_id


def trade_catalog(system: str) -> list[str]:
    if system == "d100":
        return list(catalog().prices)
    s = srd()
    return [*s.weapons, *s.armor, *s.gear, *s.consumables]
