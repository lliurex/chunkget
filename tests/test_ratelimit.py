from chunkget import config
from chunkget.ratelimit import RateLimiter

MIB = 1024 * 1024


def test_capacity_is_one_burst_window_of_the_rate():
    assert RateLimiter(1000).capacity == 1000 * config.RATE_BURST_SECONDS


def test_capacity_follows_a_custom_burst_window():
    assert RateLimiter(1000, burst_seconds=0.05).capacity == 50
    assert RateLimiter(1000, burst_seconds=2).capacity == 2000


def test_capacity_is_at_least_one_byte():
    assert RateLimiter(1, burst_seconds=0.05).capacity == 1


def test_max_read_with_one_byte_per_second_reads_byte_by_byte():
    assert RateLimiter(1).max_read(MIB) == 1


def test_max_read_is_capped_by_the_capacity():
    assert RateLimiter(1000, burst_seconds=1).max_read(5000) == 1000


def test_max_read_does_not_reduce_a_smaller_request():
    assert RateLimiter(1000, burst_seconds=1).max_read(300) == 300


def test_max_read_does_not_cut_reads_with_a_huge_rate():
    limiter = RateLimiter(999999999 * MIB)
    assert limiter.max_read(MIB) == MIB


def test_creating_the_limiter_does_not_sleep_or_need_the_real_clock():
    calls = []
    RateLimiter(1000, clock=lambda: 0.0, sleep=calls.append)
    assert calls == []


class FakeTime:
    """A clock whose ``sleep`` advances it, so nothing really waits."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make_limiter(rate, fake, **kwargs):
    return RateLimiter(rate, clock=fake.clock, sleep=fake.sleep, **kwargs)


def test_consuming_the_whole_capacity_does_not_sleep():
    fake = FakeTime()
    limiter = make_limiter(1000, fake)
    limiter.consume(limiter.capacity)
    assert fake.sleeps == []


def test_consuming_beyond_the_capacity_sleeps_the_debt():
    fake = FakeTime()
    limiter = make_limiter(1000, fake)
    limiter.consume(1000)
    limiter.consume(500)
    assert fake.sleeps == [0.5]


def test_time_slept_is_recovered_by_the_next_consume():
    fake = FakeTime()
    limiter = make_limiter(1000, fake)
    limiter.consume(1000)
    limiter.consume(500)  # sleeps 0.5 s: the debt is paid
    limiter.consume(250)
    assert fake.sleeps == [0.5, 0.25]


def test_elapsed_time_refills_the_bucket():
    fake = FakeTime()
    limiter = make_limiter(1000, fake)
    limiter.consume(1000)
    fake.now += 0.5  # 500 bytes of credit
    limiter.consume(500)
    assert fake.sleeps == []


def test_ten_thousand_bytes_take_what_the_rate_allows():
    fake = FakeTime()
    limiter = make_limiter(1000, fake)
    for _ in range(40):
        limiter.consume(250)
    # 10 000 bytes at 1000 B/s, minus the 1000 bytes of the initial burst.
    assert fake.now == 10 - 1
    assert sum(fake.sleeps) == fake.now


def test_consume_only_uses_the_injected_sleep(monkeypatch):
    import time

    def fail(seconds):
        raise AssertionError("the real sleep was called")

    monkeypatch.setattr(time, "sleep", fail)
    fake = FakeTime()
    limiter = make_limiter(10, fake)
    limiter.consume(100)
    assert fake.sleeps == [9.0]


# Properties P1 to P5 of plan 002, section 3.


def test_p2_a_long_pause_does_not_build_up_credit():
    fake = FakeTime()
    limiter = make_limiter(1000, fake)
    limiter.consume(1000)
    fake.now += 60  # a network cut, a retry wait...
    limiter.consume(limiter.capacity)
    assert fake.sleeps == []  # one burst of credit is available
    limiter.consume(1)
    assert fake.sleeps == [0.001]  # but no more than one


def test_p2_a_pause_longer_than_the_window_gives_the_same_credit_as_the_window():
    short, long = FakeTime(), FakeTime()
    limiters = [make_limiter(1000, short), make_limiter(1000, long)]
    for limiter in limiters:
        limiter.consume(1000)
    short.now += 1
    long.now += 3600
    for limiter in limiters:
        limiter.consume(3000)
    assert short.sleeps == long.sleeps == [2.0]


def test_p3_a_download_that_fits_in_the_capacity_never_sleeps():
    fake = FakeTime()
    limiter = make_limiter(1000, fake)
    for size in (100, 200, 300, 399):
        limiter.consume(size)
    assert fake.sleeps == []


def test_p3_a_huge_rate_never_sleeps():
    fake = FakeTime()
    limiter = make_limiter(999999999 * MIB, fake)
    for _ in range(100):
        limiter.consume(MIB)
    assert fake.sleeps == []


def test_p4_no_wait_is_longer_than_the_burst_window():
    import random

    rng = random.Random(1234)
    for burst_seconds in (1, 0.05, 3):
        fake = FakeTime()
        limiter = make_limiter(1000, fake, burst_seconds=burst_seconds)
        for _ in range(500):
            fake.now += rng.choice((0, 0, 0.001, 0.2, 5))
            limiter.consume(rng.randint(1, limiter.capacity))
        assert fake.sleeps
        assert max(fake.sleeps) <= burst_seconds + 1e-9


def test_p5_only_the_injected_clock_is_used(monkeypatch):
    import time

    def fail():
        raise AssertionError("the wall clock was read")

    monkeypatch.setattr(time, "time", fail)
    fake = FakeTime()
    limiter = make_limiter(1000, fake)
    for _ in range(10):
        limiter.consume(500)
    assert fake.now > 0


def test_p5_the_default_clock_is_monotonic():
    import time

    limiter = RateLimiter(1000)
    assert limiter._clock is time.monotonic
    assert limiter._sleep is time.sleep


def test_p5_a_clock_that_does_not_move_never_gives_credit():
    sleeps = []
    limiter = RateLimiter(1000, clock=lambda: 5.0, sleep=sleeps.append)
    limiter.consume(1000)
    limiter.consume(500)
    limiter.consume(500)
    assert sleeps == [0.5, 1.0]  # the debt grows, nothing is forgiven


def test_p1_average_never_exceeds_the_rate_plus_one_burst():
    import random

    rng = random.Random(42)
    for rate, burst_seconds in ((1000, 1), (37, 1), (5000, 0.05)):
        fake = FakeTime()
        limiter = make_limiter(rate, fake, burst_seconds=burst_seconds)
        total = 0
        for _ in range(1000):
            fake.now += rng.choice((0, 0, 0, 0.01, 0.5, 20))
            n = rng.randint(1, limiter.capacity)
            limiter.consume(n)
            total += n
            assert total <= rate * fake.now + limiter.capacity + 1e-6
