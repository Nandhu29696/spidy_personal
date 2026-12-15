"""`python -m app.worker`: the worker as its own process (ADR 0012).
Same image and database as the API; stop with Ctrl+C or SIGTERM."""

import asyncio
import logging
import signal

from app.core.bus import get_bus
from app.core.config import check_data_key, check_deployment, get_settings
from app.core.safe_errors import install_safe_logging
from app.db.session import get_worker_session_factory
from app.worker.runner import run_forever


async def main() -> None:
    settings = get_settings()
    check_data_key(settings)
    check_deployment(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # Windows: Ctrl+C raises KeyboardInterrupt instead
            pass
    bus = get_bus()  # None in the default outbox mode (ADR 0047)
    try:
        await run_forever(get_worker_session_factory(), poll_seconds=settings.worker_poll_seconds, stop=stop, bus=bus)
    finally:
        if bus is not None:
            await bus.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if get_settings().environment == "production":
        install_safe_logging()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
