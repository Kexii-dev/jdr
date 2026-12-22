"""Coût des appels à Claude, estimé avec les tarifs publics et écrit dans les logs.

Les tokens viennent de la réponse de l'API (`usage`). Le montant est indicatif :
la facture de la console Anthropic fait foi.
"""

import logging
from dataclasses import dataclass
from threading import Lock
from typing import Any

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Price:
    """Dollars par million de tokens (écriture en cache : durée de 5 minutes)."""

    fresh: float
    cache_write: float
    cache_read: float
    output: float


# https://platform.claude.com/docs/en/about-claude/pricing (décembre 2026)
OPUS = Price(4.0, 5.0, 0.20, 20.0)
SONNET = Price(2.0, 2.5, 0.10, 10.0)
HAIKU = Price(0.10, 0.125, 0.01, 0.50)  # prompts jusqu'à 100 000 tokens
PRICES = {
    "claude-opus-5-6": OPUS,
    "claude-opus-5-5": OPUS,
    "claude-sonnet-5-6": SONNET,
    "claude-sonnet-5-5": SONNET,
    "claude-haiku-5-5": HAIKU,
}


@dataclass
class Usage:
    """Tokens et coût d'un ou plusieurs appels. `cost` vaut None si un tarif est inconnu."""

    calls: int = 0
    fresh: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0
    cost: float | None = 0.0

    def add(self, response: Any, model: str) -> None:
        """Ajoute un appel. `model` sert si la réponse ne dit pas quel modèle a répondu."""
        usage = getattr(response, "usage", None)
        if usage is None:
            return

        def count(key: str) -> int:
            return getattr(usage, key, None) or 0

        fresh, output = count("input_tokens"), count("output_tokens")
        write, read = count("cache_creation_input_tokens"), count("cache_read_input_tokens")
        self.calls += 1
        self.fresh += fresh
        self.cache_write += write
        self.cache_read += read
        self.output += output
        price = PRICES.get(getattr(response, "model", None) or model)
        if price is None or self.cost is None:
            self.cost = None
            return
        self.cost += (
            fresh * price.fresh
            + write * price.cache_write
            + read * price.cache_read
            + output * price.output
        ) / 1_000_000


class CostMeter:
    """Écrit le coût de chaque tour et garde le total depuis le démarrage du serveur."""

    def __init__(self) -> None:
        self.total = 0.0
        self._lock = Lock()  # le MJ et les monstres jouent dans des fils différents

    def report(self, who: str, usage: Usage) -> None:
        if usage.calls == 0:
            return
        with self._lock:
            self.total += usage.cost or 0.0
            total = self.total
        cost = "tarif inconnu" if usage.cost is None else f"≈ {usage.cost:.4f} $"
        log.info(
            "%s : %s (%d appel(s) ; entrée %d, cache écrit %d, cache lu %d, sortie %d) ; "
            "total depuis le démarrage ≈ %.2f $",
            who,
            cost,
            usage.calls,
            usage.fresh,
            usage.cache_write,
            usage.cache_read,
            usage.output,
            total,
        )
