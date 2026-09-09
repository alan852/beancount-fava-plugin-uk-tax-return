import csv
import datetime
import io
import logging
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd

try:
    from beanquery import query
except ImportError:
    from beancount.query import query

from .exchange_rates import HMRCRateFetcher, default_rate_fetcher
from .tax_calculator import generate_tax_summary, parse_tax_year

logger = logging.getLogger(__name__)


class LedgerQueryRunner:
    """Executes BQL queries against Beancount ledger entries and builds tax report data."""

    def __init__(
        self,
        entries: List[Any],
        options_map: Dict[str, Any],
        queries: Dict[str, str],
        payee_country_map: Optional[Dict[str, str]] = None,
        rate_fetcher: Optional[HMRCRateFetcher] = None,
    ):
        self.entries = entries
        self.options_map = options_map
        self.queries = queries
        self.payee_country_map = payee_country_map or {}
        self.rate_fetcher = rate_fetcher or default_rate_fetcher

        # Build account -> country mapping from Open directives
        self.account_country_map: Dict[str, str] = {}
        for entry in (self.entries or []):
            if hasattr(entry, "account") and hasattr(entry, "meta") and isinstance(entry.meta, dict):
                country = entry.meta.get("country")
                if country and getattr(entry, "account", None):
                    self.account_country_map[entry.account] = str(country).strip()

    def _extract_positions(self, columns: List[str], rows: List[Tuple], suffix: str = "") -> List[Dict[str, Any]]:
        """Parses query result rows into normalized dicts with date, payee, amount, currency, account, etc."""
        results: List[Dict[str, Any]] = []
        if not rows:
            return results

        date_idx = columns.index("date") if "date" in columns else 0
        payee_idx = columns.index("payee") if "payee" in columns else 1
        amount_idx = columns.index("amount") if "amount" in columns else 2
        account_idx = columns.index("account") if "account" in columns else None
        other_accounts_idx = columns.index("other_accounts") if "other_accounts" in columns else None
        meta_country_idx = columns.index("meta_country") if "meta_country" in columns else (
            columns.index("country") if "country" in columns else None
        )

        for r in rows:
            row_date = r[date_idx]
            row_payee = r[payee_idx] or ""
            row_amt = r[amount_idx]
            row_account = r[account_idx] if account_idx is not None else None
            row_other_accounts = r[other_accounts_idx] if other_accounts_idx is not None else None
            row_meta_country = r[meta_country_idx] if meta_country_idx is not None else None

            base_dict = {
                "date": row_date,
                "payee": row_payee,
                "account": row_account,
                "other_accounts": row_other_accounts,
                "meta_country": row_meta_country,
            }

            # Handle Inventory object
            if hasattr(row_amt, "get_positions"):
                positions = row_amt.get_positions()
                if positions:
                    for pos in positions:
                        results.append({
                            **base_dict,
                            f"amount{suffix}": pos.units.number,
                            f"currency{suffix}": pos.units.currency,
                        })
                else:
                    results.append({
                        **base_dict,
                        f"amount{suffix}": Decimal(0),
                        f"currency{suffix}": "GBP",
                    })
            # Handle Position object from beanquery
            elif hasattr(row_amt, "units") and hasattr(row_amt.units, "number") and hasattr(row_amt.units, "currency"):
                results.append({
                    **base_dict,
                    f"amount{suffix}": row_amt.units.number,
                    f"currency{suffix}": row_amt.units.currency,
                })
            # Handle Amount object
            elif hasattr(row_amt, "number") and hasattr(row_amt, "currency"):
                results.append({
                    **base_dict,
                    f"amount{suffix}": row_amt.number,
                    f"currency{suffix}": row_amt.currency,
                })
            # Handle direct number
            elif isinstance(row_amt, (Decimal, int, float)):
                results.append({
                    **base_dict,
                    f"amount{suffix}": Decimal(str(row_amt)),
                    f"currency{suffix}": "GBP",
                })
            else:
                results.append({
                    **base_dict,
                    f"amount{suffix}": Decimal(0),
                    f"currency{suffix}": "GBP",
                })

        return results

    def _run_single_query(self, query_key: str, start_year: int, end_year: int, user: str, suffix: str = "") -> List[Dict[str, Any]]:
        """Executes a single formatted BQL query."""
        if query_key not in self.queries:
            logger.warning(f"Query '{query_key}' is not configured.")
            return []

        query_str = self.queries[query_key].format(start_year=start_year, end_year=end_year, user=user)
        try:
            rtypes, rrows = query.run_query(self.entries, self.options_map, query_str)
            columns = [c.name for c in rtypes]
            return self._extract_positions(columns, rrows, suffix)
        except Exception as e:
            logger.error(f"Error running query '{query_key}': {e}")
            return []

    def _enrich_employments(self, employments: pd.DataFrame) -> pd.DataFrame:
        """Fills missing values and converts salary, pension, and benefits to GBP."""
        if employments.empty:
            return pd.DataFrame(columns=[
                "date", "payee", "amount_salary", "currency_salary", "salary_gbp",
                "amount_pension", "currency_pension", "pension_gbp",
                "amount_benefit", "currency_benefit", "benefit_gbp", "taxable_income"
            ])

        for col, default in [
            ("amount_salary", Decimal(0)),
            ("amount_pension", Decimal(0)),
            ("amount_benefit", Decimal(0)),
            ("currency_salary", "GBP"),
            ("currency_pension", "GBP"),
            ("currency_benefit", "GBP"),
        ]:
            if col not in employments.columns:
                employments[col] = default
            else:
                employments[col] = employments[col].fillna(default)

        # Convert to GBP using HMRC exchange rate client
        employments["salary_gbp"] = employments.apply(
            lambda r: self.rate_fetcher.convert_to_gbp(r["amount_salary"], r["currency_salary"], r["date"]),
            axis=1,
        )
        employments["pension_gbp"] = employments.apply(
            lambda r: self.rate_fetcher.convert_to_gbp(r["amount_pension"], r["currency_pension"], r["date"]),
            axis=1,
        )
        employments["benefit_gbp"] = employments.apply(
            lambda r: self.rate_fetcher.convert_to_gbp(r["amount_benefit"], r["currency_benefit"], r["date"]),
            axis=1,
        )

        # Taxable income from employment = Gross Salary - Pension deduction
        employments["taxable_income"] = employments["salary_gbp"] - employments["pension_gbp"]
        return employments

    def _resolve_country(self, row: Any) -> str:
        """
        Determines the country for an interest record with the following precedence:
        1. Transaction / posting level metadata ('meta_country')
        2. Income / interest account metadata (from Open directive)
        3. Counterpart / asset account metadata (from Open directive)
        4. Config 'payee_country_map'
        5. Default fallback to 'United Kingdom'
        """
        meta_c = row.get("meta_country") if hasattr(row, "get") else None
        if meta_c and not pd.isna(meta_c):
            return str(meta_c).strip()

        acc = row.get("account") if hasattr(row, "get") else None
        if acc and acc in self.account_country_map:
            return self.account_country_map[acc]

        other_accs = row.get("other_accounts") if hasattr(row, "get") else None
        if other_accs:
            if isinstance(other_accs, (list, tuple, set)):
                for o_acc in other_accs:
                    if o_acc in self.account_country_map:
                        return self.account_country_map[o_acc]
            elif isinstance(other_accs, str) and other_accs in self.account_country_map:
                return self.account_country_map[other_accs]

        payee = row.get("payee") if hasattr(row, "get") else None
        if payee and payee in self.payee_country_map:
            return self.payee_country_map[payee]

        return "United Kingdom"

    def _enrich_interests(self, interests: pd.DataFrame) -> pd.DataFrame:
        """Assigns country and converts interest amounts to GBP."""
        if interests.empty:
            return pd.DataFrame(columns=[
                "date", "payee", "amount_interest", "currency_interest", "interest_gbp", "country"
            ])

        if "amount_interest" not in interests.columns:
            interests["amount_interest"] = Decimal(0)
        else:
            interests["amount_interest"] = interests["amount_interest"].fillna(Decimal(0))

        if "currency_interest" not in interests.columns:
            interests["currency_interest"] = "GBP"
        else:
            interests["currency_interest"] = interests["currency_interest"].fillna("GBP")

        interests["exchange_rate"] = interests.apply(
            lambda r: self.rate_fetcher.get_rate(r["date"], r["currency_interest"]),
            axis=1,
        )
        interests["interest_gbp"] = interests.apply(
            lambda r: self.rate_fetcher.convert_to_gbp(r["amount_interest"], r["currency_interest"], r["date"]),
            axis=1,
        )
        interests["country"] = interests.apply(
            self._resolve_country,
            axis=1,
        )
        return interests

    def _enrich_paye(self, paye: pd.DataFrame) -> pd.DataFrame:
        """Converts PAYE deductions to GBP."""
        if paye.empty:
            return pd.DataFrame(columns=["date", "payee", "amount_paye", "currency_paye", "paye_gbp"])

        if "amount_paye" not in paye.columns:
            paye["amount_paye"] = Decimal(0)
        else:
            paye["amount_paye"] = paye["amount_paye"].fillna(Decimal(0))

        if "currency_paye" not in paye.columns:
            paye["currency_paye"] = "GBP"
        else:
            paye["currency_paye"] = paye["currency_paye"].fillna("GBP")

        paye["paye_gbp"] = paye.apply(
            lambda r: self.rate_fetcher.convert_to_gbp(r["amount_paye"], r["currency_paye"], r["date"]),
            axis=1,
        )
        return paye

    def generate_report(
        self,
        tax_year: str,
        user: str,
        marriage_allowance: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Runs all queries and calculates the full UK tax return breakdown for a given tax year and user."""
        start_year, end_year = parse_tax_year(tax_year)

        # 1. Fetch Employments (Salaries, Pensions, Benefits)
        salaries = self._run_single_query("salary_query", start_year, end_year, user, "_salary")
        pensions = self._run_single_query("pension_query", start_year, end_year, user, "_pension")
        benefits = self._run_single_query("benefit_query", start_year, end_year, user, "_benefit")

        salaries_df = pd.DataFrame(salaries)
        pensions_df = pd.DataFrame(pensions)
        benefits_df = pd.DataFrame(benefits)

        employments_df = pd.DataFrame()
        if not salaries_df.empty:
            employments_df = salaries_df
        if not pensions_df.empty:
            if employments_df.empty:
                employments_df = pensions_df
            else:
                employments_df = employments_df.merge(pensions_df, on=["date", "payee"], how="outer")
        if not benefits_df.empty:
            if employments_df.empty:
                employments_df = benefits_df
            else:
                employments_df = employments_df.merge(benefits_df, on=["date", "payee"], how="outer")

        employments_df = self._enrich_employments(employments_df)
        if not employments_df.empty and "payee" in employments_df.columns:
            employments_df = employments_df[employments_df["payee"] != "Null"]

        # 2. Fetch Interests
        interests = self._run_single_query("interest_query", start_year, end_year, user, "_interest")
        interests_df = pd.DataFrame(interests)
        interests_df = self._enrich_interests(interests_df)
        if not interests_df.empty and "payee" in interests_df.columns:
            interests_df = interests_df[interests_df["payee"] != "Null"]

        # 3. Fetch PAYE
        paye = self._run_single_query("paye_query", start_year, end_year, user, "_paye")
        paye_df = pd.DataFrame(paye)
        paye_df = self._enrich_paye(paye_df)

        # 4. Generate Summary & Tax calculation
        summary = generate_tax_summary(
            employments_df,
            interests_df,
            paye_df,
            marriage_allowance=marriage_allowance,
            tax_year=tax_year,
        )

        # 5. Format Employment tables by employer
        employer_breakdowns = {}
        if not employments_df.empty:
            for employer, df in employments_df.groupby("payee"):
                records = []
                for _, row in df.sort_values("date").iterrows():
                    d_str = row["date"].strftime("%Y-%m-%d") if hasattr(row["date"], "strftime") else str(row["date"])
                    records.append({
                        "date": d_str,
                        "salary_orig": f"{row['amount_salary']:,.2f} {row['currency_salary']}",
                        "salary_gbp": float(row["salary_gbp"]),
                        "pension_orig": f"{row['amount_pension']:,.2f} {row['currency_pension']}",
                        "pension_gbp": float(row["pension_gbp"]),
                        "benefit_orig": f"{row['amount_benefit']:,.2f} {row['currency_benefit']}",
                        "benefit_gbp": float(row["benefit_gbp"]),
                        "taxable_income": float(row["taxable_income"]),
                    })
                employer_breakdowns[employer] = {
                    "records": records,
                    "total_taxable_income": float(df["taxable_income"].sum()),
                    "total_benefits": float(df["benefit_gbp"].sum()),
                    "total_pensions": float(df["pension_gbp"].sum()),
                    "total_salaries": float(df["salary_gbp"].sum()),
                }

        # 6. Format Interest tables by Country & Payee
        interest_breakdowns = {}
        if not interests_df.empty:
            sorted_interests = interests_df.sort_values(["country", "payee", "currency_interest", "date"])
            for (country, payee, currency), df in sorted_interests.groupby(["country", "payee", "currency_interest"]):
                if country not in interest_breakdowns:
                    country_total_gbp = float(interests_df[interests_df["country"] == country]["interest_gbp"].sum())
                    interest_breakdowns[country] = {
                        "country_total_gbp": country_total_gbp,
                        "accounts": {},
                    }
                records = []
                df_sorted = df.copy()
                df_sorted["month_str"] = df_sorted["date"].apply(
                    lambda d: d.strftime("%Y-%m") if hasattr(d, "strftime") else str(d)[:7]
                )
                for month_str, m_df in df_sorted.groupby("month_str", sort=True):
                    avg_rate = float(m_df["exchange_rate"].iloc[0])
                    records.append({
                        "date": month_str,
                        "amount_orig": float(m_df["amount_interest"].sum()),
                        "currency": str(currency),
                        "exchange_rate": avg_rate,
                        "amount_gbp": float(m_df["interest_gbp"].sum()),
                    })
                interest_breakdowns[country]["accounts"][f"{payee} ({currency})"] = {
                    "records": records,
                    "total_orig": float(df["amount_interest"].sum()),
                    "currency": currency,
                    "is_foreign": currency.upper() not in ("GBP", "GBX", "POUND", "STERLING"),
                    "total_gbp": float(df["interest_gbp"].sum()),
                }

        ma_role = marriage_allowance or summary.get("summary_metrics", {}).get("marriage_allowance", "none")

        return {
            "tax_year": tax_year,
            "user": user,
            "marriage_allowance": ma_role,
            "summary": summary,
            "employer_breakdowns": employer_breakdowns,
            "interest_breakdowns": interest_breakdowns,
            "has_employments": not employments_df.empty,
            "has_interests": not interests_df.empty,
            "has_paye": not paye_df.empty,
        }


def generate_tax_report_csv(report: Dict[str, Any]) -> str:
    """Generates a structured, clean CSV export of the UK Tax Return report."""
    output = io.StringIO()
    writer = csv.writer(output)

    user = report.get("user", "")
    tax_year = report.get("tax_year", "")
    summary = report.get("summary", {})
    metrics = summary.get("summary_metrics", {})
    ma_role = metrics.get("marriage_allowance", report.get("marriage_allowance", "none"))

    # Section 1: Header / Metadata
    writer.writerow(["UK SELF ASSESSMENT TAX RETURN REPORT"])
    writer.writerow(["Taxpayer", user])
    writer.writerow(["Tax Year", tax_year])
    if ma_role == "recipient":
        writer.writerow(["Marriage Allowance", "Recipient (+£252.00 tax relief applied)"])
    elif ma_role == "transferor":
        writer.writerow(["Marriage Allowance", "Transferor (-£1,260.00 allowance transferred)"])
    else:
        writer.writerow(["Marriage Allowance", "None / Not applied"])
    writer.writerow(["Generated Date", datetime.date.today().isoformat()])
    writer.writerow([])

    # Section 2: Executive Summary & KPI Metrics
    writer.writerow(["EXECUTIVE SUMMARY & KEY METRICS"])
    writer.writerow(["Metric", "Amount (£)", "Notes"])
    writer.writerow(["Total Income", f"{metrics.get('total_income', 0.0):.2f}", "Salaries + Benefits + Interest"])
    writer.writerow(["Personal Allowance", f"{metrics.get('personal_allowance', 0.0):.2f}", "Tax-free allowance"])
    writer.writerow(["Total Taxable Income", f"{metrics.get('taxable_income', 0.0):.2f}", "Income above allowance"])
    writer.writerow(["Total Tax Calculated", f"{metrics.get('total_tax_calculated', 0.0):.2f}", "Income tax liability"])
    writer.writerow(["PAYE Tax Deducted", f"{metrics.get('paye_deducted', 0.0):.2f}", "Tax paid at source"])
    net_tax_due = metrics.get("net_tax_due", 0.0)
    if net_tax_due >= 0:
        writer.writerow(["Net Tax Due (Payable)", f"{net_tax_due:.2f}", "Amount payable to HMRC"])
    else:
        writer.writerow(["Net Tax Refund Due", f"{abs(net_tax_due):.2f}", "Repayment due from HMRC"])
    writer.writerow([])

    # Section 3: Income Breakdown
    writer.writerow(["INCOME BREAKDOWN"])
    writer.writerow(["Description", "Amount (£)"])
    for key, row in summary.get("income", {}).items():
        writer.writerow([row.get("title", key), f"{row.get('amount', 0.0):.2f}"])
    writer.writerow([])

    # Section 4: Income Tax Calculation
    writer.writerow(["INCOME TAX CALCULATION"])
    writer.writerow(["Band / Description", "Band Amount (£)", "Rate (%)", "Tax Amount (£)"])
    for key, row in summary.get("calculation", {}).items():
        sup1 = f"{row['sup1']:.2f}" if "sup1" in row else "-"
        sup2 = f"{row['sup2']}%" if "sup2" in row else "-"
        writer.writerow([row.get("title", key), sup1, sup2, f"{row.get('amount', 0.0):.2f}"])
    writer.writerow([])

    # Section 5: Tax Deductions & Final Assessment
    writer.writerow(["TAX DEDUCTIONS & FINAL ASSESSMENT"])
    writer.writerow(["Description", "Amount (£)"])
    for key, row in summary.get("tax_deducted", {}).items():
        writer.writerow([row.get("title", key), f"{row.get('amount', 0.0):.2f}"])
    writer.writerow([])

    # Section 6: Salary and Benefits Breakdown
    writer.writerow(["SALARY AND BENEFITS BREAKDOWN"])
    employer_breakdowns = report.get("employer_breakdowns", {})
    if employer_breakdowns:
        for employer, emp in employer_breakdowns.items():
            writer.writerow([f"Employer: {employer}"])
            writer.writerow([
                "Date",
                "Gross Salary (Orig)",
                "Gross Salary (£)",
                "Pension Relief (Orig)",
                "Pension Relief (£)",
                "Benefits (Orig)",
                "Benefits (£)",
                "Taxable Income (£)",
            ])
            for rec in emp.get("records", []):
                writer.writerow([
                    rec.get("date", ""),
                    rec.get("salary_orig", ""),
                    f"{rec.get('salary_gbp', 0.0):.2f}",
                    rec.get("pension_orig", ""),
                    f"{rec.get('pension_gbp', 0.0):.2f}",
                    rec.get("benefit_orig", ""),
                    f"{rec.get('benefit_gbp', 0.0):.2f}",
                    f"{rec.get('taxable_income', 0.0):.2f}",
                ])
            writer.writerow([
                f"Total for {employer}",
                "-",
                f"{emp.get('total_salaries', 0.0):.2f}",
                "-",
                f"{emp.get('total_pensions', 0.0):.2f}",
                "-",
                f"{emp.get('total_benefits', 0.0):.2f}",
                f"{emp.get('total_taxable_income', 0.0):.2f}",
            ])
            writer.writerow([])
    else:
        writer.writerow(["No employment salary or benefit transactions recorded for this tax year."])
        writer.writerow([])

    # Section 7: Interest and Savings Breakdown
    writer.writerow(["INTEREST AND SAVINGS BREAKDOWN"])
    interest_breakdowns = report.get("interest_breakdowns", {})
    if interest_breakdowns:
        for country, cdata in interest_breakdowns.items():
            writer.writerow([f"Country: {country}", f"Country Total (£): {cdata.get('country_total_gbp', 0.0):.2f}"])
            for acc_name, acc in cdata.get("accounts", {}).items():
                writer.writerow([f"Account: {acc_name}"])
                writer.writerow([
                    "Month",
                    f"Interest ({acc.get('currency', '')})",
                    "HMRC Rate",
                    "Interest in GBP (£)",
                ])
                for rec in acc.get("records", []):
                    rate_str = f"{rec.get('exchange_rate', 1.0):.4f}" if acc.get("is_foreign") else "-"
                    writer.writerow([
                        rec.get("date", ""),
                        f"{rec.get('amount_orig', 0.0):.2f}",
                        rate_str,
                        f"{rec.get('amount_gbp', 0.0):.2f}",
                    ])
                acc_rate_str = "-"
                writer.writerow([
                    f"Total for {acc_name}",
                    f"{acc.get('total_orig', 0.0):.2f}",
                    acc_rate_str,
                    f"{acc.get('total_gbp', 0.0):.2f}",
                ])
                writer.writerow([])
    else:
        writer.writerow(["No interest transactions recorded for this tax year."])
        writer.writerow([])

    return output.getvalue()

