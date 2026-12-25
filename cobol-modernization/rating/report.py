"""The control report: counts and totals for the whole run."""

from __future__ import annotations

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

from rating.records import ZERO, RatedPolicy
from rating.tables import CLASS_RATES

HASH_TOTAL_LIMIT = 10**8  # TOT-HASH-VALUE is PIC 9(08)
FORM_FEED = "\f"  # the COBOL program starts the report on a new page


class ControlReport:
    """Adds up rated policies and prints the totals."""

    def __init__(self) -> None:
        self.read = 0
        self.statuses: Counter[str] = Counter()
        self.at_minimum = 0
        self.multi_policy = 0
        self.with_claims = 0
        self.surcharges = ZERO
        self.discounts = ZERO
        self.premium = ZERO
        self.hash_total = 0
        self.class_counts: Counter[str] = Counter()
        self.class_premium = dict.fromkeys(CLASS_RATES, ZERO)

    def add(self, rated: RatedPolicy) -> None:
        """Add one policy to the totals. Rejects are only counted."""
        self.read += 1
        self.statuses[rated.status] += 1
        if not rated.is_rated:
            return
        policy = rated.policy
        self.at_minimum += rated.at_minimum
        self.multi_policy += policy.multi_policy == "Y"
        self.with_claims += int(policy.claims) > 0
        self.surcharges += rated.surcharge
        self.discounts += rated.discount
        self.premium += rated.premium
        self.hash_total = (self.hash_total + int(policy.value)) % HASH_TOTAL_LIMIT
        self.class_counts[policy.vehicle_class] += 1
        self.class_premium[policy.vehicle_class] += rated.premium

    def lines(self) -> list[str]:
        """Return the report as text lines."""
        lines = [
            f"{FORM_FEED}PRMRATE   AUTO RATING CONTROL REPORT (FICTIONAL CO)",
            "",
            f"{'CLASS':<10}{'POLICIES':>10}{'PREMIUM':>18}{'AVERAGE':>16}",
        ]
        for code in CLASS_RATES:
            count, premium = self.class_counts[code], self.class_premium[code]
            average = ZERO
            if count:
                average = (premium / count).quantize(Decimal("0.01"), ROUND_HALF_UP)
            lines.append(f"{code:<10}{count:>10,}    {premium:>14,.2f}      {average:>9,.2f}")
        lines.append("")
        counts = [
            ("RECORDS READ", self.read),
            ("POLICIES RATED", self.statuses["R"]),
            ("REJECTED - BAD CLASS", self.statuses["C"]),
            ("REJECTED - BAD DATE", self.statuses["D"]),
            ("REJECTED - NOT NUMERIC", self.statuses["N"]),
        ]
        if self.statuses["T"]:  # only when the unknown-territory quirk is corrected
            counts.append(("REJECTED - BAD TERRITORY", self.statuses["T"]))
        counts += [
            ("AT MINIMUM PREMIUM", self.at_minimum),
            ("WITH MULTI-POLICY DISCOUNT", self.multi_policy),
            ("WITH CLAIMS SURCHARGE", self.with_claims),
        ]
        lines += [f"{label:<30}{count:>10,}" for label, count in counts]
        lines.append("")
        lines += [
            f"{'TOTAL SURCHARGES':<26}{self.surcharges:>14,.2f}",
            f"{'TOTAL DISCOUNTS':<26}{self.discounts:>14,.2f}",
            f"{'TOTAL PREMIUM':<26}{self.premium:>14,.2f}",
            f"{'HASH TOTAL OF INSURED VALUE':<32}{self.hash_total:08d}",
        ]
        return lines
