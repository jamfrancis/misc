"""Command line: python -m rating POLICIES RATED REPORT [--correct QUIRK]"""

from __future__ import annotations

import argparse
from pathlib import Path

from rating.batch import run_batch
from rating.quirks import Quirk, keep_all_except


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m rating", description="Rate a policy file.")
    parser.add_argument("policies", type=Path)
    parser.add_argument("rated", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--correct",
        action="append",
        default=[],
        choices=[quirk.value for quirk in Quirk],
        help="correct this quirk instead of keeping it (may be repeated)",
    )
    args = parser.parse_args()
    keep = keep_all_except(Quirk(name) for name in args.correct)
    totals = run_batch(args.policies, args.rated, args.report, keep)
    print(f"read {totals.read:,}, rated {totals.statuses['R']:,}, premium ${totals.premium:,.2f}")


if __name__ == "__main__":
    main()
