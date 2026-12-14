"""The single demo lock: Postgres in production, in memory for tests."""

import threading
import uuid
from datetime import datetime, timedelta
from typing import Any, Protocol

import psycopg

from reconagent.domain.demo import DemoLock, LockOperation
from reconagent.errors import DemoBusyError, SourceError


class DemoLockStore(Protocol):
    def acquire(
        self, operation: LockOperation, now: datetime, ttl_seconds: int,
        *, run_id: str | None = None,
    ) -> DemoLock: ...

    def release(self, holder: str) -> None: ...

    def status(self, now: datetime) -> DemoLock | None: ...

    def holder_row(self) -> DemoLock | None:
        """The stored lock even when it has expired (for health checks)."""
        ...

    def force_release(self) -> None: ...

    def log(self, operation: LockOperation, at: datetime) -> None:
        """Record that a rate-limited operation was accepted."""
        ...

    def usage(
        self, operations: tuple[LockOperation, ...], since: datetime
    ) -> tuple[int, datetime | None]:
        """How many were accepted since `since`, and when the oldest of them was."""
        ...


def _new_lock(
    operation: LockOperation, now: datetime, ttl_seconds: int, run_id: str | None
) -> DemoLock:
    return DemoLock(
        holder=uuid.uuid4().hex, operation=operation, run_id=run_id,
        acquired_at=now, expires_at=now + timedelta(seconds=ttl_seconds),
    )


def _busy(held: DemoLock) -> DemoBusyError:
    return DemoBusyError(
        f"demo is busy (operation: {held.operation}) until {held.expires_at.isoformat()}"
    )


class MemoryDemoLock:
    def __init__(self) -> None:
        self._held: DemoLock | None = None
        self._guard = threading.Lock()
        self._events: tuple[tuple[LockOperation, datetime], ...] = ()

    def acquire(
        self, operation: LockOperation, now: datetime, ttl_seconds: int,
        *, run_id: str | None = None,
    ) -> DemoLock:
        with self._guard:
            if self._held is not None and self._held.expires_at >= now:
                raise _busy(self._held)
            self._held = _new_lock(operation, now, ttl_seconds, run_id)
            return self._held

    def release(self, holder: str) -> None:
        with self._guard:
            if self._held is not None and self._held.holder == holder:
                self._held = None

    def status(self, now: datetime) -> DemoLock | None:
        held = self._held
        return held if held is not None and held.expires_at >= now else None

    def holder_row(self) -> DemoLock | None:
        return self._held

    def force_release(self) -> None:
        with self._guard:
            self._held = None

    def log(self, operation: LockOperation, at: datetime) -> None:
        with self._guard:
            self._events = (*self._events, (operation, at))

    def usage(
        self, operations: tuple[LockOperation, ...], since: datetime
    ) -> tuple[int, datetime | None]:
        moments = [at for name, at in self._events if name in operations and at >= since]
        return len(moments), min(moments, default=None)


class PostgresDemoLock:
    """One row in `recon.demo_lock`; the conditional UPDATE is the whole mutual exclusion."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def acquire(
        self, operation: LockOperation, now: datetime, ttl_seconds: int,
        *, run_id: str | None = None,
    ) -> DemoLock:
        lock = _new_lock(operation, now, ttl_seconds, run_id)
        claimed = self._execute(
            "UPDATE recon.demo_lock SET holder = %s, operation = %s, run_id = %s, "
            "acquired_at = %s, expires_at = %s "
            "WHERE id = 1 AND (holder IS NULL OR expires_at < %s) RETURNING holder",
            (lock.holder, operation, run_id, lock.acquired_at, lock.expires_at, now),
        )
        if claimed is not None:
            return lock
        held = self.status(now)
        if held is None:
            raise DemoBusyError("demo lock is not available; run `recon db init` if this persists")
        raise _busy(held)

    def release(self, holder: str) -> None:
        self._execute(
            "UPDATE recon.demo_lock SET holder = NULL, operation = NULL, run_id = NULL, "
            "acquired_at = NULL, expires_at = NULL WHERE id = 1 AND holder = %s "
            "RETURNING id",
            (holder,),
        )

    def status(self, now: datetime) -> DemoLock | None:
        held = self.holder_row()
        return held if held is not None and held.expires_at >= now else None

    def holder_row(self) -> DemoLock | None:
        row = self._execute(
            "SELECT holder, operation, run_id, acquired_at, expires_at FROM recon.demo_lock "
            "WHERE id = 1 AND holder IS NOT NULL",
            (),
        )
        if row is None:
            return None
        fields = ("holder", "operation", "run_id", "acquired_at", "expires_at")
        return DemoLock(**dict(zip(fields, row, strict=True)))

    def force_release(self) -> None:
        self._execute(
            "UPDATE recon.demo_lock SET holder = NULL, operation = NULL, run_id = NULL, "
            "acquired_at = NULL, expires_at = NULL WHERE id = 1 RETURNING id",
            (),
        )

    def log(self, operation: LockOperation, at: datetime) -> None:
        self._execute(
            "INSERT INTO recon.demo_event (operation, at) VALUES (%s, %s) RETURNING at",
            (operation, at),
        )

    def usage(
        self, operations: tuple[LockOperation, ...], since: datetime
    ) -> tuple[int, datetime | None]:
        row = self._execute(
            "SELECT COUNT(*), MIN(at) FROM recon.demo_event "
            "WHERE operation = ANY(%s) AND at >= %s",
            (list(operations), since),
        )
        return (0, None) if row is None else (row[0], row[1])

    def _execute(self, sql: str, params: tuple[Any, ...]) -> tuple | None:
        try:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()
        except Exception as error:
            raise SourceError(f"demo lock failed: {error}") from error
