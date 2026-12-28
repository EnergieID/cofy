import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")

LOGGER = logging.getLogger(__name__)

# the defaults of retry/aretry, shared by all sources
DEFAULT_ATTEMPTS = 3
DEFAULT_BASE_DELAY = 2.0  # seconds, doubling per attempt


def is_transient(exc: BaseException) -> bool:
    """Whether retrying could help: a failure without an answer (connect, timeout, DNS), or a 5xx/429 one.

    Works for any HTTP library's error with a `response.status_code` (requests, httpx); a 4xx won't get better.
    """
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status is not None:
        return status >= 500 or status == 429
    return True


def retry(
    func: Callable[[], T],
    *,
    what: str,
    attempts: int = DEFAULT_ATTEMPTS,
    base_delay: float = DEFAULT_BASE_DELAY,
    max_delay: float = 30.0,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
    retry_if: Callable[[BaseException], bool] = is_transient,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call `func`, retrying with exponential backoff and jitter while it raises a retryable error.

    `retry_on` is the HTTP library's base exception (requests.RequestException, httpx.HTTPError); `retry_if`
    (is_transient by default) can veto a retry — a 4xx answer, say, won't get better by trying again. When the
    attempts run out, the last error is raised as it was, without waiting first. `sleep` is injectable for tests.
    """
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    attempt = 1
    while True:
        try:
            return func()
        except retry_on as exc:
            delay = _next_delay(exc, what, attempt, attempts, base_delay, max_delay, retry_if)
            if delay is None:
                raise
            sleep(delay)
            attempt += 1


async def aretry(
    func: Callable[[], Awaitable[T]],
    *,
    what: str,
    attempts: int = DEFAULT_ATTEMPTS,
    base_delay: float = DEFAULT_BASE_DELAY,
    max_delay: float = 30.0,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
    retry_if: Callable[[BaseException], bool] = is_transient,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """`retry` for a coroutine function; `sleep` awaits the backoff."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    attempt = 1
    while True:
        try:
            return await func()
        except retry_on as exc:
            delay = _next_delay(exc, what, attempt, attempts, base_delay, max_delay, retry_if)
            if delay is None:
                raise
            await sleep(delay)
            attempt += 1


def _next_delay(
    exc: BaseException,
    what: str,
    attempt: int,
    attempts: int,
    base_delay: float,
    max_delay: float,
    retry_if: Callable[[BaseException], bool],
) -> float | None:
    """The backoff before the next attempt, logging the failure; None when the error must be raised instead
    (vetoed by `retry_if`, or no attempts left)."""
    if not retry_if(exc) or attempt >= attempts:
        return None
    delay = _backoff(attempt - 1, base_delay, max_delay)
    LOGGER.warning("%s failed (attempt %d/%d), retrying in %.1fs: %s", what, attempt, attempts, delay, exc)
    return delay


def _backoff(attempt: int, base_delay: float, max_delay: float) -> float:
    """Full jitter over the exponential delay: uniform in [0, min(max_delay, base_delay * 2**attempt)]."""
    return random.uniform(0, min(max_delay, base_delay * 2**attempt))
