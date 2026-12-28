import pytest

from cofy.api import aretry, retry


class Transient(Exception):
    pass


class Permanent(Exception):
    pass


def test_returns_the_result_without_retrying():
    calls = []

    def func():
        calls.append(1)
        return "ok"

    assert retry(func, what="test") == "ok"
    assert len(calls) == 1


def test_retries_while_the_error_is_retryable():
    calls = []

    def func():
        calls.append(1)
        if len(calls) < 3:
            raise Transient("boom")
        return "ok"

    sleeps = []
    assert retry(func, what="test", attempts=3, retry_on=(Transient,), sleep=sleeps.append) == "ok"
    assert len(calls) == 3
    assert len(sleeps) == 2


def test_raises_the_last_error_when_the_attempts_run_out():
    calls = []

    def func():
        calls.append(1)
        raise Transient("boom")

    with pytest.raises(Transient, match="boom"):
        retry(func, what="test", attempts=3, retry_on=(Transient,), sleep=lambda _: None)
    assert len(calls) == 3


def test_does_not_catch_exceptions_outside_retry_on():
    calls = []

    def func():
        calls.append(1)
        raise Permanent("no")

    with pytest.raises(Permanent):
        retry(func, what="test", attempts=3, retry_on=(Transient,), sleep=lambda _: None)
    assert len(calls) == 1


def test_retry_if_can_veto_a_retry():
    calls = []

    def func():
        calls.append(1)
        raise Transient("not this time")

    with pytest.raises(Transient):
        retry(func, what="test", attempts=3, retry_on=(Transient,), retry_if=lambda _: False, sleep=lambda _: None)
    assert len(calls) == 1


def test_the_backoff_grows_exponentially_up_to_max_delay():
    def func():
        raise Transient("boom")

    sleeps = []
    with pytest.raises(Transient):
        retry(func, what="test", attempts=4, base_delay=2.0, max_delay=5.0, retry_on=(Transient,), sleep=sleeps.append)
    assert len(sleeps) == 3
    assert 0 <= sleeps[0] <= 2.0
    assert 0 <= sleeps[1] <= 4.0
    assert 0 <= sleeps[2] <= 5.0  # 8s capped at max_delay


@pytest.mark.asyncio
async def test_aretry_retries_a_coroutine():
    calls = []

    async def func():
        calls.append(1)
        if len(calls) < 2:
            raise Transient("boom")
        return "ok"

    sleeps = []

    async def fake_sleep(delay: float):
        sleeps.append(delay)

    assert await aretry(func, what="test", attempts=3, retry_on=(Transient,), sleep=fake_sleep) == "ok"
    assert len(calls) == 2
    assert len(sleeps) == 1


@pytest.mark.asyncio
async def test_aretry_raises_the_last_error_when_the_attempts_run_out():
    async def func():
        raise Transient("boom")

    async def fake_sleep(delay: float):
        pass

    with pytest.raises(Transient):
        await aretry(func, what="test", attempts=2, retry_on=(Transient,), sleep=fake_sleep)
