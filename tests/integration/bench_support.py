"""Run the benchmark over DuckDB with an LLM that fixes whatever it is asked about."""

from dataclasses import replace

from executor_support import executor_deps
from fake_llm import RecordingTracer
from phase3_support import Scenario, agent_deps
from test_agent_graph import _scripted_llm

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.run_store import MemoryRunStore
from reconagent.bench.runner import BenchDependencies, run_bench
from reconagent.domain.bench import BenchModels

SIZES = dict(days=4, min_txn_per_day=30, max_txn_per_day=45)
MODELS = BenchModels(primary="gemini-2.5-flash", fallback="gemini-2.5-flash-lite")


class BenchLab:
    def __init__(self, *, failing: tuple[str, ...] = ()) -> None:
        self.db = DuckDbBackend()
        self.store = MemoryRunStore()
        self.tracer = RecordingTracer()
        self.failing = failing
        self.ran: list[str] = []

    def _agents(self, cause: str, scenario_id: str):
        self.ran.append(cause)
        if cause in self.failing:
            raise RuntimeError("model service unavailable")
        llm = None if cause == "clean" else _scripted_llm(cause, self.db.truth.get(scenario_id))
        scenario = Scenario(self.db, None, self.store, self.tracer)
        return agent_deps(scenario, llm)

    def dependencies(self) -> BenchDependencies:
        base = executor_deps(Scenario(self.db, None, self.store, self.tracer))
        return BenchDependencies(
            source_writer=self.db, warehouse_writer=self.db, truth=self.db.truth,
            agents=self._agents, executor=replace(base),
        )

    def run(self, out, *, seeds=(42,), resume=False, **kwargs):
        return run_bench(
            self.dependencies(), seeds=seeds, out=out, resume=resume,
            models=MODELS, git_commit="abc1234", **{**SIZES, **kwargs},
        )
