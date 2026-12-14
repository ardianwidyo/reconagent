"""Build DuckDB scenarios and scripted LLM runs that reach `awaiting_approval`."""

from dataclasses import dataclass
from datetime import timedelta

from fake_llm import FakeLLMClient, RecordingTracer
from test_agent_graph import _scripted_llm

from reconagent.adapters.duckdb_backend import DuckDbBackend
from reconagent.adapters.run_store import MemoryRunStore
from reconagent.agents.service import AgentDependencies, start_run
from reconagent.domain.agents import BudgetConfig
from reconagent.domain.findings import ProfileRequest
from reconagent.domain.scenario import (
    AnomalySpec,
    GenerationConfig,
    ScenarioRecord,
    ScenarioSpec,
)
from reconagent.pipeline.service import generate_source, load_scenario

CONFIG = GenerationConfig(seed=42, days=4, min_txn_per_day=30, max_txn_per_day=45)
REQUEST = ProfileRequest(
    start_date=CONFIG.start_date, end_date=CONFIG.start_date + timedelta(3)
)


@dataclass
class Scenario:
    db: DuckDbBackend
    truth: ScenarioRecord
    store: MemoryRunStore
    tracer: RecordingTracer


def build_scenario(*anomalies: str) -> Scenario:
    db = DuckDbBackend()
    generate_source(CONFIG, db, force=True)
    specs = tuple(AnomalySpec(anomaly_type=a, anomaly_seed=42) for a in anomalies)
    loaded = load_scenario(ScenarioSpec(seed=42, anomalies=specs), db, db, db.truth)
    return Scenario(db, db.truth.get(loaded.scenario_id), MemoryRunStore(), RecordingTracer())


def agent_deps(scenario: Scenario, llm: FakeLLMClient) -> AgentDependencies:
    return AgentDependencies(
        source=scenario.db, warehouse=scenario.db, llm=llm, store=scenario.store,
        tracer=scenario.tracer, primary_model="gemini-2.5-flash",
        fallback_model="gemini-2.5-flash-lite", budget=BudgetConfig(),
    )


def awaiting_run(cause: str) -> tuple[Scenario, object]:
    """Run the agent graph on one anomaly and return the `awaiting_approval` record."""
    scenario = build_scenario(cause)
    deps = agent_deps(scenario, _scripted_llm(cause, scenario.truth))
    return scenario, start_run(deps, REQUEST)
