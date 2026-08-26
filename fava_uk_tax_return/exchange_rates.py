import csv
import io
import logging
from decimal import Decimal, InvalidOperation
from typing import Dict, Optional, Tuple, Union
import datetime
import requests

logger = logging.getLogger(__name__)

HMRC_MONTHLY_CSV_URL = "https://www.trade-tariff.service.gov.uk/api/v2/exchange_rates/files/monthly_csv_{year}-{month:02d}.csv"
HMRC_MONTHLY_CSV_ALT_URL = "https://www.trade-tariff.service.gov.uk/api/v2/exchange_rates/files/monthly_csv_{year}-{month}.csv"
DEFAULT_USER_AGENT = "fava-uk-tax-return/0.1.0 (https://github.com/beancount/fava)"


class HMRCRateFetcher:
    """Fetches and caches monthly exchange rates from the official HMRC UK Trade Tariff service."""

    def __init__(self, user_agent: str = DEFAULT_USER_AGENT):
        self.user_agent = user_agent
        self._cache: Dict[Tuple[int, int], Dict[str, Decimal]] = {}

    def get_monthly_rates(self, year: int, month: int) -> Dict[str, Decimal]:
        """Fetch all currency exchange rates for a given year and month from HMRC."""
        key = (year, month)
        if key in self._cache:
            return self._cache[key]

        rates: Dict[str, Decimal] = {}
        headers = {"User-Agent": self.user_agent}
        urls = [
            HMRC_MONTHLY_CSV_URL.format(year=year, month=month),
            HMRC_MONTHLY_CSV_ALT_URL.format(year=year, month=month),
        ]

        response = None
        for url in urls:
            try:
                r = requests.get(url, headers=headers, timeout=10)
                if r.status_code == 200 and r.text:
                    response = r
                    break
            except Exception as e:
                logger.warning(f"Error fetching HMRC exchange rates from {url}: {e}")

        if response and response.status_code == 200:
            try:
                reader = csv.DictReader(io.StringIO(response.text))
                for row in reader:
                    code = row.get("Currency Code", "").strip().upper()
                    rate_str = row.get("Currency Units per £1", "").strip()
                    if code and rate_str:
                        try:
                            rates[code] = Decimal(rate_str)
                        except InvalidOperation:
                            continue
            except Exception as e:
                logger.error(f"Failed to parse HMRC CSV response for {year}-{month:02d}: {e}")
        else:
            logger.warning(f"Could not retrieve HMRC rates for {year}-{month:02d} (HTTP status: {response.status_code if response else 'None'})")

        self._cache[key] = rates
        return rates

    def get_rate(self, date: Union[datetime.date, datetime.datetime, str], currency: str) -> Decimal:
        """Get exchange rate (Currency units per £1) for a specific date and currency."""
        currency = currency.strip().upper()
        if currency in ("GBP", "GBX", "POUND", "STERLING"):
            return Decimal(1.0)

        if isinstance(date, str):
            try:
                d = datetime.date.fromisoformat(date)
            except ValueError:
                d = datetime.datetime.strptime(date, "%Y-%m-%d").date()
        elif isinstance(date, datetime.datetime):
            d = date.date()
        elif isinstance(date, datetime.date):
            d = date
        else:
            logger.warning(f"Unsupported date format: {date}. Using 1.0 rate.")
            return Decimal(1.0)

        rates = self.get_monthly_rates(d.year, d.month)
        if currency in rates:
            return rates[currency]

        logger.warning(f"Exchange rate for {currency} on {d.year}-{d.month:02d} not found in HMRC table. Defaulting to 1.0.")
        return Decimal(1.0)

    def convert_to_gbp(self, amount: Union[Decimal, float, int], currency: str, date: Union[datetime.date, str]) -> Decimal:
        """Converts an amount from a given currency to GBP on a specific date using HMRC monthly rates."""
        if isinstance(amount, (float, int)):
            amount = Decimal(str(amount))

        currency = currency.strip().upper()
        if currency in ("GBP", "GBX", "POUND", "STERLING"):
            return amount

        rate = self.get_rate(date, currency)
        if rate <= 0:
            return amount

        return amount / rate


# Singleton instance for default use across the plugin
default_rate_fetcher = HMRCRateFetcher()
