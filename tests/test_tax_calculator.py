import math
import pytest
import pandas as pd
from decimal import Decimal

from fava_uk_tax_return.tax_calculator import (
    calculate_income_tax,
    generate_tax_summary,
    generate_tax_years,
    parse_tax_year,
)


def test_parse_tax_year():
    assert parse_tax_year("2023/24") == (2023, 2024)
    assert parse_tax_year("2022-23") == (2022, 2023)
    assert parse_tax_year("2021/2022") == (2021, 2022)

    with pytest.raises(ValueError):
        parse_tax_year("invalid_year")


def test_generate_tax_years():
    years = generate_tax_years("2022/23")
    assert len(years) >= 2
    assert years[0] == "2022/23"
    assert "2023/24" in years


def test_basic_rate_calculation():
    # £30,000 salary, £500 interest
    # Personal allowance: £12,570
    # Taxable salary: £30,000 - £12,570 = £17,430 at 20% = £3,486
    # Savings allowance: £1,000 (covers £500 interest completely at 0%)
    res = calculate_income_tax(total_income=30500, total_interest=500)
    assert res["savings_allowance"]["sup1"] == 500
    assert res["personal_allowance"]["sup1"] == 12570
    assert res["basic_rate"]["sup1"] == 30500 - 500 - 12570
    assert res["basic_rate"]["amount"] == (30500 - 500 - 12570) * 0.20
    assert res["income_tax"]["amount"] == (30500 - 500 - 12570) * 0.20


def test_higher_rate_calculation():
    # £60,000 salary, £1,000 interest
    # Personal allowance: £12,570
    # Savings allowance for higher rate band: £500 (covers £500 interest at 0%, remaining £500 taxed)
    # Income remaining: 61,000 - 500 - 12,570 = 47,930
    # Basic rate band: £37,700 at 20% = £7,540
    # Higher rate band: £47,930 - £37,700 = £10,230 at 40% = £4,092
    # Total tax = £7,540 + £4,092 = £11,632
    res = calculate_income_tax(total_income=61000, total_interest=1000)
    assert res["savings_allowance"]["sup1"] == 500
    assert res["personal_allowance"]["sup1"] == 12570
    assert res["basic_rate"]["amount"] == 37700 * 0.20
    assert res["higher_rate"]["amount"] == (47930 - 37700) * 0.40
    assert res["income_tax"]["amount"] == pytest.approx(7540 + 4092)


def test_starting_rate_for_savings():
    # Non-savings income low (£14,000) + £2,000 interest
    # Non-savings income = £14,000 (< £17,570)
    # Starting rate allowance = 5000 - (14000 - 12570) = 5000 - 1430 = £3,570
    # Entire £2,000 interest covered by savings allowance
    res = calculate_income_tax(total_income=16000, total_interest=2000)
    assert res["savings_allowance"]["sup1"] == 2000
    assert res["personal_allowance"]["sup1"] == 12570
    # Remaining taxable: 16000 - 2000 - 12570 = 1430 at 20% = 286
    assert res["basic_rate"]["amount"] == 1430 * 0.20


def test_tax_summary_with_flooring():
    employments_df = pd.DataFrame([
        {"payee": "Employer A", "taxable_income": Decimal("25000.80"), "benefit_gbp": Decimal("150.50")},
        {"payee": "Employer B", "taxable_income": Decimal("15000.40"), "benefit_gbp": Decimal("0.00")},
    ])
    interests_df = pd.DataFrame([
        {"country": "United Kingdom", "interest_gbp": Decimal("500.90")},
        {"country": "Hong Kong", "interest_gbp": Decimal("800.75")},
    ])
    paye_df = pd.DataFrame([
        {"paye_gbp": Decimal("4000.00")},
    ])

    summary = generate_tax_summary(employments_df, interests_df, paye_df)

    # Salaries: floor(25000.80) + floor(15000.40) = 25000 + 15000 = 40000
    assert summary["income"]["total_salaries"]["amount"] == 40000.0
    # Benefits: floor(150.50) + floor(0.00) = 150.0
    assert summary["income"]["total_benefits"]["amount"] == 150.0
    # UK interest: floor(500.90) = 500.0
    assert summary["income"]["uk_interest"]["amount"] == 500.0
    # Foreign savings: floor(800.75) = 800.0
    assert summary["income"]["foreign_savings"]["amount"] == 800.0
    # Total income: 40000 + 150 + 500 + 800 = 41450
    assert summary["income"]["total_income"]["amount"] == 41450.0

    assert summary["tax_deducted"]["paye"]["amount"] == 4000.0
    expected_tax = summary["calculation"]["income_tax"]["amount"]
    assert summary["tax_deducted"]["total_income_tax_due"]["amount"] == expected_tax - 4000.0


def test_marriage_allowance_recipient():
    # £30,000 salary
    # Normal tax: (30,000 - 12,570) * 0.20 = 17,430 * 0.20 = £3,486.00
    # Recipient gets £252.00 relief -> £3,486.00 - £252.00 = £3,234.00
    res = calculate_income_tax(total_income=30000, total_interest=0, marriage_allowance="recipient", tax_year="2023/24")
    assert res["personal_allowance"]["sup1"] == 12570.0
    assert "marriage_allowance_relief" in res
    assert res["marriage_allowance_relief"]["amount"] == -252.0
    assert res["income_tax"]["amount"] == pytest.approx(3486.0 - 252.0)

    # Capped relief when tax liability is low (e.g. £100 tax liability)
    # Income = 12570 + 500 = 13070 -> Tax before relief = 500 * 0.20 = £100
    # Relief capped at £100 -> Final tax = £0.00
    res_low = calculate_income_tax(total_income=13070, total_interest=0, marriage_allowance="recipient", tax_year="2023/24")
    assert res_low["marriage_allowance_relief"]["amount"] == -100.0
    assert res_low["income_tax"]["amount"] == 0.0


def test_marriage_allowance_transferor():
    # £30,000 salary
    # Transferor personal allowance: 12,570 - 1,260 = £11,310
    # Taxable: 30,000 - 11,310 = £18,690 at 20% = £3,738.00
    res = calculate_income_tax(total_income=30000, total_interest=0, marriage_allowance="transferor", tax_year="2023/24")
    assert res["personal_allowance"]["sup1"] == 11310.0
    assert res["basic_rate"]["sup1"] == 30000 - 11310
    assert res["income_tax"]["amount"] == pytest.approx((30000 - 11310) * 0.20)
    assert "marriage_allowance_relief" not in res


def test_marriage_allowance_prior_year_2020():
    # For 2020/21: transfer amount is £1,250, relief is £250
    res = calculate_income_tax(total_income=30000, total_interest=0, marriage_allowance="recipient", tax_year="2020/21")
    assert res["marriage_allowance_relief"]["amount"] == -250.0
    assert res["marriage_allowance_relief"]["sup1"] == 1250.0

