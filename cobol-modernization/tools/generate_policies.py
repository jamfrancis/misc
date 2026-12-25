"""Write a synthetic policy file for PRMRATE.

The file starts with a fixed list of edge cases, then random policies. The same
seed and count always give the same bytes. All data is made up.
"""

from __future__ import annotations

import argparse
import random
from collections.abc import Iterator
from pathlib import Path

DEFAULT_SEED = 1987
CLASSES = ["PL", "CM", "BU", "FM", "SP", "AN"]
TERRITORIES = ["010", "020", "030", "040", "050", "060", "070", "080"]
# Codes that are not in the COBOL table.
UNKNOWN_TERRITORIES = ["000", "015", "090", "999", "   ", "ABC", "10 "]
RECORD_LENGTH = 80
CORRUPT_CHARACTERS = "ABCxyz -+.*/0"


def body(
    cls: str = "PL",
    terr: str = "040",
    eff: str = "250615",
    birth: str = "800310",
    value: int | str = 20000,
    deduct: int | str = 500,
    multi: str = "N",
    claims: int | str = 0,
) -> str:
    """Build one record without its policy number. Strings are used as given."""
    value_text = value if isinstance(value, str) else f"{value:06d}"
    deduct_text = deduct if isinstance(deduct, str) else f"{deduct:04d}"
    claims_text = claims if isinstance(claims, str) else f"{claims:02d}"
    return f"{cls}{terr}{eff}{birth}{value_text}{deduct_text}{multi}{claims_text}"


def edge_cases() -> Iterator[str]:
    """Yield hand-picked boundary cases."""
    for cls in CLASSES:
        for terr in TERRITORIES + UNKNOWN_TERRITORIES:
            yield body(cls=cls, terr=terr)

    # Age bands, with the birthday before, on and after the effective date.
    for age in (0, 15, 16, 20, 21, 24, 25, 64, 65, 74, 75, 94, 95):
        for month_day in ("0614", "0615", "0616"):
            yield body(birth=f"{(2025 - age) % 100:02d}{month_day}")

    # Every two-digit birth year, and effective years on both sides of the window.
    for year in range(100):
        yield body(birth=f"{year:02d}0101")
    for eff_year in (0, 29, 30, 99):
        for birth_year in (5, 29, 30, 99):
            yield body(eff=f"{eff_year:02d}0615", birth=f"{birth_year:02d}0615")

    for deduct in (0, 1, 250, 499, 500, 501, 999, 1000, 1001, 2499, 2500, 2501, 9999):
        for multi in "YN":
            yield body(deduct=deduct, multi=multi)

    for claims in (0, 1, 2, 3, 4, 5, 9, 10, 99):
        for value in (0, 1, 5000, 40000, 150000, 999999):
            yield body(claims=claims, value=value)

    # Surcharge just below and just above $999.99.
    for value in range(40700, 40760, 2):
        yield body(cls="SP", value=value, claims=4)
    # Premium just below and just above the $225.00 minimum.
    for value in range(28520, 28620, 5):
        for multi in "YN":
            yield body(cls="AN", value=value, multi=multi)

    # Records the edit step should reject, and odd ones it should accept.
    for cls in ("XX", "pl", "  ", "P "):
        yield body(cls=cls)
    yield body(cls="XX", birth="991399")
    for date in ("250015", "251315", "250600", "250632", "250230", "25 615", "ABCDEF", "      "):
        yield body(eff=date)
        yield body(birth=date)
    for bad_value in ("12 456", "      ", "-00100", "001.50", "00100A"):
        yield body(value=bad_value)
    for bad_deduct in ("    ", " 500", "5.00", "050-"):
        yield body(deduct=bad_deduct)
    for bad_claims in ("  ", " 1", "1 ", "-1", "0A"):
        yield body(claims=bad_claims)
    for multi in ("y", " ", "1"):
        yield body(multi=multi)
    yield body(birth="040229", eff="240229")
    yield body(birth="040229", eff="250228")


def random_case(rng: random.Random) -> str:
    """Build one random policy. About 1 in 100 has one damaged character."""
    eff_year = rng.choice([24, 25, 26])
    age = min(95, max(16, round(rng.gauss(47, 18))))
    birth_year = (2000 + eff_year - age) % 100
    value = min(150000, max(500, round(rng.lognormvariate(10.0, 0.65))))
    terr = rng.choice(UNKNOWN_TERRITORIES if rng.random() < 0.015 else TERRITORIES)
    text = body(
        cls=rng.choices(CLASSES, weights=[30, 38, 10, 10, 7, 5])[0],
        terr=terr,
        eff=f"{eff_year:02d}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}",
        birth=f"{birth_year:02d}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}",
        value=value,
        deduct=rng.choice([0, 250, 500, 500, 1000, 1000, 2500]),
        multi="Y" if rng.random() < 0.4 else "N",
        claims=rng.choices([0, 1, 2, 3, 4, 5], weights=[780, 130, 50, 25, 10, 5])[0],
    )
    if rng.random() < 0.01:
        position = rng.randrange(len(text))
        text = text[:position] + rng.choice(CORRUPT_CHARACTERS) + text[position + 1 :]
    return text


def generate(count: int, seed: int = DEFAULT_SEED) -> Iterator[str]:
    """Yield `count` full records: the edge cases first, then random ones."""
    rng = random.Random(seed)
    cases = edge_cases()
    for number in range(1, count + 1):
        text = next(cases, None)
        if text is None:
            text = random_case(rng)
        yield f"T{number:07d}{text}".ljust(RECORD_LENGTH)


def write_file(path: Path, count: int, seed: int = DEFAULT_SEED) -> None:
    """Write a policy file with one record per line."""
    with path.open("w", encoding="ascii", newline="\n") as handle:
        for record in generate(count, seed):
            handle.write(record + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    write_file(args.output, args.count, args.seed)
    print(f"wrote {args.count} policies to {args.output} (seed {args.seed})")


if __name__ == "__main__":
    main()
