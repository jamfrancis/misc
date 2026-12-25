"""Measure what correcting each quirk would change.

Rates one generated file with every quirk kept, then again with each one corrected.
Needs only the Python port.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PROJECT), str(PROJECT / "tools")]

from generate_policies import DEFAULT_SEED, generate  # noqa: E402

from rating.engine import rate_policy  # noqa: E402
from rating.quirks import CORRECTED, KEPT, Quirk, keep_all_except  # noqa: E402
from rating.records import Policy, RatedPolicy  # noqa: E402


@dataclass
class Effect:
    """How annual premiums move when something is corrected."""

    changed: int = 0
    increases: Decimal = Decimal(0)
    decreases: Decimal = Decimal(0)
    largest: Decimal = Decimal(0)

    @property
    def net(self) -> Decimal:
        return self.increases + self.decreases


def measure(policies: list[Policy], before: list[RatedPolicy], keep: Collection[Quirk]) -> Effect:
    """Rate the policies again with `keep` and add up the premium differences."""
    effect = Effect()
    for policy, old in zip(policies, before, strict=True):
        change = rate_policy(policy, keep).premium - old.premium
        if change:
            effect.changed += 1
            effect.largest = max(effect.largest, abs(change))
        if change > 0:
            effect.increases += change
        else:
            effect.decreases += change
    return effect


def money(amount: Decimal) -> str:
    """Format dollars with the sign in front."""
    return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"


def build_report(count: int, seed: int) -> str:
    """Return the whole report as Markdown."""
    policies = [Policy.parse(record) for record in generate(count, seed)]
    before = [rate_policy(policy) for policy in policies]
    rated = sum(result.is_rated for result in before)
    total = sum((result.premium for result in before), Decimal(0))

    rows = [(quirk.value, keep_all_except([quirk])) for quirk in Quirk]
    rows.append(("all six corrected", frozenset()))
    lines = [
        "# What each correction would change",
        "",
        f"Made by `tools/quirk_report.py` from {count:,} synthetic policies (seed {seed}).",
        f"With every quirk kept, {rated:,} policies are rated for {money(total)} a year.",
        "The policies are made up, so the dollars show the method. They predict nothing.",
        "",
        "| Correction | Policies changed | Increases | Decreases | Net | Largest change |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, keep in rows:
        effect = measure(policies, before, keep)
        cells = [money(x) for x in (effect.increases, effect.decreases, effect.net, effect.largest)]
        lines.append(f"| {name} | {effect.changed:,} | {' | '.join(cells)} |")
    lines += [
        "",
        "A policy counts as changed when its annual premium changes.",
        "For `unknown-territory` the decrease is premium on policies that would be",
        "rejected until someone fixes the code. It is on hold, and may come back.",
        "The rows do not add up to the last one, because the corrections affect each other.",
        "",
        "## The rules",
        "",
    ]
    for quirk in Quirk:
        lines += [
            f"**{quirk.value}**",
            f"- Kept: {KEPT[quirk]}.",
            f"- Corrected: {CORRECTED[quirk]}.",
            "",
        ]
    return "\n".join(lines[:-1]) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output", type=Path, help="write to this file as well")
    args = parser.parse_args()
    text = build_report(args.count, args.seed)
    print(text, end="")
    if args.output:
        args.output.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
