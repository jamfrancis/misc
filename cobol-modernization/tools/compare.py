"""Run the COBOL program and the Python port on the same file and compare them.

Exits with status 1 if a single byte differs.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Collection
from itertools import zip_longest
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PROJECT), str(PROJECT / "tools")]

from generate_policies import DEFAULT_SEED, write_file  # noqa: E402
from legacy_program import compile_legacy, run_legacy  # noqa: E402

from rating.batch import run_batch  # noqa: E402
from rating.quirks import ALL_QUIRKS, Quirk  # noqa: E402

FIELDS = {
    "number": slice(0, 8),
    "class": slice(8, 10),
    "territory": slice(10, 13),
    "age": slice(13, 15),
    "base": slice(15, 22),
    "surcharge": slice(22, 29),
    "discount": slice(29, 36),
    "premium": slice(36, 43),
    "installment": slice(43, 50),
    "min flag": slice(50, 51),
    "status": slice(51, 52),
}


def differing_lines(left: Path, right: Path) -> list[tuple[int, str, str]]:
    """Return (line number, left, right) for each line that differs."""
    left_lines = left.read_bytes().decode("latin-1").split("\n")
    right_lines = right.read_bytes().decode("latin-1").split("\n")
    pairs = zip_longest(left_lines, right_lines, fillvalue="<no line>")
    return [(n, a, b) for n, (a, b) in enumerate(pairs, 1) if a != b]


def compare(
    count: int, seed: int, folder: Path, show: int, keep: Collection[Quirk] = ALL_QUIRKS
) -> bool:
    """Run both programs, print the result, and return True if all bytes match."""
    policies = folder / "policies.dat"
    write_file(policies, count, seed)

    start = time.perf_counter()
    run_legacy(policies, folder / "cobol_rated.dat", folder / "cobol_report.txt")
    cobol_seconds = time.perf_counter() - start
    start = time.perf_counter()
    run_batch(policies, folder / "python_rated.dat", folder / "python_report.txt", keep)
    python_seconds = time.perf_counter() - start

    rated = differing_lines(folder / "cobol_rated.dat", folder / "python_rated.dat")
    report = differing_lines(folder / "cobol_report.txt", folder / "python_report.txt")
    print(f"policies compared:       {count:,} (seed {seed})")
    print(f"rated records different: {len(rated):,}")
    print(f"report lines different:  {len(report):,}")
    print(f"run time:                COBOL {cobol_seconds:.1f} s, Python {python_seconds:.1f} s")

    if rated:
        fields = Counter(name for _, a, b in rated for name, s in FIELDS.items() if a[s] != b[s])
        print("fields that differ:     ", dict(fields.most_common()))
    source = policies.read_text(encoding="ascii").split("\n")
    for number, a, b in rated[:show]:
        print(f"\nrecord {number}\n  input  {source[number - 1]!r}\n  COBOL  {a!r}\n  Python {b!r}")
    for number, a, b in report[:show]:
        print(f"\nreport line {number}\n  COBOL  {a!r}\n  Python {b!r}")
    return all(
        (folder / f"cobol_{name}").read_bytes() == (folder / f"python_{name}").read_bytes()
        for name in ("rated.dat", "report.txt")
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--show", type=int, default=5, help="how many differences to print")
    parser.add_argument("--keep-files", type=Path, help="folder for the files of both programs")
    parser.add_argument(
        "--correct-all", action="store_true", help="show what a rewrite without the quirks gets"
    )
    args = parser.parse_args()
    keep = frozenset() if args.correct_all else ALL_QUIRKS
    compile_legacy()
    if args.keep_files:
        args.keep_files.mkdir(parents=True, exist_ok=True)
        same = compare(args.count, args.seed, args.keep_files, args.show, keep)
    else:
        with tempfile.TemporaryDirectory() as folder:
            same = compare(args.count, args.seed, Path(folder), args.show, keep)
    print("\nRESULT:", "byte-for-byte identical" if same else "DIFFERENT")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
