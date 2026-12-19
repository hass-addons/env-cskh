"""Vietnam household electricity bill (QĐ 2892/QĐ-BCT, from 2026-11-01)."""

from __future__ import annotations

# (kWh quota at 1 household, price VND/kWh excluding VAT). Last quota None = unlimited.
HOUSEHOLD_TIERS = (
    (100, 1901),
    (100, 2289),
    (200, 2894),
    (300, 3456),
    (None, 3844),
)
DEFAULT_VAT_PERCENT = 8.0


def calc_household_bill(
    kwh: float,
    vat_percent: float = DEFAULT_VAT_PERCENT,
    households: int = 1,
) -> dict:
    """Tiered household bill for a full calendar month; kWh rounded to integer like EVN."""
    usage = max(int(round(float(kwh or 0))), 0)
    remaining = usage
    households = max(int(households), 1)
    vat_percent = float(vat_percent)
    tiers: list[dict] = []
    pretax = 0
    for index, (quota, price) in enumerate(HOUSEHOLD_TIERS, start=1):
        cap = None if quota is None else quota * households
        take = remaining if cap is None else min(remaining, cap)
        amount = take * price
        tiers.append({"tier": index, "kwh": take, "price": price, "amount": amount})
        pretax += amount
        remaining -= take
        if remaining <= 0:
            break
    vat_amount = int(round(pretax * vat_percent / 100.0))
    return {
        "kwh": usage,
        "households": households,
        "vat_percent": vat_percent,
        "pretax": pretax,
        "vat_amount": vat_amount,
        "total": pretax + vat_amount,
        "tiers": tiers,
    }
