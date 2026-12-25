"""Check that the tests notice mistakes.

Makes one small mistake at a time in a copy of the port and runs the tests on it.
Each mistake is tried twice: with all tests that do not need COBOL, and with the
hand-worked tests alone (no golden files). A mistake no test notices is "MISSED".
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

PROJECT = Path(__file__).resolve().parent.parent
SUITES = {"all tests": "not cobol", "hand-worked only": "not cobol and not golden"}


class Mutation(NamedTuple):
    """One mistake: replace `old` with `new` in a file."""

    name: str
    file: str
    old: str
    new: str


def quirk_mutations() -> list[Mutation]:
    """Break each quirk both ways: always corrected, and never corrected."""
    tests = {
        "TRUNCATE_CENTS": "Quirk.TRUNCATE_CENTS in keep",
        "CENTURY_WINDOW": "Quirk.CENTURY_WINDOW not in keep",
        "AGE_BY_YEAR": "Quirk.AGE_BY_YEAR not in keep",
        "UNKNOWN_TERRITORY": "Quirk.UNKNOWN_TERRITORY not in keep",
        "SURCHARGE_OVERFLOW": "Quirk.SURCHARGE_OVERFLOW in keep",
        "MINIMUM_BEFORE_DISCOUNT": "Quirk.MINIMUM_BEFORE_DISCOUNT in keep",
    }
    mutations = []
    for name, test in tests.items():
        corrected, kept = ("True", "False") if "not in" in test else ("False", "True")
        mutations.append(Mutation(f"{name} always corrected", "engine.py", test, corrected))
        mutations.append(Mutation(f"{name} never corrected", "engine.py", test, kept))
    return mutations


RULE_MUTATIONS = [
    Mutation("century pivot 29", "engine.py", "CENTURY_PIVOT = 30", "CENTURY_PIVOT = 29"),
    Mutation("age keeps its sign", "engine.py", "return abs(age)", "return age"),
    Mutation("age band end excluded", "engine.py", "age <= highest", "age < highest"),
    Mutation("credit start excluded", "engine.py", "deductible >= t", "deductible > t"),
    Mutation("minimum includes $225.00", "engine.py", "premium < MIN", "premium <= MIN"),
    Mutation(
        "surcharge truncated", "engine.py", "percent).quantize(CENT, ROUND_HALF_UP)",
        "percent).quantize(CENT, ROUND_DOWN)",
    ),
    Mutation(
        "installment truncated", "engine.py", "12).quantize(CENT, ROUND_HALF_UP)",
        "12).quantize(CENT, ROUND_DOWN)",
    ),
    Mutation("month 13 accepted", "engine.py", "<= 12 and", "<= 13 and"),
    Mutation("day 32 accepted", "engine.py", "<= 31", "<= 32"),
    Mutation("any flag means multi", "engine.py", 'multi_policy == "Y"', 'multi_policy != "N"'),
    Mutation("one class rate off", "tables.py", '"0.718"', '"0.719"'),
    Mutation("one territory factor off", "tables.py", '"0.885"', '"0.886"'),
    Mutation("report hash total not cut", "report.py", "10**8", "10**12"),
]  # fmt: skip


def failed_tests(folder: Path, marker: str) -> int:
    """Run pytest in `folder` and return how many tests failed."""
    command = [sys.executable, "-m", "pytest", "-q", "-m", marker, "-p", "no:cacheprovider"]
    # Without this, Python can reuse stale bytecode for a file that was edited within the
    # same second and kept its size, and the mistake would never run.
    env = os.environ | {"PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run(
        command, cwd=folder, env=env, capture_output=True, text=True, check=False
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"pytest did not run properly:\n{result.stdout}{result.stderr}")
    match = re.search(r"(\d+) failed", result.stdout)
    return int(match.group(1)) if match else 0


def main() -> int:
    missed = dict.fromkeys(SUITES, 0)
    mutations = quirk_mutations() + RULE_MUTATIONS
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary) / "project"
        ignore = shutil.ignore_patterns("build", "__pycache__", ".*", "results")
        shutil.copytree(PROJECT, copy, ignore=ignore)
        for suite, marker in SUITES.items():
            if failed_tests(copy, marker):
                raise RuntimeError(f"{suite} fail before any mistake is made")
        print(f"{'mistake':<42}" + "".join(f"{suite:>20}" for suite in SUITES))
        for mutation in mutations:
            target = copy / "rating" / mutation.file
            original = target.read_text(encoding="utf-8")
            if mutation.old not in original:
                raise RuntimeError(f"{mutation.name}: text not found in {mutation.file}")
            target.write_text(original.replace(mutation.old, mutation.new), encoding="utf-8")
            cells = []
            for suite, marker in SUITES.items():
                failed = failed_tests(copy, marker)
                missed[suite] += failed == 0
                cells.append(f"{failed} failed" if failed else "MISSED")
            target.write_text(original, encoding="utf-8")
            print(f"{mutation.name:<42}" + "".join(f"{cell:>20}" for cell in cells), flush=True)
    print()
    for suite in SUITES:
        print(f"{suite}: caught {len(mutations) - missed[suite]} of {len(mutations)} mistakes")
    return 1 if missed["all tests"] else 0


if __name__ == "__main__":
    sys.exit(main())
