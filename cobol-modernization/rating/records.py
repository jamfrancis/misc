"""Fixed-width records: the policy file coming in and the rated file going out."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

POLICY_LENGTH = 80
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class Policy:
    """One input record. Fields stay as text until the edit step has checked them."""

    number: str
    vehicle_class: str
    territory: str
    effective_date: str
    birth_date: str
    value: str
    deductible: str
    multi_policy: str
    claims: str

    @classmethod
    def parse(cls, line: str) -> Policy:
        """Cut one line into fields. Short lines are padded with spaces."""
        record = line.ljust(POLICY_LENGTH)
        return cls(
            number=record[0:8],
            vehicle_class=record[8:10],
            territory=record[10:13],
            effective_date=record[13:19],
            birth_date=record[19:25],
            value=record[25:31],
            deductible=record[31:35],
            multi_policy=record[35:36],
            claims=record[36:38],
        )


@dataclass(frozen=True)
class RatedPolicy:
    """One output record."""

    policy: Policy
    status: str
    age: int = 0
    base: Decimal = ZERO
    surcharge: Decimal = ZERO
    discount: Decimal = ZERO
    premium: Decimal = ZERO
    installment: Decimal = ZERO
    at_minimum: bool = False

    @property
    def is_rated(self) -> bool:
        return self.status == "R"

    def format(self) -> str:
        """Lay the record out as PRMRATE does. Money has no decimal point."""
        return "".join(
            [
                self.policy.number,
                self.policy.vehicle_class,
                self.policy.territory,
                # The field holds two digits. Ages over 99 can only occur when the
                # century window is corrected; they are written as 99.
                f"{min(self.age, 99):02d}",
                _money(self.base),
                _money(self.surcharge),
                _money(self.discount),
                _money(self.premium),
                _money(self.installment),
                "Y" if self.at_minimum else "N",
                self.status,
            ]
        )


def _money(amount: Decimal) -> str:
    """Format as PIC 9(5)V99: seven digits, cents last."""
    return f"{int(amount * 100):07d}"
