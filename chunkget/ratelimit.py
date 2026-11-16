"""Download rate limiter: a token bucket with debt (plan 002, section 3)."""

import time

from chunkget import config


class RateLimiter:
    """Limit the average speed of reads to ``rate`` bytes per second.

    ``capacity`` is the burst the limiter tolerates: ``burst_seconds`` worth
    of data, and at least one byte. The bucket starts full. ``clock`` and
    ``sleep`` can be replaced so tests do not depend on real time.
    """

    def __init__(
        self,
        rate,
        clock=time.monotonic,
        sleep=time.sleep,
        burst_seconds=config.RATE_BURST_SECONDS,
    ):
        self.rate = rate
        self.capacity = max(1, int(rate * burst_seconds))
        self._clock = clock
        self._sleep = sleep
        self._tokens = self.capacity
        self._last = clock()

    def max_read(self, size):
        """Largest read, up to ``size`` bytes, that fits in one burst."""
        return min(size, self.capacity)
