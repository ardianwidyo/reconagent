"""One shared background worker, so demo operations never overlap."""

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

_LOG = logging.getLogger("reconagent.demo")


class DemoWorker:
    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="recon-demo")

    def submit[T](self, fn: Callable[[], T], *, context: str) -> Future[T]:
        future = self._pool.submit(fn)
        future.add_done_callback(lambda done: _log_failure(done, context))
        return future


def _log_failure(future: Future, context: str) -> None:
    error = future.exception()
    if error is not None:
        _LOG.error("demo task %s failed: %s", context, error, exc_info=error)
