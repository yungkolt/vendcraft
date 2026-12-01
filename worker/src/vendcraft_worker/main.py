"""Entry point: ``vendcraft-worker``. Stops cleanly on SIGTERM/SIGINT after the current job."""

import logging
import signal
import threading
from types import FrameType

from sqlalchemy import create_engine

from vendcraft_worker.config import WorkerSettings
from vendcraft_worker.queue import PostgresJobQueue
from vendcraft_worker.runner import Worker


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    settings = WorkerSettings()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    worker = Worker(PostgresJobQueue(engine), settings)

    stop = threading.Event()

    def _request_stop(signum: int, _frame: FrameType | None) -> None:
        logging.getLogger(__name__).info("received signal %d, finishing current job", signum)
        stop.set()

    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    worker.run_forever(stop)
    engine.dispose()


if __name__ == "__main__":
    main()
