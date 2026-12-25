"""Run a whole policy file, like the nightly COBOL job."""

from __future__ import annotations

import re
from collections.abc import Collection
from pathlib import Path

from rating.engine import rate_policy
from rating.quirks import ALL_QUIRKS, Quirk
from rating.records import Policy
from rating.report import ControlReport

# Latin-1 maps every byte to one character, so any policy number survives the trip.
ENCODING = "latin-1"
CONTROL_CHARACTER = re.compile(r"[\x00-\x1f\x7f]")


def run_batch(
    policies: Path, rated: Path, report: Path, keep: Collection[Quirk] = ALL_QUIRKS
) -> ControlReport:
    """Read `policies`, then write the rated file and the control report.

    Raises ValueError if a record holds a control character. The COBOL program can
    lose such a record without an error, so the port stops (see PARITY_LOG.md).
    """
    totals = ControlReport()
    with (
        policies.open(encoding=ENCODING, newline="\n") as source,
        rated.open("w", encoding=ENCODING, newline="\n") as target,
    ):
        for number, line in enumerate(source, 1):
            record = line.removesuffix("\n").removesuffix("\r")
            if CONTROL_CHARACTER.search(record):
                raise ValueError(f"line {number} of {policies} has a control character")
            result = rate_policy(Policy.parse(record), keep)
            totals.add(result)
            target.write(result.format() + "\n")
    with report.open("w", encoding=ENCODING, newline="\n") as target:
        target.writelines(line + "\n" for line in totals.lines())
    return totals
