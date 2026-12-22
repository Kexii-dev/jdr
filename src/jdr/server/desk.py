"""Fait jouer le MJ IA dans un salon, un tour à la fois.

Les paroles des joueurs sont enregistrées tout de suite ; si le MJ est déjà
en train de répondre, elles seront traitées au tour suivant. Chaque outil
du MJ s'exécute sous le verrou du salon, comme les commandes des joueurs.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from fastapi.concurrency import run_in_threadpool

from jdr.core.game import GameService
from jdr.gm.orchestrator import GameMaster, Trigger
from jdr.server.hub import Hub

log = logging.getLogger(__name__)


class GmDesk:
    def __init__(self, gm: GameMaster | None, hub: Hub, service: GameService) -> None:
        self.gm = gm
        self.hub = hub
        self.service = service
        self.queued: dict[str, list[Trigger]] = {}
        self.tasks: set[asyncio.Task[None]] = set()
        self.running: dict[str, asyncio.Task[None]] = {}
        hub.gm_enabled = gm is not None

    @property
    def enabled(self) -> bool:
        return self.gm is not None

    def request(self, code: str, trigger: Trigger) -> None:
        if self.gm is None:
            return
        queue = self.queued.setdefault(code, [])
        if trigger not in queue:
            queue.append(trigger)
        if code in self.hub.gm_busy:
            return
        self.hub.gm_busy.add(code)
        task = asyncio.create_task(self._work(code))
        self.tasks.add(task)
        self.running[code] = task
        task.add_done_callback(self._done)

    def _done(self, task: asyncio.Task[None]) -> None:
        self.tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("Tour du MJ en échec", exc_info=task.exception())

    async def stop(self, code: str) -> None:
        """Interrompt le MJ dans ce salon (partie supprimée) : plus aucun appel à Claude."""
        self.queued.pop(code, None)
        task = self.running.get(code)
        if task is not None:
            task.cancel()
            await asyncio.wait([task])

    async def _run(self, fn: Callable[[], Any]) -> Any:
        async with self.hub.lock:
            return await run_in_threadpool(fn)

    async def _work(self, code: str) -> None:
        assert self.gm is not None
        try:
            await self.hub.broadcast(self.service, code)
            while self.queued.get(code):
                trigger = self.queued[code].pop(0)
                await self.gm.play(
                    self.service,
                    code,
                    trigger,
                    self._run,
                    lambda: self.hub.broadcast(self.service, code),
                )
        finally:
            self.hub.gm_busy.discard(code)
            self.queued.pop(code, None)
            self.running.pop(code, None)
            await self.hub.broadcast(self.service, code)

    async def drain(self) -> None:
        """Attend la fin des tours en cours (tests, arrêt du serveur)."""
        while self.tasks:
            await asyncio.gather(*list(self.tasks), return_exceptions=True)
