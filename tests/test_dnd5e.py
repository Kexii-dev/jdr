import pytest

from jdr.core.game import CommandError, GameService
from jdr.core.store import EventStore, InMemoryEventStore
from jdr.rules.dnd5e import CharacterSpec, Dnd5e
from jdr.rules.dnd5e.data import label, srd
from jdr.rules.dnd5e.rules import modifier, proficiency_bonus

GUERRIERE = CharacterSpec(
    character_id="aria",
    player_id="p1",
    name="Aria",
    class_id="fighter",
    species_id="human",
    background_id="soldier",
    base_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
    ability_bonus={"str": 2, "con": 1},
    class_skills=["perception", "survival"],
)


@pytest.fixture
def partie(store: EventStore, game_id: str) -> tuple[Dnd5e, str]:
    service = GameService(store)
    service.create_game("Test", seed=1, game_id=game_id)
    service.join(game_id, "p1", "David")
    return Dnd5e(service), game_id


def test_donnees_srd_chargees() -> None:
    data = srd()
    assert len(data.classes) == 12
    assert data.classes["fighter"].hit_die == 10
    assert data.classes["wizard"].spellcasting_ability == "int"
    assert data.armor["chain-mail"].base_ac == 16
    assert data.monsters["goblin-warrior"].hp == 10
    assert data.spells["magic-missile"].level == 1


def test_noms_en_francais_avec_repli_anglais() -> None:
    assert label("classes", "fighter") == "Guerrier"
    assert label("items", "longsword") == "Épée longue"
    assert label("items", "inconnu", "Unknown") == "Unknown"


@pytest.mark.parametrize(("score", "mod"), [(1, -5), (8, -1), (10, 0), (11, 0), (15, 2), (20, 5)])
def test_modificateur(score: int, mod: int) -> None:
    assert modifier(score) == mod


@pytest.mark.parametrize(("level", "bonus"), [(1, 2), (4, 2), (5, 3), (9, 4), (17, 6), (20, 6)])
def test_bonus_de_maitrise(level: int, bonus: int) -> None:
    assert proficiency_bonus(level) == bonus


def test_creation_guerriere(partie: tuple[Dnd5e, str]) -> None:
    rules, gid = partie
    aria = rules.create_character(gid, GUERRIERE)
    assert aria.score("str") == 17 and aria.mod("str") == 3
    assert aria.hp_max == 10 + 2  # d10 + CON 15
    assert aria.skills == {"athletics", "intimidation", "perception", "survival"}
    assert aria.save_bonus("str") == 5 and aria.save_bonus("dex") == 1
    assert aria.skill_bonus("athletics") == 5
    assert aria.passive_perception == 13
    assert aria.armor_class == 11  # sans armure : 10 + DEX


def test_achat_de_points_accepte(partie: tuple[Dnd5e, str]) -> None:
    rules, gid = partie
    spec = GUERRIERE.model_copy(
        update={"base_scores": {"str": 15, "dex": 15, "con": 15, "int": 8, "wis": 8, "cha": 8}}
    )
    rules.create_character(gid, spec)  # 9 + 9 + 9 = 27 points


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"class_id": "necromancien"}, "inconnu"),
        ({"base_scores": {"str": 18, "dex": 8, "con": 8, "int": 8, "wis": 8, "cha": 8}}, "8 et 15"),
        ({"base_scores": {"str": 15, "dex": 15, "con": 15, "int": 15, "wis": 8, "cha": 8}}, "36"),
        ({"ability_bonus": {"int": 2, "con": 1}}, "historique"),
        ({"ability_bonus": {"str": 2, "con": 2}}, r"\+2 et \+1"),
        ({"class_skills": ["perception"]}, "2 compétences"),
        ({"class_skills": ["perception", "arcana"]}, "hors de la liste"),
        ({"class_skills": ["athletics", "perception"]}, "déjà données"),
        ({"player_id": "p9"}, "joueur"),
    ],
)
def test_creation_refusee(
    partie: tuple[Dnd5e, str], change: dict[str, object], message: str
) -> None:
    rules, gid = partie
    with pytest.raises(CommandError, match=message):
        rules.create_character(gid, GUERRIERE.model_copy(update=change))
    assert rules.service.load(gid).version == 2


def test_inventaire_et_classe_d_armure(partie: tuple[Dnd5e, str]) -> None:
    rules, gid = partie
    rules.create_character(gid, GUERRIERE)
    rules.give_item(gid, "aria", "chain-mail")
    rules.give_item(gid, "aria", "leather")
    rules.give_item(gid, "aria", "shield")
    rules.give_item(gid, "aria", "torch", 3)
    rules.equip(gid, "aria", "chain-mail")
    rules.equip(gid, "aria", "shield")
    assert rules.character(gid, "aria").armor_class == 18
    rules.equip(gid, "aria", "leather")  # remplace la cotte de mailles
    aria = rules.character(gid, "aria")
    assert not aria.inventory["chain-mail"].equipped
    assert aria.armor_class == 11 + 1 + 2
    rules.remove_item(gid, "aria", "torch", 2)
    rules.remove_item(gid, "aria", "shield")
    aria = rules.character(gid, "aria")
    assert aria.inventory["torch"].quantity == 1
    assert "shield" not in aria.inventory
    assert aria.armor_class == 12


def test_inventaire_refuse(partie: tuple[Dnd5e, str]) -> None:
    rules, gid = partie
    rules.create_character(gid, GUERRIERE)
    with pytest.raises(CommandError):
        rules.give_item(gid, "aria", "epee-vorpale")
    with pytest.raises(CommandError):
        rules.give_item(gid, "nobody", "torch")
    with pytest.raises(CommandError):
        rules.remove_item(gid, "aria", "torch")
    rules.give_item(gid, "aria", "torch")
    with pytest.raises(CommandError):
        rules.equip(gid, "aria", "torch")


def test_jets(partie: tuple[Dnd5e, str]) -> None:
    rules, gid = partie
    rules.create_character(gid, GUERRIERE)
    r = rules.check(gid, "aria", skill="athletics", dc=10)
    assert r.bonus == 5 and r.total == r.natural + 5
    assert r.success == (r.total >= 10)
    s = rules.saving_throw(gid, "aria", "con", advantage="advantage")
    assert s.bonus == 4 and s.dc is None and s.success is None
    a = rules.check(gid, "aria", ability="cha")
    assert a.kind == "ability" and a.bonus == 0
    assert rules.service.load(gid).dice_rolls == 3


def test_jet_avec_avantage_garde_le_meilleur_d20() -> None:
    service = GameService(InMemoryEventStore())
    service.create_game("Test", seed=5, game_id="g")
    service.join("g", "p1", "David")
    rules = Dnd5e(service)
    rules.create_character("g", GUERRIERE)
    for _ in range(20):
        rules.check("g", "aria", ability="str", advantage="advantage")
    rolls = [s.event for s in service.store.load("g") if s.event.type == "dice_rolled"]
    for r in rolls:
        assert r.total == max(r.rolls)  # type: ignore[attr-defined]


def test_partie_rechargee_identique(partie: tuple[Dnd5e, str]) -> None:
    rules, gid = partie
    rules.create_character(gid, GUERRIERE)
    rules.give_item(gid, "aria", "longsword")
    rules.equip(gid, "aria", "longsword")
    rules.check(gid, "aria", skill="perception")
    assert GameService(rules.service.store).load(gid) == rules.service.load(gid)


def test_la_fiche_explique_chaque_caracteristique() -> None:
    from jdr.core.events import PlayerJoined
    from jdr.rules.dnd5e.pregens import create_pregens
    from jdr.rules.dnd5e.state import system_state
    from jdr.rules.dnd5e.views import player_view

    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", seed=1).game_id
    dnd = Dnd5e(service)
    create_pregens(dnd, game)
    state = service.load(game)
    cid = next(iter(system_state(state).characters))
    service.execute(game, lambda _s, _r: [PlayerJoined(player_id="p1", name="Ana")])
    dnd.claim(game, cid, "p1")
    sheet = player_view(service.load(game), "p1")["characters"][0]["sections"]
    by_title = {s["title"]: s["fields"] for s in sheet}
    abilities = by_title["Caractéristiques"]
    assert len(abilities) == 6 and all(f["help"] for f in abilities)
    assert abilities[0]["help"].startswith("Force : la puissance physique")
    assert all("{" not in f["help"] for f in abilities + by_title["Compétences"])
    assert all(f.get("help") for f in sheet[0]["fields"])
