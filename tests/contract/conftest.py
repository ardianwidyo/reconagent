import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "unit" / "diff"))

from diff_support import make_profile  # noqa: E402

__all__ = ["make_profile"]
