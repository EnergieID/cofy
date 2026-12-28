import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")

LOGGER = logging.getLogger(__name__)


def retry(
    func: Callable[[], T],
    *,
    what: str,
    attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
    retry_if: Callable[[BaseException], bool] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call `func`, retrying with exponential backoff and jitter while it raises a retryable error.

    Only exceptions in `retry_on` are caught, and `retry_if` can veto a retry (a 4xx answer, say, won't get
    better by trying again). When the attempts run out, the last error is raised as it was, without waiting
    first. `sleep` is injectable for tests.
    """
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    attempt = 1
    while True:
        try:
            return func()
        except retry_on as exc:
            if not _retryable(exc, retry_if, attempt, attempts):
                raise
            delay = _backoff(attempt - 1, base_delay, max_delay)
            LOGGER.warning("%s failed (attempt %d/%d), retrying in %.1fs: %s", what, attempt, attempts, delay, exc)
            sleep(delay)
            attempt += 1


async def aretry(
    func: Callable[[], Awaitable[T]],
    *,
    what: str,
    attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
    retry_if: Callable[[BaseException], bool] | None = None,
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
            if not _retryable(exc, retry_if, attempt, attempts):
                raise
            delay = _backoff(attempt - 1, base_delay, max_delay)
            LOGGER.warning("%s failed (attempt %d/%d), retrying in %.1fs: %s", what, attempt, attempts, delay, exc)
            await sleep(delay)
            attempt += 1


def _retryable(
    exc: BaseException, retry_if: Callable[[BaseException], bool] | None, attempt: int, attempts: int
) -> bool:
    """Whether to try again after *attempt* failed: the error must pass `retry_if` and an attempt must remain."""
    if retry_if is not None and not retry_if(exc):
        return False
    return attempt < attempts


def _backoff(attempt: int, base_delay: float, max_delay: float) -> float:
    """Full jitter over the exponential delay: uniform in [0, min(max_delay, base_delay * 2**attempt)]."""
    return random.uniform(0, min(max_delay, base_delay * 2**attempt))


def is_transient(exc: BaseException) -> bool:
    """Whether retrying could help: a failure without an answer (connect, timeout, DNS), or a 5xx/429 one.

    Works for any HTTP library's error with a `response.status_code` (requests, httpx); a 4xx won't get better.
    """
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status is not None:
        return status >= 500 or status == 429
    return True
