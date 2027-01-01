"""Independent recovery loop. Also runs when Redis or Celery is unavailable."""

import logging
import time

from redis import Redis

from .lifecycle import reserve
from .tasks import BROKER, execute

log = logging.getLogger(__name__)
HEARTBEAT = "risklens:dispatcher"


def broker() -> Redis:
    return Redis.from_url(BROKER, socket_connect_timeout=1, socket_timeout=1)


def dispatch_once() -> bool:
    run_id = reserve()
    if run_id:
        execute.apply_async(args=[run_id], expires=60, retry=False)
    return bool(run_id)


def main() -> None:
    redis = broker()
    while True:
        try:
            sent = dispatch_once()
            redis.set(HEARTBEAT, "ok", ex=20)
            time.sleep(0.1 if sent else 1)
        except Exception as exc:
            log.warning("Dispatch unavailable (%s), retrying", type(exc).__name__)
            time.sleep(2)


if __name__ == "__main__":
    main()
