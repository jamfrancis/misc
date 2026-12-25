"""Run the real COBOL program next to the port. Skipped if cobc is not installed."""

from __future__ import annotations

from pathlib import Path

import pytest
from generate_policies import generate
from legacy_program import cobol_available, compile_legacy, run_legacy

from rating.batch import run_batch

pytestmark = [
    pytest.mark.cobol,
    pytest.mark.skipif(not cobol_available(), reason="GnuCOBOL is not installed"),
]


def test_port_matches_live_cobol(tmp_path: Path) -> None:
    records = [r.encode() for r in generate(5000, seed=2024)]  # not the golden seed
    odd_lines = [
        b"",  # blank line
        records[-1].rstrip(),  # no trailing spaces
        records[-1][:27],  # cut in the middle of a field
        records[-1] + b"X" * 40,  # too long
        records[-1] + b"\r",  # Windows line ending
        b"T00\xe90001" + records[-1][8:],  # not ASCII
        records[-1],  # last line without a newline
    ]
    policies = tmp_path / "policies.dat"
    policies.write_bytes(b"\n".join(records + odd_lines))

    compile_legacy()
    run_legacy(policies, tmp_path / "cobol_rated", tmp_path / "cobol_report")
    run_batch(policies, tmp_path / "python_rated", tmp_path / "python_report")

    for name in ("rated", "report"):
        cobol, python = tmp_path / f"cobol_{name}", tmp_path / f"python_{name}"
        assert python.read_bytes() == cobol.read_bytes(), f"{name} files differ"
