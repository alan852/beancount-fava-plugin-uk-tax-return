import logging
import urllib.parse
from typing import Any, Dict, List, Optional

from fava.ext import FavaExtensionBase, extension_endpoint
from flask import Response, request

from .config import TaxReturnConfig
from .exchange_rates import default_rate_fetcher
from .ledger_queries import LedgerQueryRunner, generate_tax_report_csv
from .tax_calculator import generate_tax_years

logger = logging.getLogger(__name__)


class UKTaxReturn(FavaExtensionBase):
    """Fava extension for UK Self Assessment tax return reporting and calculation."""

    report_title = "UK Tax Return"
    has_js_module = False

    def __init__(self, ledger: Any, config: Optional[Any] = None):
        super().__init__(ledger, config)
        self.tax_config = TaxReturnConfig(config)
        self.rate_fetcher = default_rate_fetcher
        if self.tax_config.title:
            self.report_title = self.tax_config.title

    def reload_config(self) -> None:
        """Dynamically reload configuration from the latest Custom directives in the ledger."""
        try:
            custom_entries = getattr(self.ledger.all_entries_by_type, "Custom", None)
            if custom_entries is None:
                custom_entries = [e for e in self.ledger.all_entries if getattr(e, "type", None) == "fava-extension"]
            for entry in custom_entries:
                if getattr(entry, "type", None) == "fava-extension" and getattr(entry, "values", None):
                    ext_name = entry.values[0].value
                    if ext_name in ("fava_uk_tax_return", self.name, self.__class__.__name__):
                        raw_config = entry.values[1].value if len(entry.values) > 1 else None
                        self.tax_config = TaxReturnConfig(raw_config)
                        if self.tax_config.title:
                            self.report_title = self.tax_config.title
                        break
        except Exception as e:
            logger.warning(f"Failed to dynamically reload extension config: {e}")

    def after_load_file(self) -> None:
        """Called by Fava whenever the ledger file is reloaded."""
        super().after_load_file()
        self.reload_config()

    def before_request(self) -> None:
        """Called by Fava before handling an HTTP request."""
        super().before_request()
        self.reload_config()

    def get_users(self) -> List[str]:
        """Returns the list of configured taxpayers."""
        self.reload_config()
        return self.tax_config.users or ["Default"]

    def get_tax_years(self) -> List[str]:
        """Returns the list of available tax years (e.g. 2022/23 up to current tax year)."""
        self.reload_config()
        years = generate_tax_years(self.tax_config.first_tax_year)
        # Reverse so newest tax years appear first in dropdown
        return list(reversed(years))

    def get_selected_user(self) -> str:
        """Retrieves user selected via URL parameter or defaults to the first user."""
        users = self.get_users()
        selected = request.args.get("user") if request else None
        if selected and selected in users:
            return selected
        return users[0] if users else ""

    def get_selected_tax_year(self) -> str:
        """Retrieves tax year selected via URL parameter or defaults to the most recent tax year."""
        tax_years = self.get_tax_years()
        selected = request.args.get("tax_year") if request else None
        if selected and selected in tax_years:
            return selected
        # If there are multiple years, default to previous completed tax year if available, else latest
        if len(tax_years) >= 2:
            return tax_years[1]
        return tax_years[0] if tax_years else "2023/24"

    def get_configured_marriage_allowance_map(self) -> Dict[str, Dict[str, str]]:
        """
        Returns a mapping of user -> { tax_year -> configured_role }
        for all configured users and available tax years.
        """
        self.reload_config()
        users = self.get_users()
        tax_years = self.get_tax_years()
        return {
            u: {ty: self.tax_config.get_marriage_allowance(user=u, tax_year=ty) for ty in tax_years}
            for u in users
        }

    def get_selected_marriage_allowance(self, user: Optional[str] = None, tax_year: Optional[str] = None) -> str:
        """
        Retrieves Marriage Allowance role ('recipient', 'transferor', or 'none').
        If Tax Year or Taxpayer was changed, reverts to the configured value.
        If specified in request query arguments without a change in Tax Year/Taxpayer, uses that value.
        Otherwise falls back to the configured value for the user and tax year.
        """
        self.reload_config()
        u = user or self.get_selected_user()
        ty = tax_year or self.get_selected_tax_year()

        if request:
            last_ty = request.args.get("_last_tax_year")
            last_u = request.args.get("_last_user")
            # If Tax Year or Taxpayer was changed, revert to the configured value for the new combination
            if (last_ty and last_ty != ty) or (last_u and last_u != u):
                return self.tax_config.get_marriage_allowance(user=u, tax_year=ty)

            param = request.args.get("marriage_allowance")
            if param and param.strip().lower() in ("recipient", "transferor", "none"):
                return param.strip().lower()

        return self.tax_config.get_marriage_allowance(user=u, tax_year=ty)

    def get_report_data(
        self,
        user: Optional[str] = None,
        tax_year: Optional[str] = None,
        marriage_allowance: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Runs ledger queries and generates complete breakdown and summary data for the selected user and tax year."""
        user = user or self.get_selected_user()
        tax_year = tax_year or self.get_selected_tax_year()
        if marriage_allowance is None:
            marriage_allowance = self.get_selected_marriage_allowance(user=user, tax_year=tax_year)

        query_runner = LedgerQueryRunner(
            entries=self.ledger.all_entries,
            options_map=self.ledger.options,
            queries=self.tax_config.queries,
            payee_country_map=self.tax_config.payee_country_map,
            rate_fetcher=self.rate_fetcher,
        )
        return query_runner.generate_report(tax_year=tax_year, user=user, marriage_allowance=marriage_allowance)

    def get_export_csv_url(
        self,
        user: Optional[str] = None,
        tax_year: Optional[str] = None,
        marriage_allowance: Optional[str] = None,
    ) -> str:
        """Returns relative URL to download CSV export for user, tax year, and marriage allowance."""
        u = user or self.get_selected_user()
        ty = tax_year or self.get_selected_tax_year()
        ma = marriage_allowance or self.get_selected_marriage_allowance(user=u, tax_year=ty)
        return f"export_csv?user={urllib.parse.quote(u)}&tax_year={urllib.parse.quote(ty)}&marriage_allowance={urllib.parse.quote(ma)}"

    @extension_endpoint("export_csv")
    def export_csv(self) -> Response:
        """Endpoint to export UK Tax Return report as a CSV attachment."""
        self.reload_config()
        user = self.get_selected_user()
        tax_year = self.get_selected_tax_year()
        marriage_allowance = self.get_selected_marriage_allowance(user=user, tax_year=tax_year)

        report_data = self.get_report_data(user=user, tax_year=tax_year, marriage_allowance=marriage_allowance)
        csv_content = generate_tax_report_csv(report_data)

        safe_user = user.replace(" ", "_")
        safe_year = tax_year.replace("/", "-")
        filename = f"uk_tax_return_{safe_user}_{safe_year}.csv"

        return Response(
            csv_content,
            mimetype="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Type": "text/csv; charset=utf-8",
            },
        )

