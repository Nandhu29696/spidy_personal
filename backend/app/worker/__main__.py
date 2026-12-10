"""`python -m app.worker`: the worker as its own process (ADR 0012).
Same image and database as the API; stop with Ctrl+C or SIGTERM."""

import asyncio
import logging
import signal

from app.core.config import check_data_key, get_settings
from app.db.session import get_worker_session_factory
from app.worker.runner import run_forever


async def main() -> None:
    settings = get_settings()
    check_data_key(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # Windows: Ctrl+C raises KeyboardInterrupt instead
            pass
    await run_forever(get_worker_session_factory(), poll_seconds=settings.worker_poll_seconds, stop=stop)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
