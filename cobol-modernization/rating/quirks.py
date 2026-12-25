"""The odd behaviors of the COBOL program, each with a name and a switch.

A quirk that is "kept" makes the port act like the COBOL program. A quirk that is
"corrected" makes the port do what a reader would probably expect instead. The
default keeps all of them. The choice belongs to the business.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import Enum


class Quirk(Enum):
    """One behavior that a careless rewrite would change without telling anyone."""

    TRUNCATE_CENTS = "truncate-cents"
    CENTURY_WINDOW = "century-window"
    AGE_BY_YEAR = "age-by-year"
    UNKNOWN_TERRITORY = "unknown-territory"
    SURCHARGE_OVERFLOW = "surcharge-overflow"
    MINIMUM_BEFORE_DISCOUNT = "minimum-before-discount"


KEPT: dict[Quirk, str] = {
    Quirk.TRUNCATE_CENTS: (
        "Base, territory, age, credit and discount amounts drop fractions of a cent"
    ),
    Quirk.CENTURY_WINDOW: ("Birth years 00-29 mean 2000-2029, and a negative age loses its sign"),
    Quirk.AGE_BY_YEAR: "Age is effective year minus birth year, ignoring month and day",
    Quirk.UNKNOWN_TERRITORY: "An unknown territory is rated at factor 1.000 with no warning",
    Quirk.SURCHARGE_OVERFLOW: "A claims surcharge of $1,000 or more loses its thousands digit",
    Quirk.MINIMUM_BEFORE_DISCOUNT: ("The $225 minimum is applied before the multi-policy discount"),
}

CORRECTED: dict[Quirk, str] = {
    Quirk.TRUNCATE_CENTS: "Round each of those amounts to the nearest cent, half up",
    Quirk.CENTURY_WINDOW: "If the driver would be under 14, use the century before",
    Quirk.AGE_BY_YEAR: "Subtract one year if the birthday has not happened yet",
    Quirk.UNKNOWN_TERRITORY: "Reject the policy with status T so a person can fix the code",
    Quirk.SURCHARGE_OVERFLOW: "Charge the full surcharge",
    Quirk.MINIMUM_BEFORE_DISCOUNT: "Take the discount first, then apply the minimum",
}

ALL_QUIRKS: frozenset[Quirk] = frozenset(Quirk)


def keep_all_except(corrected: Iterable[Quirk]) -> frozenset[Quirk]:
    """Return the set of quirks to keep after correcting the given ones."""
    return ALL_QUIRKS - frozenset(corrected)
