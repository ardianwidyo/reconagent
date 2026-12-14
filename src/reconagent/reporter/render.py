"""Deterministic issue text (contracts/issue-body.md). No model is called here.

Numbers come from the diff records. Text a model wrote is escaped so it cannot mention
people, add HTML or links, or break out of its block.
"""

import re
from dataclasses import dataclass

from reconagent.adapters.github_issues import LABEL
from reconagent.domain.runs import RunRecord
from reconagent.log import redact

MAX_TITLE = 120
MAX_BODY = 60_000
SQL_LIMITS = (20_000, 5_000, 1_000, 200)
TRUNCATED = "_SQL dipotong karena terlalu panjang._"
_MARKDOWN = re.compile(r"([\\`*_\[\]()#|~!])")


@dataclass(frozen=True)
class IssueDraft:
    title: str
    body: str
    labels: tuple[str, ...] = (LABEL,)


def marker(run_id: str) -> str:
    return f"reconagent-run:{run_id}"


def escape(text: str) -> str:
    flat = _MARKDOWN.sub(r"\\\1", " ".join(text.split()))
    flat = flat.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # A zero-width space keeps GitHub from turning @name into a notification, and bare
    # addresses into links.
    flat = flat.replace("://", ":\u200b//").replace("www.", "www\u200b.")
    return flat.replace("@", "@\u200b")


def render_issue(run: RunRecord, secrets: tuple[str, ...] = ()) -> IssueDraft:
    title = f"[ReconAgent] {run.finding.primary_cause} · {run.status} · {run.run_id}"
    body = ""
    for limit in SQL_LIMITS:
        body = redact(_body(run, limit), secrets)
        if len(body) <= MAX_BODY:
            break
    return IssueDraft(title=title[:MAX_TITLE], body=body[:MAX_BODY])


def _body(run: RunRecord, sql_limit: int) -> str:
    parts = [
        f"<!-- {marker(run.run_id)} -->",
        _summary(run),
        _differences(run),
        _evidence(run, sql_limit),
        _actions(run, sql_limit),
        _explanation(run),
        "---\nData sintetis (Nusa Fuel). Dibuat otomatis oleh ReconAgent.",
    ]
    return "\n\n".join(parts) + "\n"


def _summary(run: RunRecord) -> str:
    confidence = max(h.confidence for h in run.finding.hypotheses)
    return "\n".join([
        "## Ringkasan",
        f"- Run: `{run.run_id}` · rentang {run.range.start}..{run.range.end} · asal: {run.origin}",
        f"- Status akhir: **{run.status}**",
        f"- Penyebab utama: **{run.finding.primary_cause}** (keyakinan {confidence:.0%})",
        f"- Jejak eksekusi: {run.trace_url or 'belum tersedia'}",
    ])


def _differences(run: RunRecord) -> str:
    before = run.execution.before_totals
    after = run.execution.after_diff.totals
    return "\n".join([
        "## Selisih (dihitung kode)",
        "| | Sebelum koreksi | Sesudah koreksi |",
        "|---|---|---|",
        f"| Sel selisih | {before.discrepancy_count} | {after.discrepancy_count} |",
        f"| Selisih jumlah (Rp) | {before.delta.amount:f} | {after.delta.amount:f} |",
        f"| Selisih liter | {before.delta.liters:f} | {after.delta.liters:f} |",
    ])


def _sql_block(sql: str, limit: int) -> str:
    cut = len(sql) > limit
    text = sql[:limit] if cut else sql
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    block = f"{fence}sql\n{text}\n{fence}"
    return f"{block}\n{TRUNCATED}" if cut else block


def _evidence(run: RunRecord, sql_limit: int) -> str:
    lines = ["## Bukti"]
    for hypothesis in run.finding.hypotheses:
        lines.append(f"**{hypothesis.category}** (keyakinan {hypothesis.confidence:.0%})")
        lines.extend(_sql_block(q.sql, sql_limit) for q in hypothesis.evidence_queries)
    return "\n\n".join(lines)


def _actions(run: RunRecord, sql_limit: int) -> str:
    lines = ["## Koreksi yang dijalankan"]
    pairs = zip(run.fix_proposal.actions, run.execution.applied_actions, strict=False)
    for action, applied in pairs:
        lines.append(
            f"{applied.kind} → `{applied.target_table}` · baris ditulis: {applied.rows_written}"
        )
        lines.append(_sql_block(action.sql, sql_limit))
    return "\n\n".join(lines)


def _explanation(run: RunRecord) -> str:
    quotes = [f"> {escape(h.summary)}" for h in run.finding.hypotheses]
    note = "Teks model, tidak dipakai sebagai sumber angka."
    return "\n\n".join(["## Penjelasan agen", note, *quotes])
