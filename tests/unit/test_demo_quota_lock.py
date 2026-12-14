"""One operation at a time, and a bounded number of runs per hour (T040)."""

from datetime import UTC, datetime, timedelta

import pytest

from reconagent.adapters.demo_lock import MemoryDemoLock
from reconagent.domain.demo import DemoQuota
from reconagent.errors import DemoBusyError

NOW = datetime(2026, 12, 14, 8, tzinfo=UTC)
TTL = 300


def test_a_second_holder_waits_until_the_lock_expires():
    lock = MemoryDemoLock()
    first = lock.acquire("run", NOW, TTL, run_id="run_0123456789ab")
    assert first.expires_at == NOW + timedelta(seconds=TTL)
    with pytest.raises(DemoBusyError, match="run"):
        lock.acquire("inject", NOW + timedelta(seconds=299), TTL)
    later = lock.acquire("inject", NOW + timedelta(seconds=301), TTL)
    assert later.holder != first.holder


def test_release_frees_the_lock_only_for_its_holder():
    lock = MemoryDemoLock()
    held = lock.acquire("reset", NOW, TTL)
    lock.release("someone-else")
    assert lock.status(NOW).operation == "reset"
    lock.release(held.holder)
    assert lock.status(NOW) is None
    lock.acquire("run", NOW, TTL)
    lock.force_release()
    assert lock.status(NOW) is None


def test_quota_names_the_retry_time_only_when_used_up():
    oldest = NOW - timedelta(minutes=40)
    open_quota = DemoQuota.from_window(limit=6, used=5, oldest=oldest)
    assert open_quota.retry_after is None and not open_quota.exhausted
    full = DemoQuota.from_window(limit=6, used=6, oldest=oldest)
    assert full.exhausted and full.retry_after == oldest + timedelta(hours=1)
