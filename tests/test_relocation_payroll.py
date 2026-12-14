from decimal import Decimal

import pytest
from pydantic import ValidationError

from core.app.agent.outbound import check_outbound_text
from core.app.agent.tools import CalculateNetPayArgs
from core.domains.relocation.payroll import PENSION_LAW_URL, TAX_CODE_URL, georgian_employment_pay


@pytest.mark.parametrize(
    ("gross", "income_tax", "net"),
    [("3000.00", "600.00", "2400.00"), ("1234.56", "246.91", "987.65"), ("0.03", "0.01", "0.02")],
)
def test_georgian_employment_pay(gross: str, income_tax: str, net: str) -> None:
    result = georgian_employment_pay(Decimal(gross))
    assert (result["gross"], result["income_tax"], result["net"]) == (gross, income_tax, net)
    assert result["employee_pension"] == "0.00"
    assert {source["url"] for source in result["sources"]} == {TAX_CODE_URL, PENSION_LAW_URL}


def test_calculator_arguments_do_not_accept_unsupported_scenario() -> None:
    with pytest.raises(ValidationError, match="scenario"):
        CalculateNetPayArgs.model_validate({"gross_gel": "3000", "scenario": "ge_b2b"})


def test_payroll_source_is_clickable_only_in_answers_and_without_tracking() -> None:
    link = f"[Налоговый кодекс]({TAX_CODE_URL})"
    assert check_outbound_text(link, where="answer") == link
    assert TAX_CODE_URL not in check_outbound_text(link, where="cover_note")
    assert TAX_CODE_URL not in check_outbound_text(f"!{link}", where="answer")
    tracked = f"[Налоговый кодекс]({TAX_CODE_URL}?tracking=1)"
    assert "tracking=1" not in check_outbound_text(tracked, where="answer")
