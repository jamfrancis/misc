"""Rate tables copied from PRMRATE. Every rate is made up."""

from __future__ import annotations

from decimal import Decimal
from typing import NamedTuple


class ClassRate(NamedTuple):
    """Flat charge, plus a rate per $100 of insured value."""

    flat: Decimal
    per_hundred: Decimal


CLASS_RATES: dict[str, ClassRate] = {
    "PL": ClassRate(Decimal("310.00"), Decimal("0.853")),
    "CM": ClassRate(Decimal("355.50"), Decimal("0.987")),
    "BU": ClassRate(Decimal("420.25"), Decimal("1.241")),
    "FM": ClassRate(Decimal("264.75"), Decimal("0.718")),
    "SP": ClassRate(Decimal("610.50"), Decimal("1.947")),
    "AN": ClassRate(Decimal("120.00"), Decimal("0.409")),
}

TERRITORY_FACTORS: dict[str, Decimal] = {
    "010": Decimal("1.275"),
    "020": Decimal("1.140"),
    "030": Decimal("1.085"),
    "040": Decimal("1.000"),
    "050": Decimal("0.965"),
    "060": Decimal("0.930"),
    "070": Decimal("0.885"),
    "080": Decimal("1.195"),
}
UNKNOWN_TERRITORY_FACTOR = Decimal("1.000")

# (highest age in the band, factor)
AGE_BANDS: list[tuple[int, Decimal]] = [
    (20, Decimal("1.850")),
    (24, Decimal("1.425")),
    (64, Decimal("1.000")),
    (74, Decimal("1.085")),
    (99, Decimal("1.310")),
]

# (lowest deductible that earns the credit, credit), largest first
DEDUCTIBLE_CREDITS: list[tuple[int, Decimal]] = [
    (2500, Decimal("0.210")),
    (1000, Decimal("0.125")),
    (500, Decimal("0.050")),
]

# Surcharge for 1, 2, 3, and 4 or more claims
CLAIM_SURCHARGES: list[Decimal] = [
    Decimal("0.100"),
    Decimal("0.225"),
    Decimal("0.450"),
    Decimal("0.750"),
]

MINIMUM_PREMIUM = Decimal("225.00")
MULTI_POLICY_DISCOUNT = Decimal("0.085")
