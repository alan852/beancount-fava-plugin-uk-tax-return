import json
import tempfile
from pathlib import Path
from decimal import Decimal
from unittest.mock import patch
from fava.core import FavaLedger
from fava_uk_tax_return import UKTaxReturn


SAMPLE_BEAN_WITH_EXTENSION = """
option "title" "Tax Return Test"
option "operating_currency" "GBP"

2020-01-01 custom "fava-extension" "fava_uk_tax_return" "{
    \\"users\\": [\\"Alice\\", \\"Bob\\"],
    \\"first_tax_year\\": \\"2022/23\\",
    \\"payee_country_map\\": {\\"Bank HK\\": \\"Hong Kong\\", \\"Bank UK\\": \\"United Kingdom\\"}
}"

2022-01-01 open Assets:Bank:UK GBP
2022-01-01 open Income:Salary:Alice GBP
2022-01-01 open Expenses:Tax:UK:Income:Alice GBP

2023-04-10 * "Tech Corp" "Salary"
  Income:Salary:Alice             -3000.00 GBP
  Expenses:Tax:UK:Income:Alice      500.00 GBP
  Assets:Bank:UK                   2500.00 GBP
"""


def test_extension_initialization():
    with tempfile.NamedTemporaryFile("w+", suffix=".bean", delete=False) as f:
        f.write(SAMPLE_BEAN_WITH_EXTENSION)
        temp_path = f.name

    try:
        ledger = FavaLedger(Path(temp_path))
        ledger.load_file()

        # Find extension in ledger or instantiate directly
        ext = UKTaxReturn(
            ledger,
            json.dumps({
                "users": ["Alice", "Bob"],
                "first_tax_year": "2022/23",
                "payee_country_map": {"Bank HK": "Hong Kong", "Bank UK": "United Kingdom"}
            })
        )

        assert ext.report_title == "UK Tax Return"
        assert ext.get_users() == ["Alice", "Bob"]
        tax_years = ext.get_tax_years()
        assert "2023/24" in tax_years
        assert "2022/23" in tax_years

        # Generate report data directly
        report = ext.get_report_data(user="Alice", tax_year="2023/24")
        assert report["user"] == "Alice"
        assert report["tax_year"] == "2023/24"
        assert report["summary"]["income"]["total_salaries"]["amount"] == 3000.0
        assert report["summary"]["tax_deducted"]["paye"]["amount"] == 500.0
    finally:
        Path(temp_path).unlink(missing_ok=True)


def test_extension_http_render():
    with tempfile.NamedTemporaryFile("w+", suffix=".bean", delete=False) as f:
        f.write(SAMPLE_BEAN_WITH_EXTENSION)
        temp_path = f.name

    try:
        from fava.application import create_app
        app = create_app([Path(temp_path).resolve()])
        app.testing = True
        client = app.test_client()

        # Find slug
        with app.app_context():
            slug = list(app.config["LEDGERS"].ledgers_by_slug.keys())[0]

        response = client.get(f"/{slug}/extension/UKTaxReturn/?tax_year=2023/24&user=Alice")
        assert response.status_code == 200
        html = response.data.decode("utf-8")
        assert "Total Income" in html
        assert "Tech Corp" in html
        assert "Official HMRC Rates Applied" in html
        assert "Print / PDF" in html
        assert "Export CSV" in html
        assert "export_csv?user=Alice&amp;tax_year=2023%2F24" in html or "export_csv?user=Alice&tax_year=2023/24" in html or "export_csv" in html
    finally:
        Path(temp_path).unlink(missing_ok=True)


def test_extension_export_csv():
    with tempfile.NamedTemporaryFile("w+", suffix=".bean", delete=False) as f:
        f.write(SAMPLE_BEAN_WITH_EXTENSION)
        temp_path = f.name

    try:
        from fava.application import create_app
        app = create_app([Path(temp_path).resolve()])
        app.testing = True
        client = app.test_client()

        with app.app_context():
            slug = list(app.config["LEDGERS"].ledgers_by_slug.keys())[0]

        response = client.get(f"/{slug}/extension/UKTaxReturn/export_csv?tax_year=2023/24&user=Alice")
        assert response.status_code == 200
        assert "text/csv" in response.headers.get("Content-Type", "")
        assert 'attachment; filename="uk_tax_return_Alice_2023-24.csv"' in response.headers.get("Content-Disposition", "")

        csv_text = response.data.decode("utf-8")
        assert "UK SELF ASSESSMENT TAX RETURN REPORT" in csv_text
        assert "Taxpayer,Alice" in csv_text
        assert "Tax Year,2023/24" in csv_text
        assert "Total Income,3000.00" in csv_text
        assert "Employer: Tech Corp" in csv_text
        assert "2023-04-10" in csv_text
    finally:
        Path(temp_path).unlink(missing_ok=True)



def test_extension_dynamic_reload():
    with tempfile.NamedTemporaryFile("w+", suffix=".bean", delete=False) as f:
        f.write(SAMPLE_BEAN_WITH_EXTENSION)
        temp_path = f.name

    try:
        ledger = FavaLedger(Path(temp_path))
        ledger.load_file()

        ext = UKTaxReturn(ledger, '{"users": ["User1"], "first_tax_year": "2023/24"}')
        assert ext.get_users() == ["Alice", "Bob"]  # reloaded from ledger custom entry

        # Update file content with new users
        UPDATED_BEAN = """
option "title" "Tax Return Test"
2020-01-01 custom "fava-extension" "fava_uk_tax_return" "{
    'users': ['TaxpayerA', 'TaxpayerB'],
    'first_tax_year': '2021/22'
}"
"""
        with open(temp_path, "w") as f:
            f.write(UPDATED_BEAN)

        ledger.load_file()
        ext.after_load_file()

        assert ext.get_users() == ["TaxpayerA", "TaxpayerB"]
        assert "2021/22" in ext.get_tax_years()
    finally:
        Path(temp_path).unlink(missing_ok=True)
