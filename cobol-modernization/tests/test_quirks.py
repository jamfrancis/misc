"""One hand-worked example for each quirk, kept and corrected."""

from __future__ import annotations

from decimal import Decimal

import pytest
from generate_policies import body

from rating.engine import rate_policy
from rating.quirks import CORRECTED, KEPT, Quirk, keep_all_except
from rating.records import Policy

# The starting policy is class PL, territory 040, value $20,000, deductible $500, a
# 45-year-old driver and no claims. Base 310.00 + 200 x 0.853 = 480.60. The 5% credit
# is 24.03, so the premium is 456.57. Each example changes only the fields it names.
EXAMPLES = [
    # 264.75 + 200.01 x 0.718 = 408.35718
    (Quirk.TRUNCATE_CENTS, {"cls": "FM", "value": 20001, "deduct": 0}, "408.35", "408.36"),
    # Born in 1928. Read as 2028, age -3 is stored as 3 (x 1.850). The real age is 97 (x 1.310).
    (Quirk.CENTURY_WINDOW, {"birth": "280101"}, "844.66", "598.11"),
    # Born 2000-12-31, effective 2025-06-15. By year 25 (x 1.000), by birthday 24 (x 1.425).
    (Quirk.AGE_BY_YEAR, {"birth": "001231"}, "456.57", "650.61"),
    (Quirk.UNKNOWN_TERRITORY, {"terr": "999"}, "456.57", "0.00"),
    # 1689.77 before a surcharge of 1267.33, which is stored as 267.33.
    (Quirk.SURCHARGE_OVERFLOW, {"cls": "SP", "value": 60000, "claims": 4}, "1957.10", "2957.10"),
    # 133.43 before the minimum. Kept: 225.00 less 8.5%. Corrected: 122.09 raised to 225.00.
    (
        Quirk.MINIMUM_BEFORE_DISCOUNT,
        {"cls": "AN", "value": 5000, "multi": "Y"},
        "205.88",
        "225.00",
    ),
]


@pytest.mark.parametrize(
    ("quirk", "fields", "kept", "corrected"), EXAMPLES, ids=[e[0].value for e in EXAMPLES]
)
def test_quirk(quirk: Quirk, fields: dict[str, str | int], kept: str, corrected: str) -> None:
    policy = Policy.parse("T0000001" + body(**fields))  # type: ignore[arg-type]
    assert rate_policy(policy).premium == Decimal(kept)
    assert rate_policy(policy, keep_all_except([quirk])).premium == Decimal(corrected)
    # Correcting the other quirks changes nothing here, so the example isolates one of
    # them. Truncation is left out because it touches almost every policy.
    others = set(Quirk) - {quirk, Quirk.TRUNCATE_CENTS}
    assert rate_policy(policy, keep_all_except(others)).premium == Decimal(kept)


def test_every_quirk_is_documented_and_has_an_example() -> None:
    assert set(Quirk) == KEPT.keys() == CORRECTED.keys() == {example[0] for example in EXAMPLES}


def test_unknown_territory_is_rejected_when_corrected() -> None:
    policy = Policy.parse("T0000001" + body(terr="999"))
    assert rate_policy(policy).status == "R"
    assert rate_policy(policy, keep_all_except([Quirk.UNKNOWN_TERRITORY])).status == "T"
