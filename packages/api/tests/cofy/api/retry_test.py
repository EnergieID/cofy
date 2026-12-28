import pytest

from cofy.api import aretry, is_transient, retry
from cofy.api.retry import DEFAULT_ATTEMPTS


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


class FakeResponse:
    def __init__(self, status_code: int):
        self.status_code = status_code


class FakeHTTPError(Exception):
    def __init__(self, status_code: int | None = None):
        super().__init__("http error")
        if status_code is not None:
            self.response = FakeResponse(status_code)


def test_is_transient():
    assert is_transient(FakeHTTPError(503))
    assert is_transient(FakeHTTPError(599))
    assert is_transient(FakeHTTPError(429))
    assert not is_transient(FakeHTTPError(400))
    assert not is_transient(FakeHTTPError(403))
    assert not is_transient(FakeHTTPError(404))
    # no answer at all: connect failure, timeout, DNS
    assert is_transient(FakeHTTPError())
    assert is_transient(Exception("plain"))


def test_attempts_must_be_at_least_one():
    calls = []

    def func():
        calls.append(1)
        return "ok"

    with pytest.raises(ValueError, match="attempts"):
        retry(func, what="test", attempts=0)
    assert calls == []


def test_the_last_error_is_raised_as_it_was_without_waiting_first():
    error = Transient("boom")
    sleeps = []

    def func():
        raise error

    with pytest.raises(Transient) as caught:
        retry(func, what="test", attempts=3, retry_on=(Transient,), sleep=sleeps.append)
    assert caught.value is error
    assert len(sleeps) == 2  # one wait between attempts, none after the last failure


@pytest.mark.asyncio
async def test_aretry_requires_at_least_one_attempt():
    async def func():
        return "ok"

    with pytest.raises(ValueError, match="attempts"):
        await aretry(func, what="test", attempts=0)


def test_the_defaults_retry_a_transient_error_three_times():
    calls = []

    def func():
        calls.append(1)
        if len(calls) < 3:
            raise Transient("boom")
        return "ok"

    sleeps = []
    assert retry(func, what="test", sleep=sleeps.append) == "ok"
    assert len(calls) == DEFAULT_ATTEMPTS
    assert len(sleeps) == DEFAULT_ATTEMPTS - 1


def test_the_default_retry_if_vetoes_a_4xx_answer():
    calls = []

    def func():
        calls.append(1)
        raise FakeHTTPError(403)

    with pytest.raises(FakeHTTPError):
        retry(func, what="test", sleep=lambda _: None)
    assert len(calls) == 1
