import datetime
import math
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple, Union
import pandas as pd


def parse_tax_year(tax_year_str: str) -> Tuple[int, int]:
    """
    Parses a tax year string (e.g. '2023/24' or '2023-24' or '2023/2024')
    into (start_year, end_year), e.g. (2023, 2024).
    """
    cleaned = tax_year_str.strip().replace("-", "/")
    parts = cleaned.split("/")
    if len(parts) != 2:
        raise ValueError(f"Invalid tax year format '{tax_year_str}'. Expected format like '2023/24'.")
    
    start_year = int(parts[0])
    if len(parts[1]) == 2:
        end_year = (start_year // 100) * 100 + int(parts[1])
    else:
        end_year = int(parts[1])
    return start_year, end_year


def generate_tax_years(first_tax_year_str: str) -> List[str]:
    """
    Generates tax year labels (e.g. ['2022/23', '2023/24', '2024/25'])
    starting from first_tax_year_str up to the current UK tax year.
    """
    start_first, _ = parse_tax_year(first_tax_year_str)
    now = datetime.datetime.now()
    if (now.month, now.day) < (4, 6):
        current_start_year = now.year - 1
    else:
        current_start_year = now.year

    years = []
    for y in range(start_first, current_start_year + 1):
        years.append(f"{y}/{(y + 1) % 100:02d}")
    return years


def get_marriage_allowance_values(tax_year_str: Optional[str] = None) -> Tuple[float, float]:
    """
    Returns (transfer_amount, tax_reduction) for Marriage Allowance in the given tax year.
    For tax years 2021/22 and later: (£1,260.00, £252.00).
    For 2020/21 or earlier: (£1,250.00, £250.00).
    """
    if tax_year_str:
        try:
            start_year, _ = parse_tax_year(tax_year_str)
            if start_year <= 2020:
                return (1250.0, 250.0)
        except Exception:
            pass
    return (1260.0, 252.0)


def calculate_income_tax(
    total_income: float,
    total_interest: float,
    marriage_allowance: Optional[str] = None,
    tax_year: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Calculates UK Self Assessment Income Tax breakdown according to standard HMRC rules.
    - Total Income & Interest
    - Savings Allowance / Starting Rate for Savings
    - Personal Allowance (£12,570 or adjusted if Marriage Allowance transferor)
    - Basic Rate (20% on £37,700 band)
    - Higher Rate (40% on band up to £125,140)
    - Additional Rate (45% on > £125,140)
    - Marriage Allowance tax relief deduction (if recipient)
    """
    remaining_income = float(total_income)
    interest = float(total_interest)

    norm_ma = (marriage_allowance or "").strip().lower()
    transfer_amount, max_relief = get_marriage_allowance_values(tax_year)

    if norm_ma == "transferor":
        standard_personal_allowance = 12570.0 - transfer_amount
    else:
        standard_personal_allowance = 12570.0

    # Determine standard income tax band
    basic_threshold = standard_personal_allowance + 37700.0
    if remaining_income <= basic_threshold:
        income_tax_band = "basic_rate"
    elif remaining_income <= 125140.0:
        income_tax_band = "higher_rate"
    else:
        income_tax_band = "additional_rate"

    # Determine Personal Savings Allowance
    if income_tax_band == "basic_rate":
        savings_allowance = 1000.0
    elif income_tax_band == "higher_rate":
        savings_allowance = 500.0
    else:
        savings_allowance = 0.0

    # Starting rate for savings if non-savings income is below allowance + 5000
    non_savings_income = remaining_income - interest
    savings_limit = standard_personal_allowance + 5000.0
    if non_savings_income < savings_limit:
        starting_rate_savings = 5000.0 - max((non_savings_income - standard_personal_allowance), 0.0)
        savings_allowance = max(savings_allowance, starting_rate_savings)

    calculation: Dict[str, Any] = {}

    # 1. Savings Allowance applied to interest
    savings_allowance_used = min(interest, savings_allowance)
    calculation["savings_allowance"] = {
        "title": "Savings allowance",
        "sup1": savings_allowance_used,
        "sup2": 0,
        "amount": 0.0,
        "highlight": False,
    }
    remaining_income -= savings_allowance_used

    # 2. Personal Allowance
    personal_allowance_used = min(standard_personal_allowance, max(remaining_income, 0.0))
    pa_title = (
        f"Personal allowance (less £{transfer_amount:,.0f} Marriage Allowance transferred)"
        if norm_ma == "transferor"
        else "Personal allowance"
    )
    calculation["personal_allowance"] = {
        "title": pa_title,
        "sup1": personal_allowance_used,
        "sup2": 0,
        "amount": 0.0,
        "highlight": False,
    }
    remaining_income -= personal_allowance_used

    # 3. Basic Rate (20% on up to £37,700 above personal allowance)
    if remaining_income > 0:
        basic_band_limit = 37700.0
        basic_taxable = min(remaining_income, basic_band_limit)
        calculation["basic_rate"] = {
            "title": "Basic rate",
            "sup1": basic_taxable,
            "sup2": 20,
            "amount": basic_taxable * 0.20,
            "highlight": False,
        }
        remaining_income -= basic_taxable

    # 4. Higher Rate (40% on band up to 125,140)
    if remaining_income > 0:
        higher_band_limit = max(125140.0 - (standard_personal_allowance + 37700.0), 0.0)
        higher_taxable = min(remaining_income, higher_band_limit)
        calculation["higher_rate"] = {
            "title": "Higher rate",
            "sup1": higher_taxable,
            "sup2": 40,
            "amount": higher_taxable * 0.40,
            "highlight": False,
        }
        remaining_income -= higher_taxable

    # 5. Additional Rate (45% on remainder over 125,140)
    if remaining_income > 0:
        additional_taxable = remaining_income
        calculation["additional_rate"] = {
            "title": "Additional rate",
            "sup1": additional_taxable,
            "sup2": 45,
            "amount": additional_taxable * 0.45,
            "highlight": False,
        }

    total_tax_before_relief = sum(item["amount"] for item in calculation.values())

    # 6. Marriage Allowance Relief (if recipient)
    if norm_ma == "recipient":
        relief_applied = min(total_tax_before_relief, max_relief)
        calculation["marriage_allowance_relief"] = {
            "title": "Marriage Allowance tax relief",
            "sup1": transfer_amount,
            "sup2": 20,
            "amount": -relief_applied,
            "highlight": False,
        }
        final_tax_due = max(0.0, total_tax_before_relief - relief_applied)
    else:
        final_tax_due = total_tax_before_relief

    calculation["income_tax"] = {
        "title": "Income Tax due",
        "amount": final_tax_due,
        "highlight": True,
    }

    return calculation


def generate_tax_summary(
    employments_df: pd.DataFrame,
    interests_df: pd.DataFrame,
    paye_df: pd.DataFrame,
    marriage_allowance: Optional[str] = None,
    tax_year: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Aggregates employment, savings, and PAYE tax records to construct the complete summary.
    Applies HMRC flooring rules to individual income sources and Marriage Allowance adjustments.
    """
    # Total Salaries floored by employer
    if not employments_df.empty and "payee" in employments_df.columns and "taxable_income" in employments_df.columns:
        salary_by_payee = employments_df.groupby("payee")["taxable_income"].sum()
        total_salaries = float(salary_by_payee.apply(math.floor).sum())
    else:
        total_salaries = 0.0

    # Total Benefits floored by employer
    if not employments_df.empty and "payee" in employments_df.columns and "benefit_gbp" in employments_df.columns:
        benefits_by_payee = employments_df.groupby("payee")["benefit_gbp"].sum()
        total_benefits = float(benefits_by_payee.apply(math.floor).sum())
    else:
        total_benefits = 0.0

    # Foreign Savings floored by country
    if not interests_df.empty and "country" in interests_df.columns and "interest_gbp" in interests_df.columns:
        foreign_df = interests_df[interests_df["country"] != "United Kingdom"]
        if not foreign_df.empty:
            foreign_savings = float(foreign_df.groupby("country")["interest_gbp"].sum().apply(math.floor).sum())
        else:
            foreign_savings = 0.0
    else:
        foreign_savings = 0.0

    # UK Interest floored by country
    if not interests_df.empty and "country" in interests_df.columns and "interest_gbp" in interests_df.columns:
        uk_df = interests_df[interests_df["country"] == "United Kingdom"]
        if not uk_df.empty:
            uk_interest = float(uk_df.groupby("country")["interest_gbp"].sum().apply(math.floor).sum())
        else:
            uk_interest = 0.0
    else:
        uk_interest = 0.0

    norm_ma = (marriage_allowance or "").strip().lower()
    transfer_amount, max_relief = get_marriage_allowance_values(tax_year)

    if norm_ma == "transferor":
        personal_allowance = 12570.0 - transfer_amount
    else:
        personal_allowance = 12570.0

    total_income = total_salaries + total_benefits + foreign_savings + uk_interest
    taxable_income = max(total_income - personal_allowance, 0.0)

    # Tax calculation
    calculation = calculate_income_tax(
        total_income,
        foreign_savings + uk_interest,
        marriage_allowance=norm_ma,
        tax_year=tax_year,
    )

    # PAYE tax deducted
    if not paye_df.empty and "paye_gbp" in paye_df.columns:
        paye_deducted = float(paye_df["paye_gbp"].sum())
    else:
        paye_deducted = 0.0

    total_tax_due = calculation["income_tax"]["amount"]
    net_tax_due = total_tax_due - paye_deducted

    relief_amount = (
        abs(calculation.get("marriage_allowance_relief", {}).get("amount", 0.0))
        if norm_ma == "recipient"
        else 0.0
    )

    pa_title = (
        f"Personal allowance (less £{transfer_amount:,.0f} Marriage Allowance transferred)"
        if norm_ma == "transferor"
        else "Personal allowance"
    )

    return {
        "income": {
            "total_salaries": {"amount": total_salaries, "highlight": False, "title": "Pay from all employments"},
            "total_benefits": {"amount": total_benefits, "highlight": False, "title": "Benefits and expenses received"},
            "foreign_savings": {"amount": foreign_savings, "highlight": False, "title": "Foreign savings"},
            "uk_interest": {"amount": uk_interest, "highlight": False, "title": "Interest from UK banks, building societies etc"},
            "total_income": {"amount": total_income, "highlight": True, "title": "Total income received"},
            "personal_allowance": {"amount": personal_allowance, "highlight": False, "title": pa_title},
            "taxable_income": {"amount": taxable_income, "highlight": True, "title": "Total taxable income"},
        },
        "calculation": calculation,
        "tax_deducted": {
            "paye": {"amount": paye_deducted, "highlight": False, "title": "Tax deducted by employer (PAYE)"},
            "total_tax_deducted": {"amount": paye_deducted, "highlight": True, "title": "Total tax deducted"},
            "total_income_tax_due": {"amount": net_tax_due, "highlight": True, "title": "Total Income Tax due" if net_tax_due >= 0 else "Total Income Tax refund due"},
        },
        "summary_metrics": {
            "total_income": total_income,
            "personal_allowance": personal_allowance,
            "taxable_income": taxable_income,
            "total_tax_calculated": total_tax_due,
            "paye_deducted": paye_deducted,
            "net_tax_due": net_tax_due,
            "marriage_allowance": norm_ma if norm_ma in ("recipient", "transferor") else "none",
            "marriage_allowance_relief": relief_amount,
        }
    }

