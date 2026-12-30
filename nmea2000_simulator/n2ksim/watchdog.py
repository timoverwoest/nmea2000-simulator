"""Protection of the computer: stops the traffic when it costs too much."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
import logging
import time

_LOGGER = logging.getLogger(__name__)

# Home Assistant and its other apps need the rest. Normal use is below 5 %.
MAX_CPU_PERCENT = 50
_SAMPLE_SECONDS = 1
_SAMPLES = 10


class Watchdog:
    """Measures the processor time of the app, as a percentage of one core."""

    def __init__(self, stop_traffic: Callable[[], None]) -> None:
        """Initialize with the function which stops the traffic."""
        self._stop_traffic = stop_traffic
        self._samples: deque[float] = deque(maxlen=_SAMPLES)
        self.tripped = False

    @property
    def cpu(self) -> float:
        """Return the average over the last seconds."""
        return sum(self._samples) / len(self._samples) if self._samples else 0.0

    async def run(self) -> None:
        """Measure until cancelled."""
        while True:
            wall, used = time.monotonic(), time.process_time()
            await asyncio.sleep(_SAMPLE_SECONDS)
            elapsed = time.monotonic() - wall
            self.add((time.process_time() - used) / elapsed * 100)

    def add(self, percent: float) -> None:
        """Process a sample; a short peak is harmless."""
        self._samples.append(percent)
        if len(self._samples) < _SAMPLES or self.cpu <= MAX_CPU_PERCENT:
            return
        _LOGGER.error(
            "The app used %.0f%% of a processor core: sending and receiving are off",
            self.cpu,
        )
        self._samples.clear()
        self.tripped = True
        self._stop_traffic()
