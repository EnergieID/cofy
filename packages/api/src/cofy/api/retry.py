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
    better by trying again). The last error is raised once the attempts run out. `sleep` is injectable for tests.
    """
    for attempt in range(attempts):
        try:
            return func()
        except retry_on as exc:
            if retry_if is not None and not retry_if(exc):
                raise
            if attempt == attempts - 1:
                raise
            delay = _backoff(attempt, base_delay, max_delay)
            LOGGER.warning("%s failed (attempt %d/%d), retrying in %.1fs: %s", what, attempt + 1, attempts, delay, exc)
            sleep(delay)
    raise AssertionError("unreachable")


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
    for attempt in range(attempts):
        try:
            return await func()
        except retry_on as exc:
            if retry_if is not None and not retry_if(exc):
                raise
            if attempt == attempts - 1:
                raise
            delay = _backoff(attempt, base_delay, max_delay)
            LOGGER.warning("%s failed (attempt %d/%d), retrying in %.1fs: %s", what, attempt + 1, attempts, delay, exc)
            await sleep(delay)
    raise AssertionError("unreachable")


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
