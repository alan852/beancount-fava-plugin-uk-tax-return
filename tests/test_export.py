import csv
import io
from fava_uk_tax_return.ledger_queries import generate_tax_report_csv


def test_generate_tax_report_csv_with_full_data():
    sample_report = {
        "user": "Alice",
        "tax_year": "2023/24",
        "summary": {
            "summary_metrics": {
                "total_income": 65000.0,
                "personal_allowance": 12570.0,
                "taxable_income": 52430.0,
                "total_tax_calculated": 13442.0,
                "paye_deducted": 14000.0,
                "net_tax_due": -558.0,
            },
            "income": {
                "total_salaries": {"title": "Total Salaries", "amount": 60000.0},
                "total_benefits": {"title": "Company Benefits", "amount": 2000.0},
                "total_uk_interest": {"title": "UK Bank Interest", "amount": 1000.0},
                "total_foreign_interest": {"title": "Foreign Interest", "amount": 2000.0},
                "total_income": {"title": "Total Income", "amount": 65000.0, "highlight": True},
            },
            "calculation": {
                "personal_allowance": {"title": "Personal Allowance (0%)", "sup1": 12570.0, "sup2": 0.0, "amount": 0.0},
                "basic_rate": {"title": "Basic Rate (20%)", "sup1": 37700.0, "sup2": 20.0, "amount": 7540.0},
                "higher_rate": {"title": "Higher Rate (40%)", "sup1": 14730.0, "sup2": 40.0, "amount": 5892.0},
                "total_tax": {"title": "Total Income Tax Calculated", "amount": 13432.0, "highlight": True},
            },
            "tax_deducted": {
                "paye": {"title": "PAYE Deducted by Employers", "amount": 14000.0},
                "net_tax_due": {"title": "Net Tax Refund Due", "amount": -568.0, "highlight": True},
            },
        },
        "employer_breakdowns": {
            "Acme Corp": {
                "records": [
                    {
                        "date": "2023-04-28",
                        "salary_orig": "5,000.00 GBP",
                        "salary_gbp": 5000.0,
                        "pension_orig": "250.00 GBP",
                        "pension_gbp": 250.0,
                        "benefit_orig": "100.00 GBP",
                        "benefit_gbp": 100.0,
                        "taxable_income": 4850.0,
                    }
                ],
                "total_taxable_income": 4850.0,
                "total_benefits": 100.0,
                "total_pensions": 250.0,
                "total_salaries": 5000.0,
            }
        },
        "interest_breakdowns": {
            "United Kingdom": {
                "country_total_gbp": 100.0,
                "accounts": {
                    "Barclays (GBP)": {
                        "records": [
                            {
                                "date": "2023-05",
                                "amount_orig": 100.0,
                                "currency": "GBP",
                                "exchange_rate": 1.0,
                                "amount_gbp": 100.0,
                            }
                        ],
                        "total_orig": 100.0,
                        "currency": "GBP",
                        "is_foreign": False,
                        "total_gbp": 100.0,
                    }
                },
            },
            "Hong Kong": {
                "country_total_gbp": 150.0,
                "accounts": {
                    "HSBC HK (HKD)": {
                        "records": [
                            {
                                "date": "2023-06",
                                "amount_orig": 1500.0,
                                "currency": "HKD",
                                "exchange_rate": 10.0,
                                "amount_gbp": 150.0,
                            }
                        ],
                        "total_orig": 1500.0,
                        "currency": "HKD",
                        "is_foreign": True,
                        "total_gbp": 150.0,
                    }
                },
            },
        },
    }

    csv_output = generate_tax_report_csv(sample_report)
    assert isinstance(csv_output, str)

    # Verify CSV is valid and parsable
    reader = list(csv.reader(io.StringIO(csv_output)))
    assert len(reader) > 20

    # Verify sections present
    flat_text = csv_output
    assert "UK SELF ASSESSMENT TAX RETURN REPORT" in flat_text
    assert "Taxpayer,Alice" in flat_text
    assert "Tax Year,2023/24" in flat_text
    assert "Net Tax Refund Due,558.00,Repayment due from HMRC" in flat_text
    assert "Employer: Acme Corp" in flat_text
    assert "Country: United Kingdom" in flat_text
    assert "Country: Hong Kong" in flat_text
    assert "Account: HSBC HK (HKD)" in flat_text
    assert "10.0000" in flat_text  # Exchange rate formatted


def test_generate_tax_report_csv_with_empty_data():
    empty_report = {
        "user": "Bob",
        "tax_year": "2022/23",
        "summary": {
            "summary_metrics": {
                "total_income": 0.0,
                "personal_allowance": 12570.0,
                "taxable_income": 0.0,
                "total_tax_calculated": 0.0,
                "paye_deducted": 0.0,
                "net_tax_due": 0.0,
            },
            "income": {},
            "calculation": {},
            "tax_deducted": {},
        },
        "employer_breakdowns": {},
        "interest_breakdowns": {},
    }

    csv_output = generate_tax_report_csv(empty_report)
    assert "Taxpayer,Bob" in csv_output
    assert "Tax Year,2022/23" in csv_output
    assert "Net Tax Due (Payable),0.00,Amount payable to HMRC" in csv_output
    assert "No employment salary or benefit transactions recorded for this tax year." in csv_output
    assert "No interest transactions recorded for this tax year." in csv_output

    # Valid CSV check
    reader = list(csv.reader(io.StringIO(csv_output)))
    assert len(reader) > 5


def test_generate_tax_report_csv_with_marriage_allowance():
    ma_report = {
        "user": "Alice",
        "tax_year": "2023/24",
        "marriage_allowance": "recipient",
        "summary": {
            "summary_metrics": {
                "total_income": 30000.0,
                "personal_allowance": 12570.0,
                "taxable_income": 17430.0,
                "total_tax_calculated": 3234.0,
                "paye_deducted": 3000.0,
                "net_tax_due": 234.0,
                "marriage_allowance": "recipient",
                "marriage_allowance_relief": 252.0,
            },
            "income": {},
            "calculation": {
                "personal_allowance": {"title": "Personal allowance", "sup1": 12570.0, "amount": 0.0},
                "basic_rate": {"title": "Basic rate", "sup1": 17430.0, "sup2": 20, "amount": 3486.0},
                "marriage_allowance_relief": {"title": "Marriage Allowance tax relief", "sup1": 1260.0, "sup2": 20, "amount": -252.0},
                "income_tax": {"title": "Income Tax due", "amount": 3234.0},
            },
            "tax_deducted": {},
        },
        "employer_breakdowns": {},
        "interest_breakdowns": {},
    }

    csv_output = generate_tax_report_csv(ma_report)
    assert "Marriage Allowance,Recipient (+£252.00 tax relief applied)" in csv_output
    assert "Marriage Allowance tax relief,1260.00,20%,-252.00" in csv_output

