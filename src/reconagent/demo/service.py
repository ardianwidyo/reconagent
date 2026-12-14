"""Operations behind the demo page. The page never talks to a backend directly."""

import logging
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from reconagent.adapters.demo_lock import DemoLockStore, MemoryDemoLock
from reconagent.adapters.github_issues import GitHubIssues
from reconagent.adapters.ports import RunStore, TruthStore, WarehouseWriter
from reconagent.agents.service import AgentDependencies, new_run_id, start_run
from reconagent.demo.worker import DemoWorker
from reconagent.domain.demo import (
    QUOTA_WINDOW,
    DecisionRequest,
    DemoLock,
    DemoQuota,
    InjectRequest,
    LockOperation,
)
from reconagent.domain.execution import ApprovalSource, ExecutionRecord
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.runs import LABEL_VISIBLE_STATUSES, RunRecord
from reconagent.domain.scenario import AnomalySpec, ScenarioRecord, ScenarioSpec
from reconagent.domain.transactions import GenerationMeta
from reconagent.errors import QuotaExceededError, ReconError, RunStateError
from reconagent.executor.approval import approve, attach_fingerprint, load_run, reject
from reconagent.executor.service import ExecutorDependencies, execute_run
from reconagent.log import redact
from reconagent.pipeline import extract
from reconagent.pipeline.service import LoadResult, load_scenario
from reconagent.reporter.service import REPORTABLE, ReporterDependencies, report_run

_LOG = logging.getLogger("reconagent.demo")
_RECENT_RUNS = 200
ABANDONED = "proses terhenti; jalankan ulang"
DEFAULT_RUNS_PER_HOUR = 6
DEFAULT_RUNS_PER_DAY = 30
DEFAULT_LOADS_PER_HOUR = 12
DAY = timedelta(days=1)
LOAD_OPERATIONS = ("inject", "reset")
DEFAULT_LOCK_SECONDS = 300


@dataclass(frozen=True)
class DemoDependencies:
    agents: AgentDependencies
    warehouse_writer: WarehouseWriter
    truth: TruthStore
    secrets: tuple[str, ...] = ()
    issues: GitHubIssues | None = None
    lock: DemoLockStore = field(default_factory=MemoryDemoLock)
    runs_per_hour: int = DEFAULT_RUNS_PER_HOUR
    runs_per_day: int = DEFAULT_RUNS_PER_DAY
    loads_per_hour: int = DEFAULT_LOADS_PER_HOUR
    lock_seconds: int = DEFAULT_LOCK_SECONDS


@dataclass(frozen=True)
class RunView:
    run_id: str
    record: RunRecord | None
    truth: ScenarioRecord | None
    busy: bool
    error: str | None


class DemoService:
    def __init__(self, deps: DemoDependencies, worker: DemoWorker) -> None:
        self.deps = deps
        self.worker = worker
        self._tasks: dict[str, Future] = {}
        self._sweep()

    def active_lock(self) -> DemoLock | None:
        return self.deps.lock.status(datetime.now(UTC))

    def quota(self) -> DemoQuota:
        """The tightest run limit: the daily one once it is used up, else the hourly one."""
        daily = self._run_quota(self.deps.runs_per_day, DAY)
        if daily.exhausted:
            return daily
        return self._run_quota(self.deps.runs_per_hour, QUOTA_WINDOW)

    def _run_quota(self, limit: int, window: timedelta) -> DemoQuota:
        used, oldest = self.deps.agents.store.count_demo_runs(datetime.now(UTC) - window)
        return DemoQuota.from_window(limit=limit, used=used, oldest=oldest, window=window)

    def _sweep(self) -> None:
        window = timedelta(
            seconds=self.deps.agents.budget.max_duration_seconds + self.deps.lock_seconds
        )
        try:
            sweep_orphaned_runs(self.deps.agents.store, datetime.now(UTC), window)
        except ReconError as error:
            _LOG.warning("could not close abandoned runs: %s", error)

    def _acquire(self, operation: LockOperation, run_id: str | None = None) -> DemoLock:
        self._sweep()
        return self.deps.lock.acquire(
            operation, datetime.now(UTC), self.deps.lock_seconds, run_id=run_id
        )

    def _queue(self, lock: DemoLock, fn: Callable, context: str) -> Future:
        """Run `fn` on the worker and release the lock however it ends."""

        def _task():
            try:
                return fn()
            finally:
                self.deps.lock.release(lock.holder)

        return self.worker.submit(_task, context=context)

    def inject(self, request: InjectRequest) -> LoadResult:
        return self._limited_load("inject", request.anomalies)

    def reset(self) -> LoadResult:
        """Reload the clean scenario through the normal ETL path."""
        return self._limited_load("reset", ())

    def _limited_load(self, operation: LockOperation, kinds: tuple) -> LoadResult:
        lock = self._acquire(operation)
        try:
            # Counted while holding the lock, so two visitors cannot both take the last slot.
            self._check_load_limit()
            self.deps.lock.log(operation, datetime.now(UTC))
        except ReconError:
            self.deps.lock.release(lock.holder)
            raise
        return self._queue(lock, lambda: self._load(kinds), operation).result()

    def _check_load_limit(self) -> None:
        since = datetime.now(UTC) - QUOTA_WINDOW
        used, oldest = self.deps.lock.usage(LOAD_OPERATIONS, since)
        limit = self.deps.loads_per_hour
        if used >= limit:
            quota = DemoQuota.from_window(limit=limit, used=used, oldest=oldest)
            raise QuotaExceededError(
                f"limit of {limit} data loads per hour reached; try again after "
                f"{quota.retry_after.isoformat()}",
                quota,
            )

    def _load(self, kinds: tuple) -> LoadResult:
        meta = self._source_meta()
        specs = tuple(AnomalySpec(anomaly_type=kind, anomaly_seed=meta.seed) for kind in kinds)
        return load_scenario(
            ScenarioSpec(seed=meta.seed, anomalies=specs),
            self.deps.agents.source, self.deps.warehouse_writer, self.deps.truth,
        )

    def _source_meta(self) -> GenerationMeta:
        meta = extract.fetch_meta(self.deps.agents.source)
        if meta is None:
            raise ReconError("no source data: run `recon data generate` first")
        return meta

    def start(self) -> str:
        """Queue a run over the loaded data and return its id at once."""
        run_id = new_run_id()
        lock = self._acquire("run", run_id)
        try:
            self._check_quota()
            request = self._loaded_range()
        except ReconError:
            self.deps.lock.release(lock.holder)
            raise
        self._tasks[run_id] = self._queue(
            lock, lambda: self._run(run_id, request), f"run {run_id}"
        )
        return run_id

    def _loaded_range(self) -> ProfileRequest:
        """The dates of the loaded data, never something a visitor typed."""
        meta = self._source_meta()
        return ProfileRequest(
            start_date=meta.start_date,
            end_date=meta.start_date + timedelta(days=meta.days - 1),
        )

    def _check_quota(self) -> None:
        quota = self.quota()
        if quota.exhausted:
            raise QuotaExceededError(
                f"limit of {quota.limit} runs per {quota.window_hours} hour(s) reached", quota
            )

    def _run(self, run_id: str, request: ProfileRequest) -> None:
        agents = self.deps.agents
        record = start_run(agents, request, run_id=run_id, origin="demo")
        if record.status == "awaiting_approval":
            attach_fingerprint(agents.store, record, agents.warehouse)

    def decide(self, request: DecisionRequest, *, source: ApprovalSource) -> RunRecord:
        if source != "ui":
            raise RunStateError("the demo page only records decisions made on the page")
        store = self.deps.agents.store
        record, _ = load_run(store, request.run_id)
        if record.origin != "demo":
            raise RunStateError("only runs started from the demo can be decided here")
        now = datetime.now(UTC)
        if request.decision == "reject":
            return reject(store, request.run_id, source, request.reason, now)
        lock = self._acquire("execute", request.run_id)
        try:
            approved = approve(store, request.run_id, source, now)
        except ReconError:
            self.deps.lock.release(lock.holder)
            raise
        self._tasks[request.run_id] = self._queue(
            lock,
            lambda: self._execute_and_report(request.run_id),
            f"execute {request.run_id}",
        )
        return approved

    def _execute_and_report(self, run_id: str) -> None:
        record = execute_run(self._executor(), run_id)
        if record.status not in REPORTABLE:
            return
        agents = self.deps.agents
        reporter = ReporterDependencies(
            store=agents.store, tracer=agents.tracer,
            issues=self.deps.issues, secrets=self.deps.secrets,
        )
        report_run(reporter, run_id)

    def _executor(self) -> ExecutorDependencies:
        agents = self.deps.agents
        return ExecutorDependencies(
            source=agents.source,
            reader=agents.warehouse,
            writer=self.deps.warehouse_writer,
            store=agents.store,
            tracer=agents.tracer,
            secrets=self.deps.secrets,
        )

    def latest_run_id(self) -> str | None:
        recent = self.deps.agents.store.list_runs(limit=_RECENT_RUNS)
        return next((run.run_id for run in recent if run.origin == "demo"), None)

    def warehouse_ready(self) -> bool:
        warehouse = self.deps.agents.warehouse
        try:
            rows = warehouse.query(f"SELECT scenario_id FROM {warehouse.dataset}.load_meta LIMIT 1")
        except ReconError as error:
            _LOG.warning("warehouse is not readable: %s", error)
            return False
        return bool(rows)

    def view(self, run_id: str) -> RunView | None:
        task = self._tasks.get(run_id)
        busy = task is not None and not task.done()
        error = self._task_error(task)
        stored = self.deps.agents.store.get_run(run_id)
        if stored is None:
            return None if task is None else RunView(run_id, None, None, busy, error)
        if stored[0].origin != "demo":
            return None
        record = self._redacted(stored[0])
        return RunView(run_id, record, self._truth_for(record), busy, error)

    def _task_error(self, task: Future | None) -> str | None:
        if task is None or not task.done() or task.exception() is None:
            return None
        return redact(str(task.exception()), self.deps.secrets)

    def _truth_for(self, record: RunRecord) -> ScenarioRecord | None:
        if record.status not in LABEL_VISIBLE_STATUSES or record.scenario_id is None:
            return None
        return self.deps.truth.get(record.scenario_id)

    def _redacted(self, record: RunRecord) -> RunRecord:
        """Error text reaches a public page, so strip secrets from it."""

        def clean(text: str | None) -> str | None:
            return None if text is None else redact(text, self.deps.secrets)

        steps = tuple(
            step.model_copy(update={"error_message": clean(step.error_message)})
            for step in record.steps
        )
        changes: dict = {"error_message": clean(record.error_message), "steps": steps}
        if record.verdict is not None:
            reasons = tuple(clean(reason) for reason in record.verdict.reasons)
            changes["verdict"] = record.verdict.model_copy(update={"reasons": reasons})
        if record.execution is not None:
            reason = clean(record.execution.failure_reason)
            changes["execution"] = record.execution.model_copy(update={"failure_reason": reason})
        return record.model_copy(update=changes)


def sweep_orphaned_runs(store: RunStore, now: datetime, max_age: timedelta) -> int:
    """Close demo runs whose worker died (restart, crash). Returns how many."""
    closed = 0
    for run in store.list_runs(limit=_RECENT_RUNS):
        stale = run.origin == "demo" and now - run.updated_at > max_age
        if not stale or run.status not in ("running", "approved", "executing"):
            continue
        try:
            _abandon(store, run.run_id, now)
            closed += 1
        except RunStateError as error:
            _LOG.info("run %s changed while being closed: %s", run.run_id, error)
    return closed


def _abandon(store: RunStore, run_id: str, now: datetime) -> None:
    record, snapshot = load_run(store, run_id)
    if record.status == "running":
        failed = record.model_copy(
            update={"status": "failed", "error_message": ABANDONED, "updated_at": now}
        )
        store.transition(run_id, "running", failed, snapshot)
        return
    if record.status == "approved":
        record = record.model_copy(update={"status": "executing", "updated_at": now})
        store.transition(run_id, "approved", record, snapshot)
    execution = ExecutionRecord(
        status="execution_failed", before_totals=record.diff_result.totals,
        failure_reason=ABANDONED, started_at=now, finished_at=now,
    )
    failed = record.model_copy(update={
        "status": "execution_failed", "execution": execution,
        "error_message": ABANDONED, "updated_at": now,
    })
    store.transition(run_id, "executing", failed, snapshot)
