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
        assert "data-remote" in html
        assert "download" in html
        assert "Marriage Allowance:" in html
        assert 'name="marriage_allowance"' in html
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


def test_extension_marriage_allowance_workflow():
    BEAN_WITH_MA = """
option "title" "Tax Return MA Test"
option "operating_currency" "GBP"

2020-01-01 custom "fava-extension" "fava_uk_tax_return" "{
    \\"users\\": [\\"Alice\\", \\"Bob\\"],
    \\"first_tax_year\\": \\"2022/23\\",
    \\"marriage_allowance\\": {
        \\"Alice\\": {
            \\"role\\": \\"recipient\\",
            \\"years\\": [\\"2023/24\\"]
        },
        \\"Bob\\": {
            \\"role\\": \\"transferor\\",
            \\"years\\": [\\"2023/24\\"]
        }
    }
}"

2022-01-01 open Assets:Bank:UK GBP
2022-01-01 open Income:Salary:Alice GBP
2022-01-01 open Income:Salary:Bob GBP

2023-05-01 * "Tech Corp" "Salary Alice"
  Income:Salary:Alice             -30000.00 GBP
  Assets:Bank:UK                   30000.00 GBP

2023-05-01 * "Tech Corp" "Salary Bob"
  Income:Salary:Bob               -30000.00 GBP
  Assets:Bank:UK                   30000.00 GBP
"""
    with tempfile.NamedTemporaryFile("w+", suffix=".bean", delete=False) as f:
        f.write(BEAN_WITH_MA)
        temp_path = f.name

    try:
        from fava.application import create_app
        app = create_app([Path(temp_path).resolve()])
        app.testing = True
        client = app.test_client()

        with app.app_context():
            slug = list(app.config["LEDGERS"].ledgers_by_slug.keys())[0]

        # 1. Alice in 2023/24 should automatically default to recipient and have relief applied
        res_alice_23 = client.get(f"/{slug}/extension/UKTaxReturn/?tax_year=2023/24&user=Alice")
        assert res_alice_23.status_code == 200
        html = res_alice_23.data.decode("utf-8")
        assert 'value="recipient" selected' in html
        assert "Marriage Allowance tax relief" in html
        assert "-£252.00" in html

        # 2. Alice in 2022/23 (year outside scoped years) defaults to none
        res_alice_22 = client.get(f"/{slug}/extension/UKTaxReturn/?tax_year=2022/23&user=Alice")
        assert res_alice_22.status_code == 200
        html_22 = res_alice_22.data.decode("utf-8")
        assert 'value="none" selected' in html_22
        assert "Marriage Allowance tax relief" not in html_22

        # 3. Bob in 2023/24 defaults to transferor and has reduced personal allowance
        res_bob_23 = client.get(f"/{slug}/extension/UKTaxReturn/?tax_year=2023/24&user=Bob")
        assert res_bob_23.status_code == 200
        html_bob = res_bob_23.data.decode("utf-8")
        assert 'value="transferor" selected' in html_bob
        assert "11,310.00" in html_bob

        # 4. CSV export respects URL marriage_allowance parameter
        res_csv = client.get(f"/{slug}/extension/UKTaxReturn/export_csv?tax_year=2023/24&user=Alice&marriage_allowance=recipient")
        assert res_csv.status_code == 200
        csv_text = res_csv.data.decode("utf-8")
        assert "Marriage Allowance,Recipient (+£252.00 tax relief applied)" in csv_text
        assert "Marriage Allowance tax relief,1260.00,20%,-252.00" in csv_text

        # 5. When Tax Year is changed, marriage allowance reverts to configured value for that year
        # (e.g., old form had Alice 2023/24 recipient, now submitting tax_year=2022/23)
        res_year_change = client.get(
            f"/{slug}/extension/UKTaxReturn/?tax_year=2022/23&user=Alice&_last_tax_year=2023/24&_last_user=Alice&marriage_allowance=recipient"
        )
        assert res_year_change.status_code == 200
        html_yc = res_year_change.data.decode("utf-8")
        assert 'value="none" selected' in html_yc
        assert "Marriage Allowance tax relief" not in html_yc

        # 6. When Taxpayer is changed, marriage allowance reverts to configured value for that user
        # (e.g., old form had Alice recipient, now submitting user=Bob for 2023/24)
        res_user_change = client.get(
            f"/{slug}/extension/UKTaxReturn/?tax_year=2023/24&user=Bob&_last_tax_year=2023/24&_last_user=Alice&marriage_allowance=recipient"
        )
        assert res_user_change.status_code == 200
        html_uc = res_user_change.data.decode("utf-8")
        assert 'value="transferor" selected' in html_uc
        assert "11,310.00" in html_uc

        # 7. When neither Tax Year nor Taxpayer changed, manual selection is respected
        res_manual_override = client.get(
            f"/{slug}/extension/UKTaxReturn/?tax_year=2023/24&user=Alice&_last_tax_year=2023/24&_last_user=Alice&marriage_allowance=transferor"
        )
        assert res_manual_override.status_code == 200
        html_mo = res_manual_override.data.decode("utf-8")
        assert 'value="transferor" selected' in html_mo

        # 8. Check that get_configured_marriage_allowance_map provides correct mappings
        ledger = app.config["LEDGERS"].ledgers_by_slug[slug]
        ext = ledger.extensions.get_extension("UKTaxReturn")
        ma_map = ext.get_configured_marriage_allowance_map()
        assert ma_map["Alice"]["2023/24"] == "recipient"
        assert ma_map["Alice"]["2022/23"] == "none"
        assert ma_map["Bob"]["2023/24"] == "transferor"
        assert ma_map["Bob"]["2022/23"] == "none"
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
