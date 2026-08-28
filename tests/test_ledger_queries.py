from decimal import Decimal
from unittest.mock import MagicMock, patch
from beancount import loader

from fava_uk_tax_return.config import DEFAULT_PAYEE_COUNTRY_MAP, DEFAULT_QUERIES
from fava_uk_tax_return.exchange_rates import HMRCRateFetcher
from fava_uk_tax_return.ledger_queries import LedgerQueryRunner


SAMPLE_BEANCOUNT_LEDGER = """
option "title" "Test Ledger"
option "operating_currency" "GBP"

2023-01-01 open Assets:Bank:UK GBP
2023-01-01 open Assets:Bank:HK HKD
2023-01-01 open Income:Pension:Alice GBP
2023-01-01 open Income:Salary:Alice GBP
2023-01-01 open Income:Benefit:Alice GBP
2023-01-01 open Income:Interest:Alice:BankUK GBP
2023-01-01 open Income:Interest:Alice:BankHK HKD
2023-01-01 open Expenses:Tax:UK:Income:Alice GBP
2023-01-01 open Expenses:Benefits:Healthcare GBP

; Salary transaction (Gross £5,000, Pension £500, PAYE £800, Net £3,700)
2023-05-28 * "Acme Corp" "Salary"
  Income:Salary:Alice             -5000.00 GBP
  Income:Pension:Alice              500.00 GBP
  Expenses:Tax:UK:Income:Alice       800.00 GBP
  Assets:Bank:UK                   3700.00 GBP

; Taxable benefit transaction
2023-05-28 * "Acme Corp" "Salary"
  Income:Benefit:Alice             -100.00 GBP
  Expenses:Benefits:Healthcare      100.00 GBP

; UK Interest
2023-06-01 * "Bank UK" "Monthly Interest"
  Income:Interest:Alice:BankUK      -50.00 GBP
  Assets:Bank:UK                     50.00 GBP

; Foreign Interest in HKD (1000 HKD)
2023-06-01 * "Bank HK" "Monthly Interest"
  Income:Interest:Alice:BankHK    -1000.00 HKD
  Assets:Bank:HK                   1000.00 HKD
"""


def test_ledger_query_runner():
    entries, errors, options_map = loader.load_string(SAMPLE_BEANCOUNT_LEDGER)
    assert not errors

    rate_fetcher = HMRCRateFetcher()
    # Mock HMRC rate for HKD = 10.0 (1000 HKD = 100 GBP)
    with patch.object(rate_fetcher, "get_rate", return_value=Decimal("10.0")):
        runner = LedgerQueryRunner(
            entries=entries,
            options_map=options_map,
            queries=DEFAULT_QUERIES,
            payee_country_map={"Bank HK": "Hong Kong", "Bank UK": "United Kingdom"},
            rate_fetcher=rate_fetcher,
        )

        report = runner.generate_report(tax_year="2023/24", user="Alice")

        assert report["user"] == "Alice"
        assert report["tax_year"] == "2023/24"
        assert report["has_employments"] is True
        assert report["has_interests"] is True
        assert report["has_paye"] is True

        # Check Employer breakdown
        assert "Acme Corp" in report["employer_breakdowns"]
        emp = report["employer_breakdowns"]["Acme Corp"]
        assert emp["total_salaries"] == 5000.0
        assert emp["total_pensions"] == 500.0
        assert emp["total_benefits"] == 100.0
        # Taxable income = 5000 - 500 = 4500
        assert emp["total_taxable_income"] == 4500.0

        # Check Interest breakdown
        assert "United Kingdom" in report["interest_breakdowns"]
        assert "Hong Kong" in report["interest_breakdowns"]
        uk_interest = report["interest_breakdowns"]["United Kingdom"]["country_total_gbp"]
        assert uk_interest == 50.0
        hk_interest = report["interest_breakdowns"]["Hong Kong"]["country_total_gbp"]
        assert hk_interest == 100.0

        # Check Summary
        summary = report["summary"]
        assert summary["income"]["total_salaries"]["amount"] == 4500.0
        assert summary["income"]["total_benefits"]["amount"] == 100.0
        assert summary["income"]["uk_interest"]["amount"] == 50.0
        assert summary["income"]["foreign_savings"]["amount"] == 100.0
        assert summary["income"]["total_income"]["amount"] == 4750.0

        # Total income is £4,750 which is below Personal Allowance (£12,570), so taxable income is 0
        assert summary["income"]["taxable_income"]["amount"] == 0.0
        assert summary["calculation"]["income_tax"]["amount"] == 0.0

        # PAYE was £800, so net refund is £800
        assert summary["tax_deducted"]["paye"]["amount"] == 800.0
        assert summary["tax_deducted"]["total_income_tax_due"]["amount"] == -800.0


def test_metadata_country_resolution():
    metadata_ledger = """
option "title" "Metadata Ledger"
option "operating_currency" "GBP"
option "operating_currency" "HKD"
option "operating_currency" "SGD"
option "operating_currency" "USD"

; 1. Asset account with country metadata (Hong Kong)
2023-01-01 open Assets:Bank:Savings HKD
  country: "Hong Kong"

; 2. Income account with country metadata (Singapore)
2023-01-01 open Income:Interest:Alice:SG SGD
  country: "Singapore"
2023-01-01 open Assets:Bank:SG SGD

; 3. Normal accounts
2023-01-01 open Assets:Bank:UK GBP
2023-01-01 open Assets:Bank:JP HKD
2023-01-01 open Assets:Bank:US USD
2023-01-01 open Income:Interest:Alice:BankHK HKD
2023-01-01 open Income:Interest:Alice:BankUK GBP
2023-01-01 open Income:Interest:Alice:BankUS USD

; Txn 1: Counterpart account Assets:Bank:Savings has metadata country: "Hong Kong"
2023-05-01 * "Bank HK" "Monthly Interest"
  Income:Interest:Alice:BankHK            -3500.00 HKD
  Assets:Bank:Savings                      3500.00 HKD

; Txn 2: Income account Income:Interest:Alice:SG has metadata country: "Singapore"
2023-05-01 * "Bank SG" "Monthly Interest"
  Income:Interest:Alice:SG                -1000.00 SGD
  Assets:Bank:SG                           1000.00 SGD

; Txn 3: Transaction-level metadata country: "Japan"
2023-05-01 * "Bank Unknown" "Monthly Interest"
  country: "Japan"
  Income:Interest:Alice:BankHK            -500.00 HKD
  Assets:Bank:JP                           500.00 HKD

; Txn 4: Fallback to payee_country_map (United States)
2023-05-01 * "Bank US" "Monthly Interest"
  Income:Interest:Alice:BankUS            -200.00 USD
  Assets:Bank:US                           200.00 USD

; Txn 5: Fallback to default (United Kingdom)
2023-05-01 * "Bank UK" "Monthly Interest"
  Income:Interest:Alice:BankUK             -50.00 GBP
  Assets:Bank:UK                            50.00 GBP
"""
    entries, errors, options_map = loader.load_string(metadata_ledger)
    assert not errors

    rate_fetcher = HMRCRateFetcher()
    # Mock rate conversions: 10 HKD = £1, 2 SGD = £1, 1.25 USD = £1
    def mock_get_rate(date, currency):
        rates = {"HKD": Decimal("10.0"), "SGD": Decimal("2.0"), "USD": Decimal("1.25"), "GBP": Decimal("1.0")}
        return rates.get(currency, Decimal("1.0"))

    with patch.object(rate_fetcher, "get_rate", side_effect=mock_get_rate), \
         patch.object(rate_fetcher, "convert_to_gbp", side_effect=lambda amt, curr, d: Decimal(str(amt)) / mock_get_rate(d, curr)):
        
        # Notice: only Bank US is in payee_country_map. Bank HK and Bank SG rely entirely on Beancount metadata!
        runner = LedgerQueryRunner(
            entries=entries,
            options_map=options_map,
            queries=DEFAULT_QUERIES,
            payee_country_map={"Bank US": "United States"},
            rate_fetcher=rate_fetcher,
        )

        report = runner.generate_report(tax_year="2023/24", user="Alice")
        breakdowns = report["interest_breakdowns"]

        assert "Hong Kong" in breakdowns
        assert "Singapore" in breakdowns
        assert "Japan" in breakdowns
        assert "United States" in breakdowns
        assert "United Kingdom" in breakdowns

        # Hong Kong: 3500 HKD / 10 = 350 GBP
        assert breakdowns["Hong Kong"]["country_total_gbp"] == 350.0
        # Singapore: 1000 SGD / 2 = 500 GBP
        assert breakdowns["Singapore"]["country_total_gbp"] == 500.0
        # Japan: 500 HKD / 10 = 50 GBP
        assert breakdowns["Japan"]["country_total_gbp"] == 50.0
        # United States: 200 USD / 1.25 = 160 GBP
        assert breakdowns["United States"]["country_total_gbp"] == 160.0
        # United Kingdom: 50 GBP = 50 GBP
        assert breakdowns["United Kingdom"]["country_total_gbp"] == 50.0

