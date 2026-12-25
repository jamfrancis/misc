"""Record the golden files from the real COBOL program.

Run this only when the COBOL source or the policy generator changes. It never uses
the Python port.
"""

from __future__ import annotations

import hashlib
import subprocess

from generate_policies import DEFAULT_SEED, write_file
from legacy_program import PROJECT, SOURCE, compile_legacy, run_legacy

GOLDEN = PROJECT / "golden"
COUNT = 2000


def main() -> None:
    GOLDEN.mkdir(exist_ok=True)
    compile_legacy()
    write_file(GOLDEN / "policies.dat", COUNT, DEFAULT_SEED)
    run_legacy(GOLDEN / "policies.dat", GOLDEN / "rated.dat", GOLDEN / "report.txt")
    version = subprocess.run(["cobc", "--version"], capture_output=True, text=True, check=True)
    source_hash = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    (GOLDEN / "SOURCE.txt").write_text(
        f"program: legacy/{SOURCE.name}\n"
        f"sha256: {source_hash}\n"
        f"compiler: {version.stdout.splitlines()[0]}, -std=ibm\n"
        f"policies: {COUNT}, seed {DEFAULT_SEED}\n",
        encoding="ascii",
    )
    print(f"recorded {COUNT} policies in {GOLDEN}")


if __name__ == "__main__":
    main()
