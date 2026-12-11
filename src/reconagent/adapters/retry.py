"""Bounded retry with exponential backoff for transient errors."""

import logging
import time
from collections.abc import Callable

MAX_ATTEMPTS = 3
BASE_DELAY_SECONDS = 1.0
_logger = logging.getLogger("reconagent")


def call_with_retry[T](
    operation: Callable[[], T],
    is_transient: Callable[[Exception], bool],
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return operation()
        except Exception as error:
            if attempt == MAX_ATTEMPTS or not is_transient(error):
                raise
            _logger.warning("transient error, retry %s: %s", attempt, type(error).__name__)
            sleep(BASE_DELAY_SECONDS * 2 ** (attempt - 1))
    raise AssertionError("unreachable")
