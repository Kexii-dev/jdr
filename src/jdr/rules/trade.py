"""Argent, butin et boutiques, communs à tous les systèmes de règles.

Chaque personnage a une bourse, comptée dans la plus petite unité du système
(pièces de cuivre en 5e, sous en d100). Le MJ donne ou prend de l'argent, et
ouvre une boutique : tant qu'elle est ouverte, les joueurs achètent et vendent
depuis leur téléphone. Le système fournit les prix et les événements d'objets.
"""

from typing import Any

from jdr.core.events import Event, MoneyChanged, Shop, ShopClosed, ShopItem, ShopOpened
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.state import GameState
from jdr.rules.system import RuleSystem, rules_for

SELL_RATE = 2  # on revend un objet à la moitié de son prix
MAX_SHOP_ITEMS = 30


def _character_name(system: RuleSystem, state: GameState, character_id: str) -> str:
    return system.character(state, character_id).name


def give_money(
    service: GameService, game_id: str, character_id: str, amount: int, reason: str = ""
) -> int:
    """Le MJ donne (ou prend, si négatif) de l'argent. Renvoie la nouvelle bourse."""

    def decide(state: GameState, _: Roller) -> list[Event]:
        system = rules_for(state)
        name = _character_name(system, state, character_id)
        purse = state.purses.get(character_id, 0)
        if amount == 0:
            raise CommandError("Montant nul.")
        if purse + amount < 0:
            raise CommandError(f"{name} n'a que {system.money_label(purse)}.")
        return [MoneyChanged(character_id=character_id, amount=amount, reason=reason)]

    state = service.execute(game_id, decide)
    return state.purses.get(character_id, 0)


def rob(
    service: GameService, game_id: str, character_id: str, keep: list[str], reason: str = ""
) -> tuple[int, list[str]]:
    """Le personnage est dépouillé : toute sa bourse et ses objets, sauf ceux de `keep`.

    Renvoie l'argent pris et les objets pris. Hors combat seulement.
    """
    taken: list[str] = []
    money: list[int] = []

    def decide(state: GameState, _: Roller) -> list[Event]:
        system = rules_for(state)
        _character_name(system, state, character_id)
        if system.in_combat(state):
            raise CommandError("Attends la fin du combat pour dépouiller quelqu'un.")
        events: list[Event] = []
        purse = state.purses.get(character_id, 0)
        if purse > 0:
            events.append(MoneyChanged(character_id=character_id, amount=-purse, reason=reason))
        money.append(purse)
        for item_id, (quantity, _equipped) in sorted(system.inventory(state, character_id).items()):
            if item_id in keep:
                continue
            taken.append(item_id)
            events += system.item_events(character_id, item_id, -quantity)
        return events

    service.execute(game_id, decide)
    return money[0], taken


def open_shop(
    service: GameService, game_id: str, name: str, items: list[str], markup: int = 100
) -> Shop:
    """Ouvre une boutique ; `markup` en pourcentage du prix de base (100 = prix normal)."""
    if not items:
        raise CommandError("Une boutique sans marchandise ?")
    if len(items) > MAX_SHOP_ITEMS:
        raise CommandError(f"Au plus {MAX_SHOP_ITEMS} objets en boutique.")
    if not 50 <= markup <= 300:
        raise CommandError("Le prix doit rester entre 50 % et 300 % du prix normal.")
    opened: list[Shop] = []

    def decide(state: GameState, _: Roller) -> list[Event]:
        system = rules_for(state)
        stock: list[ShopItem] = []
        for item_id in dict.fromkeys(items):
            price = system.item_price(item_id)
            if price is None:
                raise CommandError(f"Objet inconnu ou invendable : {item_id}.")
            stock.append(ShopItem(item_id=item_id, price=max(1, price * markup // 100)))
        shop = Shop(name=name.strip() or "Boutique", items=stock)
        opened.append(shop)
        return [ShopOpened(shop=shop)]

    service.execute(game_id, decide)
    return opened[0]


def close_shop(service: GameService, game_id: str) -> None:
    def decide(state: GameState, _: Roller) -> list[Event]:
        if state.shop is None:
            raise CommandError("Aucune boutique ouverte.")
        return [ShopClosed()]

    service.execute(game_id, decide)


def _open_shop(state: GameState) -> Shop:
    if state.shop is None:
        raise CommandError("Aucune boutique n'est ouverte.")
    if rules_for(state).in_combat(state):
        raise CommandError("Pas d'emplettes pendant le combat.")
    return state.shop


def buy(service: GameService, game_id: str, character_id: str, item_id: str) -> None:
    def decide(state: GameState, _: Roller) -> list[Event]:
        shop = _open_shop(state)
        system = rules_for(state)
        offer = next((i for i in shop.items if i.item_id == item_id), None)
        if offer is None:
            raise CommandError("Cet objet n'est pas en vente ici.")
        purse = state.purses.get(character_id, 0)
        if purse < offer.price:
            raise CommandError(
                f"Trop cher : {system.money_label(offer.price)}, tu as {system.money_label(purse)}."
            )
        return [
            MoneyChanged(character_id=character_id, amount=-offer.price, reason=f"achat {item_id}"),
            *system.item_events(character_id, item_id, 1),
        ]

    service.execute(game_id, decide)


def sell_price(system: RuleSystem, item_id: str) -> int | None:
    price = system.item_price(item_id)
    return None if price is None else price // SELL_RATE


def sell(service: GameService, game_id: str, character_id: str, item_id: str) -> None:
    def decide(state: GameState, _: Roller) -> list[Event]:
        _open_shop(state)
        system = rules_for(state)
        quantity, equipped = system.inventory(state, character_id).get(item_id, (0, False))
        if quantity < 1:
            raise CommandError("Tu n'as pas cet objet.")
        if equipped and quantity == 1:
            raise CommandError("Range d'abord cet objet avant de le vendre.")
        price = sell_price(system, item_id)
        if not price:
            raise CommandError("Personne n'en veut.")
        return [
            *system.item_events(character_id, item_id, -1),
            MoneyChanged(character_id=character_id, amount=price, reason=f"vente {item_id}"),
        ]

    service.execute(game_id, decide)


# --- Vues ----------------------------------------------------------------------


def character_trade_view(state: GameState, character_id: str) -> dict[str, Any]:
    """Bourse et boutique, ajoutées à la fiche du téléphone."""
    system = rules_for(state)
    purse = state.purses.get(character_id, 0)
    view: dict[str, Any] = {"purse": system.money_label(purse), "shop": None}
    shop = state.shop
    if shop is None or system.in_combat(state):
        return view
    buying = [
        {
            "id": i.item_id,
            "label": system.item_label(i.item_id),
            "price": system.money_label(i.price),
            "affordable": purse >= i.price,
            "facts": system.item_facts(state, character_id, i.item_id),
        }
        for i in shop.items
    ]
    selling = []
    for item_id, (quantity, equipped) in system.inventory(state, character_id).items():
        price = sell_price(system, item_id)
        if price and not (equipped and quantity == 1):
            label = system.item_label(item_id)
            selling.append(
                {
                    "id": item_id,
                    "label": label,
                    "price": system.money_label(price),
                    "facts": system.item_facts(state, character_id, item_id),
                }
            )
    view["shop"] = {"name": shop.name, "buy": buying, "sell": selling}
    return view


def gm_lines(state: GameState) -> list[str]:
    """Bourses et boutique, pour l'état de la partie dans le prompt du MJ."""
    system = rules_for(state)
    purses = ", ".join(
        f"{c.name} {system.money_label(state.purses.get(c.character_id, 0))}"
        for c in system.characters(state)
    )
    lines = [f"Bourses : {purses or 'aucune'}."]
    if state.shop is not None:
        stock = ", ".join(
            f"{system.item_label(i.item_id)} [{i.item_id}] {system.money_label(i.price)}"
            for i in state.shop.items
        )
        lines.append(f"Boutique ouverte « {state.shop.name} » : {stock}.")
    return lines
