"""Hand-worked checks of the ordinary rules, limits and file handling."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from generate_policies import body

from rating.batch import run_batch
from rating.engine import rate_policy
from rating.records import Policy, RatedPolicy


def rate(**fields: str | int) -> RatedPolicy:
    """Rate the generator's standard policy with some fields changed."""
    return rate_policy(Policy.parse("T0000001" + body(**fields)))  # type: ignore[arg-type]


def test_standard_policy_output_record() -> None:
    # Base 480.60, premium 456.57, and 456.57 / 12 = 38.0475 rounds to 38.05.
    expected = "T0000001PL0404500480600000000000000000456570003805NR"
    assert rate().format() == expected


@pytest.mark.parametrize(
    ("cls", "base"),
    [
        ("PL", "480.60"),
        ("CM", "552.90"),
        ("BU", "668.45"),
        ("FM", "408.35"),
        ("SP", "999.90"),
        ("AN", "201.80"),
    ],
)
def test_base_by_class(cls: str, base: str) -> None:
    assert rate(cls=cls).base == Decimal(base)


@pytest.mark.parametrize(
    ("terr", "premium"),
    [
        ("010", "612.76"),
        ("020", "547.88"),
        ("030", "521.45"),
        ("040", "480.60"),
        ("050", "463.77"),
        ("060", "446.95"),
        ("070", "425.33"),
        ("080", "574.31"),
    ],
)
def test_territory_factor(terr: str, premium: str) -> None:
    assert rate(terr=terr, deduct=0).premium == Decimal(premium)


@pytest.mark.parametrize(
    ("birth_year", "premium"),
    [
        ("05", "889.11"),  # 20
        ("04", "684.85"),  # 21
        ("01", "684.85"),  # 24
        ("00", "480.60"),  # 25
        ("61", "480.60"),  # 64
        ("60", "521.45"),  # 65
        ("51", "521.45"),  # 74
        ("50", "629.58"),  # 75
        ("30", "629.58"),  # 95, the first year read as 19xx
        ("29", "889.11"),  # read as 2029
    ],
)
def test_age_band_edges(birth_year: str, premium: str) -> None:
    assert rate(birth=f"{birth_year}0101", deduct=0).premium == Decimal(premium)


@pytest.mark.parametrize(
    ("deduct", "premium"),
    [
        (499, "480.60"),
        (500, "456.57"),
        (999, "456.57"),
        (1000, "420.53"),
        (2499, "420.53"),
        (2500, "379.68"),
    ],
)
def test_deductible_credit_edges(deduct: int, premium: str) -> None:
    assert rate(deduct=deduct).premium == Decimal(premium)


@pytest.mark.parametrize(
    ("claims", "surcharge"),
    [(0, "0.00"), (1, "45.66"), (2, "102.73"), (3, "205.46"), (4, "342.43"), (99, "342.43")],
)
def test_claims_surcharge_rounds_half_up(claims: int, surcharge: str) -> None:
    assert rate(claims=claims).surcharge == Decimal(surcharge)


def test_premium_of_exactly_the_minimum_is_not_flagged() -> None:
    # 120.00 + 256.73 x 0.409 = 225.00257, which is cut to 225.00.
    exact, below = (rate(cls="AN", value=v, deduct=0) for v in (25673, 25672))
    assert (exact.premium, exact.at_minimum) == (Decimal("225.00"), False)
    assert (below.premium, below.at_minimum) == (Decimal("225.00"), True)


@pytest.mark.parametrize("flag", ["N", "y", " ", "1"])
def test_only_capital_y_earns_the_discount(flag: str) -> None:
    assert rate(multi=flag).discount == 0


@pytest.mark.parametrize(
    ("fields", "status"),
    [
        ({"cls": "XX"}, "C"),
        ({"cls": "pl"}, "C"),
        ({"cls": "XX", "eff": "251399", "value": "ABCDEF"}, "C"),
        ({"eff": "251301"}, "D"),
        ({"eff": "250001"}, "D"),
        ({"birth": "800132"}, "D"),
        ({"birth": "800100"}, "D"),
        ({"birth": "      ", "value": "ABCDEF"}, "D"),
        ({"eff": "250230"}, "R"),
        ({"value": " 20000"}, "N"),
        ({"value": "-20000"}, "N"),
        ({"value": "\u0662" * 6}, "N"),  # Arabic digits, which int() would accept
        ({"deduct": "5.00"}, "N"),
        ({"claims": " 1"}, "N"),
    ],
)
def test_edit_codes(fields: dict[str, str | int], status: str) -> None:
    rated = rate(**fields)
    assert rated.status == status
    if status != "R":
        assert rated.premium == 0


def run(folder: Path, data: bytes) -> tuple[bytes, str]:
    """Run the batch on raw bytes and return the rated file and the report."""
    (folder / "in").write_bytes(data)
    run_batch(folder / "in", folder / "rated", folder / "report")
    return (folder / "rated").read_bytes(), (folder / "report").read_text(encoding="ascii")


def test_empty_file_gives_a_report_of_zeros(tmp_path: Path) -> None:
    rated, report = run(tmp_path, b"")
    assert rated == b""
    assert "RECORDS READ                           0\n" in report


def test_hash_total_drops_digits_past_eight(tmp_path: Path) -> None:
    record = ("T0000001" + body(value=999999) + "\n").encode()
    _, report = run(tmp_path, record * 101)  # 100,999,899
    assert report.endswith("HASH TOTAL OF INSURED VALUE     00999899\n")


def test_policy_number_with_a_byte_outside_ascii(tmp_path: Path) -> None:
    rated, _ = run(tmp_path, b"T00\xe90001" + body().encode() + b"\n")
    assert rated.startswith(b"T00\xe90001PL040")


@pytest.mark.parametrize("control", [b"\0", b"\t", b"\r"])
def test_control_character_stops_the_run(tmp_path: Path, control: bytes) -> None:
    with pytest.raises(ValueError, match=r"line 2 .* control character"):
        run(tmp_path, b"\n".join([b"T0000001", b"T00" + control + b"0002PL", b"T0000003"]))
