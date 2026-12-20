"""Lance le serveur : http, et https en plus si JDR_HTTPS_PORT est défini.

Les deux ports servent la même application (mêmes salons, mêmes WebSockets).
Usage : python -m jdr.serve
"""

import asyncio
import logging
from pathlib import Path

import uvicorn

from jdr.config import get_settings
from jdr.main import app
from jdr.tls import ensure_certificate

log = logging.getLogger("jdr")


async def main() -> None:
    settings = get_settings()
    configs = [uvicorn.Config(app, host="0.0.0.0", port=settings.port)]
    if settings.https_port:
        cert, key = ensure_certificate(Path(settings.cert_dir), settings.https_hosts)
        configs.append(
            uvicorn.Config(
                app,
                host="0.0.0.0",
                port=settings.https_port,
                ssl_certfile=str(cert),
                ssl_keyfile=str(key),
            )
        )
        log.warning("Salon aussi servi en https sur le port %s", settings.https_port)
    await asyncio.gather(*(uvicorn.Server(c).serve() for c in configs))


if __name__ == "__main__":
    asyncio.run(main())
