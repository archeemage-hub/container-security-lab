"""Wait for the read-only application path rather than Pod readiness alone."""
from __future__ import annotations

import time
from collections.abc import Callable


class ReadinessTimeout(TimeoutError):
    def __init__(self, samples: list[dict]):
        super().__init__("The application path did not produce three consecutive HTTP 200 replies.")
        self.samples = samples


def wait_for_application(fetch: Callable[[], dict], timeout: float = 60,
                         clock: Callable[[], float] = time.monotonic,
                         pause: Callable[[float], None] = time.sleep) -> list[dict]:
    deadline = clock() + timeout
    samples = []
    consecutive = 0
    while clock() < deadline:
        reply = fetch()
        samples.append(reply)
        ready = reply.get("reachable") is True and reply.get("status") == 200
        consecutive = consecutive + 1 if ready else 0
        if consecutive == 3:
            return samples
        pause(0.5)
    raise ReadinessTimeout(samples)
