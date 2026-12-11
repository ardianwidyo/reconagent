"""Queries a human or judge can rerun to reproduce a number."""

from datetime import date

from reconagent.domain.findings import EvidenceQuery, ProfileRequest
from reconagent.profiler import queries


def cell_evidence(
    dataset: str, day: date, outlet: str | None = None, product: str | None = None,
    end: date | None = None,
) -> tuple[EvidenceQuery, EvidenceQuery]:
    request = ProfileRequest(start_date=day, end_date=end or day)
    return (
        EvidenceQuery(
            dialect="postgres", sql=queries.source_daily("postgres", request, outlet, product)
        ),
        EvidenceQuery(
            dialect="bigquery", sql=queries.warehouse_daily(dataset, request, outlet, product)
        ),
    )


def duplicate_evidence(dataset: str, request: ProfileRequest) -> tuple[EvidenceQuery, ...]:
    return (
        EvidenceQuery(dialect="bigquery", sql=queries.warehouse_duplicates(dataset, request)),
    )


def hourly_evidence(dataset: str, request: ProfileRequest) -> tuple[EvidenceQuery, ...]:
    return (
        EvidenceQuery(dialect="postgres", sql=queries.source_hourly("postgres", request)),
        EvidenceQuery(
            dialect="bigquery", sql=queries.warehouse_hourly("bigquery", dataset, request)
        ),
    )
