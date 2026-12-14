"""Monthly GEL payroll for a standard Georgian employment scenario."""

from decimal import ROUND_HALF_UP, Decimal

TAX_CODE_URL = "https://www.matsne.gov.ge/en/document/view/1043717"
PENSION_LAW_URL = "https://matsne.gov.ge/en/document/view/4280127?impose=translateEn"
CHECKED_AT = "2026-12-14"
INCOME_TAX_RATE = Decimal("0.20")
TETRI = Decimal("0.01")


def georgian_employment_pay(gross: Decimal) -> dict:
    """Ordinary taxable salary, local withholding, foreign employee without permanent residence."""
    income_tax = (gross * INCOME_TAX_RATE).quantize(TETRI, rounding=ROUND_HALF_UP)
    return {
        "gross": f"{gross:.2f}",
        "income_tax": f"{income_tax:.2f}",
        "employee_pension": "0.00",
        "net": f"{gross - income_tax:.2f}",
        "currency": "GEL",
        "period": "month",
        "checked_at": CHECKED_AT,
        "sources": [
            {
                "title": "Налоговый кодекс Грузии, ст. 81(1) и 154(1)(a)",
                "url": TAX_CODE_URL,
                "quote": (
                    "A natural person's taxable income shall be taxed at the rate of 20%, "
                    "unless otherwise provided for by this Code."
                ),
            },
            {
                "title": "Закон Грузии о накопительной пенсии, ст. 1(4)",
                "url": PENSION_LAW_URL,
                "quote": (
                    "foreign citizens having permanent residence permits and stateless persons "
                    "having permanent residence permits in Georgia"
                ),
            },
        ],
    }
