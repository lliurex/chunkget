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

    def consume(self, n):
        """Account for ``n`` bytes just read, sleeping if the rate is exceeded.

        The balance is refilled with the time elapsed (up to ``capacity``, so
        idle time never builds up more than one burst of credit) and then
        reduced by ``n``. A negative balance is a debt that is paid by
        sleeping; the sleeping time is recovered by the next call.
        """
        now = self._clock()
        self._tokens = min(
            self.capacity, self._tokens + (now - self._last) * self.rate
        )
        self._last = now
        self._tokens -= n
        if self._tokens < 0:
            self._sleep(-self._tokens / self.rate)
