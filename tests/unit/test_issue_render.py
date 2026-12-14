"""The issue body: every section, code-computed numbers, harmless model text (T065)."""

import pytest
from executor_support import approved_run, executor_deps

from reconagent.executor.service import execute_run
from reconagent.reporter.render import MAX_BODY, MAX_TITLE, escape, render_issue

SECTIONS = (
    "## Ringkasan", "## Selisih (dihitung kode)", "## Bukti",
    "## Koreksi yang dijalankan", "## Penjelasan agen",
)


@pytest.fixture(scope="module")
def run():
    scenario, record = approved_run("duplicate")
    return execute_run(executor_deps(scenario), record.run_id)


def _with_summary(run, text: str):
    hypothesis = run.finding.hypotheses[0].model_copy(update={"summary": text})
    finding = run.finding.model_copy(update={"hypotheses": (hypothesis,)})
    return run.model_copy(update={"finding": finding})


def test_all_sections_marker_and_numbers_are_present(run):
    draft = render_issue(run)
    assert draft.body.startswith(f"<!-- reconagent-run:{run.run_id} -->")
    for section in SECTIONS:
        assert section in draft.body
    before, after = run.execution.before_totals, run.execution.after_diff.totals
    assert f"| Sel selisih | {before.discrepancy_count} | 0 |" in draft.body
    assert (f"| Selisih jumlah (Rp) | {before.delta.amount:f} | {after.delta.amount:f} |"
            in draft.body)
    assert run.fix_proposal.actions[0].sql in draft.body
    assert run.run_id in draft.title and len(draft.title) <= MAX_TITLE
    assert draft.labels == ("reconagent-demo",)


def test_model_text_cannot_mention_inject_html_or_link(run):
    draft = render_issue(
        _with_summary(run, "ping @octocat <img src=x> ![t](http://evil) and\n## Fake")
    )
    assert "@octocat" not in draft.body
    assert "<img" not in draft.body and "&lt;img" in draft.body
    assert "![t](http://evil)" not in draft.body
    assert "\n## Fake" not in draft.body


def test_sql_cannot_break_out_of_its_code_block(run):
    action = run.fix_proposal.actions[0].model_copy(update={"sql": "SELECT '```'\n@octocat"})
    proposal = run.fix_proposal.model_copy(update={"actions": (action,)})
    body = render_issue(run.model_copy(update={"fix_proposal": proposal})).body
    assert "````sql\nSELECT '```'\n@octocat\n````" in body


def test_secrets_are_redacted(run):
    body = render_issue(_with_summary(run, "key sk-secret-12345 leaked"), ("sk-secret-12345",)).body
    assert "sk-secret-12345" not in body and "redacted" in body


def test_a_huge_query_is_truncated_with_a_note(run):
    action = run.fix_proposal.actions[0].model_copy(update={"sql": "SELECT 1 " * 20_000})
    proposal = run.fix_proposal.model_copy(update={"actions": (action,)})
    body = render_issue(run.model_copy(update={"fix_proposal": proposal})).body
    assert len(body) <= MAX_BODY
    assert "SQL dipotong" in body
    assert "## Penjelasan agen" in body


def test_model_text_cannot_add_clickable_links():
    text = escape("see https://evil.example/x and www.evil.example")
    assert "https://" not in text
    assert "www." not in text
