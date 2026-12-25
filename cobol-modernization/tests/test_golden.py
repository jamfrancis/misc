"""Compare the port with output recorded from the real COBOL program."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from generate_policies import write_file

from rating.batch import run_batch
from rating.engine import rate_policy
from rating.quirks import Quirk, keep_all_except
from rating.records import Policy

PROJECT = Path(__file__).resolve().parent.parent
GOLDEN = PROJECT / "golden"

pytestmark = pytest.mark.golden


def test_rated_file_and_report_match_cobol(tmp_path: Path) -> None:
    run_batch(GOLDEN / "policies.dat", tmp_path / "rated.dat", tmp_path / "report.txt")

    expected = (GOLDEN / "rated.dat").read_bytes().split(b"\n")
    actual = (tmp_path / "rated.dat").read_bytes().split(b"\n")
    different = [n for n, (a, b) in enumerate(zip(expected, actual, strict=True), 1) if a != b]
    assert not different, f"{len(different)} records differ, first at line {different[0]}"
    assert (tmp_path / "report.txt").read_bytes() == (GOLDEN / "report.txt").read_bytes()


@pytest.mark.parametrize("quirk", Quirk, ids=lambda quirk: quirk.value)
def test_golden_policies_exercise_every_quirk(quirk: Quirk) -> None:
    """If no golden policy depended on a quirk, the golden test could not protect it."""
    lines = (GOLDEN / "policies.dat").read_text(encoding="ascii").splitlines()
    policies = [Policy.parse(line) for line in lines]
    keep = keep_all_except([quirk])
    assert any(rate_policy(p) != rate_policy(p, keep) for p in policies)


def test_golden_files_belong_to_this_cobol_source() -> None:
    source_hash = hashlib.sha256((PROJECT / "legacy" / "PRMRATE.cbl").read_bytes()).hexdigest()
    assert source_hash in (GOLDEN / "SOURCE.txt").read_text(encoding="ascii")


def test_generator_still_makes_the_golden_policies(tmp_path: Path) -> None:
    write_file(tmp_path / "policies.dat", count=2000)
    assert (tmp_path / "policies.dat").read_bytes() == (GOLDEN / "policies.dat").read_bytes()
