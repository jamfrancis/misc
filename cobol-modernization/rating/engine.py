"""The rating rules, in the same order as the COBOL paragraphs."""

from __future__ import annotations

from collections.abc import Collection
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from rating.quirks import ALL_QUIRKS, Quirk
from rating.records import ZERO, Policy, RatedPolicy
from rating.tables import (
    AGE_BANDS,
    CLAIM_SURCHARGES,
    CLASS_RATES,
    DEDUCTIBLE_CREDITS,
    MINIMUM_PREMIUM,
    MULTI_POLICY_DISCOUNT,
    TERRITORY_FACTORS,
    UNKNOWN_TERRITORY_FACTOR,
)

CENT = Decimal("0.01")
SURCHARGE_LIMIT = Decimal(1000)  # WS-SURCHARGE is PIC 9(03)V99
CENTURY_PIVOT = 30
YOUNGEST_DRIVER = 14


def rate_policy(policy: Policy, keep: Collection[Quirk] = ALL_QUIRKS) -> RatedPolicy:
    """Rate one policy. `keep` lists the COBOL quirks to reproduce."""
    status = find_reject_code(policy, keep)
    if status:
        return RatedPolicy(policy=policy, status=status)

    def to_cents(amount: Decimal) -> Decimal:
        truncate = Quirk.TRUNCATE_CENTS in keep
        return amount.quantize(CENT, ROUND_DOWN if truncate else ROUND_HALF_UP)

    age = find_age(policy.effective_date, policy.birth_date, keep)
    rate = CLASS_RATES[policy.vehicle_class]
    base = to_cents(rate.flat + int(policy.value) * rate.per_hundred / 100)

    territory_factor = TERRITORY_FACTORS.get(policy.territory, UNKNOWN_TERRITORY_FACTOR)
    premium = to_cents(base * territory_factor)
    premium = to_cents(premium * age_factor(age))
    premium -= to_cents(premium * deductible_credit(int(policy.deductible)))

    surcharge = claims_surcharge(premium, int(policy.claims), keep)
    premium += surcharge

    discount_rate = MULTI_POLICY_DISCOUNT if policy.multi_policy == "Y" else ZERO
    if Quirk.MINIMUM_BEFORE_DISCOUNT in keep:
        at_minimum = premium < MINIMUM_PREMIUM
        premium = max(premium, MINIMUM_PREMIUM)
        discount = to_cents(premium * discount_rate)
        premium -= discount
    else:
        discount = to_cents(premium * discount_rate)
        premium -= discount
        at_minimum = premium < MINIMUM_PREMIUM
        premium = max(premium, MINIMUM_PREMIUM)

    return RatedPolicy(
        policy=policy,
        status="R",
        age=age,
        base=base,
        surcharge=surcharge,
        discount=discount,
        premium=premium,
        installment=(premium / 12).quantize(CENT, ROUND_HALF_UP),
        at_minimum=at_minimum,
    )


def find_reject_code(policy: Policy, keep: Collection[Quirk]) -> str:
    """Return the first reject code that applies, or an empty string.

    C is a bad class, D a bad date, N a field that is not numeric. T, an unknown
    territory, is used only when that quirk is corrected.
    """
    if policy.vehicle_class not in CLASS_RATES:
        return "C"
    if not (is_date(policy.effective_date) and is_date(policy.birth_date)):
        return "D"
    if not all(map(is_numeric, (policy.value, policy.deductible, policy.claims))):
        return "N"
    if Quirk.UNKNOWN_TERRITORY not in keep and policy.territory not in TERRITORY_FACTORS:
        return "T"
    return ""


def is_numeric(text: str) -> bool:
    """COBOL NUMERIC test for an unsigned field: digits 0-9 only."""
    return text.isascii() and text.isdigit()


def is_date(text: str) -> bool:
    """Check YYMMDD the way PRMRATE does. February 30 passes."""
    return is_numeric(text) and 1 <= int(text[2:4]) <= 12 and 1 <= int(text[4:6]) <= 31


def window_year(two_digits: str) -> int:
    """Turn a two-digit year into four digits: 00-29 is 20xx, 30-99 is 19xx."""
    year = int(two_digits)
    return (2000 if year < CENTURY_PIVOT else 1900) + year


def find_age(effective_date: str, birth_date: str, keep: Collection[Quirk]) -> int:
    """Return the driver's age on the effective date."""
    age = window_year(effective_date[:2]) - window_year(birth_date[:2])
    if Quirk.AGE_BY_YEAR not in keep and birth_date[2:] > effective_date[2:]:
        age -= 1
    if Quirk.CENTURY_WINDOW not in keep and age < YOUNGEST_DRIVER:
        age += 100
    return abs(age)  # WS-AGE is PIC 9(02), which has no sign


def age_factor(age: int) -> Decimal:
    """Return the factor of the first band that covers the age."""
    for highest, factor in AGE_BANDS:
        if age <= highest:
            return factor
    return AGE_BANDS[-1][1]


def deductible_credit(deductible: int) -> Decimal:
    """Return the credit for the largest threshold the deductible reaches."""
    for threshold, credit in DEDUCTIBLE_CREDITS:
        if deductible >= threshold:
            return credit
    return ZERO


def claims_surcharge(premium: Decimal, claims: int, keep: Collection[Quirk]) -> Decimal:
    """Return the surcharge. This step has always rounded, unlike the others."""
    if claims == 0:
        return ZERO
    percent = CLAIM_SURCHARGES[min(claims, len(CLAIM_SURCHARGES)) - 1]
    surcharge = (premium * percent).quantize(CENT, ROUND_HALF_UP)
    if Quirk.SURCHARGE_OVERFLOW in keep:
        surcharge %= SURCHARGE_LIMIT
    return surcharge
