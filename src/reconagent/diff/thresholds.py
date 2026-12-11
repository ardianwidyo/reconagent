"""Named thresholds (research.md R11, FR-019)."""

from decimal import Decimal

AMOUNT_TOLERANCE = Decimal("1")
LITER_TOLERANCE = Decimal("0.001")
EARLY_HOURS = range(0, 7)
EARLY_HOUR_SHARE = Decimal("0.8")
SMALL_RELATIVE_LIMIT = Decimal("0.001")
SMALL_OUTLET_DAY_SHARE = Decimal("0.5")
