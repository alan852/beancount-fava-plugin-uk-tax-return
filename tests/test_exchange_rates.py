import datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

from fava_uk_tax_return.exchange_rates import HMRCRateFetcher


def test_gbp_conversion_is_one():
    fetcher = HMRCRateFetcher()
    assert fetcher.convert_to_gbp(Decimal("100.50"), "GBP", "2024-05-01") == Decimal("100.50")
    assert fetcher.convert_to_gbp(50, "GBP", datetime.date(2023, 10, 1)) == Decimal("50")


def test_hmrc_rate_fetcher_with_mock():
    fetcher = HMRCRateFetcher()
    # Mock CSV response for 2024-04
    mock_csv = """Country/Territories,Currency,Currency Code,Currency Units per £1,Start date,End date
Hong Kong,Dollar,HKD,10.0000,01/04/2024,30/04/2024
USA,Dollar,USD,1.2500,01/04/2024,30/04/2024
Eurozone,Euro,EUR,1.1500,01/04/2024,30/04/2024
"""
    with patch("requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = mock_csv
        mock_get.return_value = mock_response

        # Test HKD: 1000 HKD / 10.0 = 100 GBP
        res_hkd = fetcher.convert_to_gbp(Decimal("1000"), "HKD", "2024-04-15")
        assert res_hkd == Decimal("100")

        # Test USD: 250 USD / 1.25 = 200 GBP
        res_usd = fetcher.convert_to_gbp(Decimal("250"), "USD", "2024-04-01")
        assert res_usd == Decimal("200")

        # Test caching: second call for same month shouldn't invoke requests.get again
        call_count_before = mock_get.call_count
        fetcher.convert_to_gbp(Decimal("500"), "HKD", "2024-04-20")
        assert mock_get.call_count == call_count_before


def test_hmrc_rate_fetcher_fallback_on_error():
    fetcher = HMRCRateFetcher()
    with patch("requests.get", side_effect=Exception("Network error")):
        # On failure, it should safely return the original amount with 1.0 rate
        res = fetcher.convert_to_gbp(Decimal("123.45"), "XYZ", "2024-01-01")
        assert res == Decimal("123.45")
