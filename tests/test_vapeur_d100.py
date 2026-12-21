"""Extension « Vapeur » sur le d100 : armes à feu, munitions, rechargement, enrayement."""

import pytest

import jdr.rules.d100  # noqa: F401
from jdr.core.game import CommandError, GameService
from jdr.core.grid import MapSpec
from jdr.core.store import InMemoryEventStore
from jdr.rules.d100 import D100
from jdr.rules.d100.combat import engine
from jdr.rules.d100.combat.commands import Combat, FighterSpec
from jdr.rules.d100.combat.events import AttackResolved, StanceTaken
from jdr.rules.d100.combat.reducers import encounter
from jdr.rules.d100.data import catalog
from jdr.rules.d100.pregens import create_pregens
from jdr.rules.d100.views import player_view

CARTE = MapSpec(width=12, height=5)


def armee(seed: int = 3, balles: int = 3) -> tuple[GameService, str, Combat]:
    service = GameService(InMemoryEventStore())
    game = service.create_game(
        "Test", seed=seed, rules_system="d100", extensions=["steampunk"]
    ).game_id
    d100 = D100(service)
    create_pregens(d100, game)
    # On retire le mousquet et les balles du kit « Vapeur » d'Edda : le test arme son pistolet.
    d100.equip(game, "edda", "musket", equipped=False)
    d100.remove_item(game, "edda", "shot", 12)
    d100.give_item(game, "edda", "pistol")
    d100.equip(game, "edda", "pistol")
    if balles:
        d100.give_item(game, "edda", "shot", balles)
    service.join(game, "p1", "David")
    d100.claim(game, "edda", "p1")
    combat = Combat(service)
    specs = [
        FighterSpec(fighter_id="edda", character_id="edda", pos=(0, 2)),
        FighterSpec(fighter_id="m1", creature_id="rat", pos=(6, 2)),
    ]
    combat.start(game, CARTE, specs, {"rat": "Rat"})
    return service, game, combat


def _mon_tour(service: GameService, game: str) -> None:
    if encounter(service.load(game)).active.fighter_id != "edda":
        pytest.skip("graine : la créature commence")


def test_donnees_de_l_extension_chargees() -> None:
    data = catalog()
    assert "firearm" in data.weapons["musket"].qualities
    assert data.prices["pistol"] > 0 and "shot" in data.gear


def test_tir_consomme_une_balle_et_vide_le_pistolet() -> None:
    service, game, combat = armee()
    _mon_tour(service, game)
    me = encounter(service.load(game)).fighters["edda"]
    assert me.weapon == "pistol" and "sword" in me.weapons
    combat.attack(game, "edda", "m1")
    state = service.load(game)
    edda = encounter(state).fighters["edda"]
    assert "pistol" in edda.unloaded and not edda.ready
    assert D100(service).character(game, "edda").inventory["shot"].quantity == 2
    combat.end_turn(game, "edda")
    if encounter(service.load(game)).over:
        return
    # Tour suivant : il faut recharger avant de tirer de nouveau.
    with pytest.raises(CommandError, match="vide"):
        combat.attack(game, "edda", "m1")
    actions = {
        a["id"]: a for a in player_view(service.load(game), "p1")["characters"][0]["actions"]
    }
    assert "attack" not in actions and "Recharger" in actions["reload"]["label"]
    assert actions["draw"]["options"][0]["value"] == "sword"
    combat.stance(game, "edda", "reload")
    assert encounter(service.load(game)).fighters["edda"].ready
    with pytest.raises(CommandError):
        combat.stance(game, "edda", "reload")


def test_sans_munitions_on_ne_tire_pas() -> None:
    service, game, combat = armee(balles=0)
    _mon_tour(service, game)
    with pytest.raises(CommandError, match="munitions"):
        combat.attack(game, "edda", "m1")
    # Changer d'arme est gratuit ; l'épée ne demande pas de munitions.
    combat.draw(game, "edda", "sword")
    assert encounter(service.load(game)).fighters["edda"].weapon == "sword"


def test_fiasco_enraye_l_arme() -> None:
    for seed in range(200):
        service, game, combat = armee(seed=seed, balles=20)
        if encounter(service.load(game)).active.fighter_id != "edda":
            continue
        combat.attack(game, "edda", "m1")
        shot = [s.event for s in service.store.load(game) if isinstance(s.event, AttackResolved)]
        if shot[-1].jammed:
            edda = encounter(service.load(game)).fighters["edda"]
            assert "pistol" in edda.jammed
            return
    pytest.fail("Aucun enrayement en 200 graines")


def test_creature_recharge_avant_de_tirer() -> None:
    service, game, _ = armee()
    state = service.load(game)
    enc = encounter(state)
    rat = enc.fighters["m1"].model_copy(update={"weapon": "pistol", "unloaded": ["pistol"]})
    assert not rat.ready

    class Brouillon:
        def __init__(self) -> None:
            self.state = state.model_copy(
                update={
                    "system": state.system.model_copy(  # type: ignore[union-attr]
                        update={
                            "encounter": enc.model_copy(
                                update={"fighters": {**enc.fighters, "m1": rat}}
                            )
                        }
                    )
                }
            )
            self.emitted: list[object] = []

        def emit(self, e: object) -> None:
            self.emitted.append(e)

    draft = Brouillon()
    engine.creature_turn(draft, "m1")  # type: ignore[arg-type]
    assert isinstance(draft.emitted[0], StanceTaken) and draft.emitted[0].stance == "reload"
