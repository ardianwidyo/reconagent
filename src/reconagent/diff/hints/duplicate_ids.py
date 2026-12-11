"""Transaction ids loaded more than once."""

from reconagent.diff.evidence import duplicate_evidence
from reconagent.domain.findings import MAX_SAMPLE_IDS, Hint, HintEntities, Profile


def detect(profile: Profile, dataset: str) -> list[Hint]:
    groups = profile.duplicates
    if not groups:
        return []
    return [
        Hint(
            hint_type="duplicate_ids",
            entities=HintEntities(
                outlet_codes=tuple(sorted({g.outlet_code for g in groups})),
                business_dates=tuple(sorted({g.business_date for g in groups})),
                transaction_ids=tuple(g.transaction_id for g in groups[:MAX_SAMPLE_IDS]),
            ),
            metrics={
                "duplicate_count": len(groups),
                "extra_rows": sum(g.copies - 1 for g in groups),
            },
            evidence=duplicate_evidence(dataset, profile.request),
        )
    ]
