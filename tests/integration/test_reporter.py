"""One issue per run; a tracker outage is only a warning (T066)."""

from datetime import UTC, datetime

import httpx
import pytest
from executor_support import approved_run, executor_deps
from fake_github import FakeGitHub
from phase3_support import awaiting_run

from reconagent.adapters.github_issues import GitHubIssues
from reconagent.domain.execution import ReportTicket
from reconagent.errors import RunStateError
from reconagent.executor.service import execute_run
from reconagent.reporter.service import ReporterDependencies, report_run

TOKEN = "github_pat_test_token_value"


def _finished():
    scenario, record = approved_run("duplicate")
    return scenario, execute_run(executor_deps(scenario), record.run_id)


def _deps(scenario, github, *, configured=True):
    issues = GitHubIssues(repo=github.repo, token=TOKEN, transport=github.transport())
    return ReporterDependencies(
        store=scenario.store, tracer=scenario.tracer,
        issues=issues if configured else None, secrets=(TOKEN,),
    )


def test_one_labelled_issue_is_created_and_recorded():
    scenario, run = _finished()
    github = FakeGitHub()
    done = report_run(_deps(scenario, github), run.run_id)
    assert done.report.status == "created" and done.report.issue_number == 1
    assert str(done.report.issue_url) == github.issues[0]["html_url"]
    assert github.issues[0]["labels"] == [{"name": "reconagent-demo"}]
    assert done.status == "resolved"
    assert done.steps[-1].step_name == "reporter"
    assert all(TOKEN not in str(r.url) and TOKEN not in r.content.decode() for r in github.requests)
    assert github.requests[0].headers["authorization"] == f"Bearer {TOKEN}"
    again = report_run(_deps(scenario, github), run.run_id)
    assert len(github.issues) == 1 and again.report.issue_number == 1


def test_a_retry_adopts_the_issue_that_already_exists():
    scenario, run = _finished()
    github = FakeGitHub()
    report_run(_deps(scenario, github), run.run_id)
    stored, snapshot = scenario.store.get_run(run.run_id)
    forgotten = ReportTicket(status="failed", attempts=1, updated_at=datetime.now(UTC))
    scenario.store.save_run(stored.model_copy(update={"report": forgotten}), snapshot)
    done = report_run(_deps(scenario, github), run.run_id)
    assert len(github.issues) == 1
    assert done.report.status == "created" and done.report.attempts == 2


@pytest.mark.parametrize("failure", [401, 500, httpx.ConnectTimeout("slow")])
def test_an_outage_leaves_the_correction_as_it_was(failure):
    scenario, run = _finished()
    github = FakeGitHub()
    github.fail_with = failure
    done = report_run(_deps(scenario, github), run.run_id)
    assert done.report.status == "failed" and done.report.error_message
    assert TOKEN not in done.report.error_message
    assert done.status == "resolved"
    github.fail_with = None
    assert report_run(_deps(scenario, github), run.run_id).report.status == "created"


def test_without_configuration_or_when_disabled_it_is_skipped():
    scenario, run = _finished()
    github = FakeGitHub()
    assert report_run(_deps(scenario, github, configured=False), run.run_id).report.status == (
        "skipped"
    )
    scenario, run = _finished()
    done = report_run(_deps(scenario, github), run.run_id, enabled=False)
    assert done.report.status == "skipped" and github.requests == []


def test_a_report_in_progress_is_not_started_twice():
    scenario, run = _finished()
    stored, snapshot = scenario.store.get_run(run.run_id)
    busy = ReportTicket(status="pending", attempts=1, updated_at=datetime.now(UTC))
    scenario.store.save_run(stored.model_copy(update={"report": busy}), snapshot)
    with pytest.raises(RunStateError, match="in progress"):
        report_run(_deps(scenario, FakeGitHub()), run.run_id)


def test_only_finished_corrections_are_reported():
    scenario, record = awaiting_run("duplicate")
    with pytest.raises(RunStateError):
        report_run(_deps(scenario, FakeGitHub()), record.run_id)


def test_an_issue_without_our_label_is_never_adopted():
    github = FakeGitHub()
    github.issues.append({
        "number": 99, "html_url": "https://github.com/owner/reconagent/issues/99",
        "body": "reconagent-run:abc", "labels": [],
    })
    client = GitHubIssues(repo=github.repo, token="t", transport=github.transport())
    assert client.find_by_marker("reconagent-run:abc") is None
