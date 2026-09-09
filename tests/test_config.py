import json
from fava_uk_tax_return.config import (
    TaxReturnConfig,
    build_account_condition,
    build_field_conditions,
    build_where_clause,
    build_default_queries,
)


def test_build_account_condition():
    assert build_account_condition(["Income:Salary"]) == "account ~ 'Income:Salary:.*{user}.*'"
    assert build_account_condition(["Income:Salary", "Income:Bonus"]) == "(account ~ 'Income:Salary:.*{user}.*' or account ~ 'Income:Bonus:.*{user}.*')"
    assert build_account_condition(["Income:Custom:{user}"]) == "account ~ 'Income:Custom:{user}'"
    assert build_account_condition([]) == "1=0"


def test_build_field_conditions():
    assert build_field_conditions("narration", ["Salary"]) == ["narration = 'Salary'"]
    assert build_field_conditions("narration", ["Salary", "Bonus"]) == ["(narration = 'Salary' or narration = 'Bonus')"]
    assert build_field_conditions("payee", excludes=["HMRC, Gov.UK"]) == ["payee != 'HMRC, Gov.UK'"]
    assert build_field_conditions("payee", includes=["Company A"], excludes=["Old Co"]) == ["payee = 'Company A'", "payee != 'Old Co'"]


def test_default_config():
    cfg = TaxReturnConfig()
    assert cfg.title == "UK Tax Return"
    assert "salary_query" in cfg.queries
    assert "Income:Salary:.*{user}.*" in cfg.queries["salary_query"]
    assert "Income:Pension:.*{user}.*" in cfg.queries["pension_query"]
    assert "Expenses:Tax:.*{user}.*" in cfg.queries["paye_query"]


def test_custom_account_prefixes():
    config_dict = {
        "account_prefixes": {
            "salary": ["Income:UK:Salary", "Income:Overseas:Salary"],
            "interest": ["Income:Bank:Interest", "Income:Broker:Interest"],
            "paye": ["Expenses:Taxes:PAYE"],
        }
    }
    cfg = TaxReturnConfig(json.dumps(config_dict))

    assert cfg.account_prefixes["salary"] == ["Income:UK:Salary", "Income:Overseas:Salary"]
    assert "(account ~ 'Income:UK:Salary:.*{user}.*' or account ~ 'Income:Overseas:Salary:.*{user}.*')" in cfg.queries["salary_query"]
    assert "(account ~ 'Income:Bank:Interest:.*{user}.*' or account ~ 'Income:Broker:Interest:.*{user}.*')" in cfg.queries["interest_query"]
    assert "Expenses:Taxes:PAYE:.*{user}.*" in cfg.queries["paye_query"]


def test_configurable_narrations_and_payees():
    config_dict = {
        "narrations": {
            "salary": ["Salary", "Payroll", "Bonus"],
            "interest": [],  # optional / no narration filter
        },
        "payees": {
            "salary": ["Employer A", "Employer B"],
        },
        "exclude_payees": {
            "paye": ["HMRC", "Direct Debit Tax"],
        },
    }
    cfg = TaxReturnConfig(json.dumps(config_dict))

    assert "(narration = 'Salary' or narration = 'Payroll' or narration = 'Bonus')" in cfg.queries["salary_query"]
    assert "(payee = 'Employer A' or payee = 'Employer B')" in cfg.queries["salary_query"]
    assert "narration" not in cfg.queries["interest_query"]
    assert "payee != 'HMRC'" in cfg.queries["paye_query"]
    assert "payee != 'Direct Debit Tax'" in cfg.queries["paye_query"]


def test_per_category_sub_dictionary():
    config_dict = {
        "salary": {
            "accounts": ["Income:Work:Salary"],
            "narrations": ["Monthly Salary"],
            "payees": ["Acme Corp"],
        },
        "interest": {
            "accounts": ["Income:Interest:Bank"],
            "narrations": ["Interest Paid"],
        },
    }
    cfg = TaxReturnConfig(config_dict)

    assert "account ~ 'Income:Work:Salary:.*{user}.*'" in cfg.queries["salary_query"]
    assert "narration = 'Monthly Salary'" in cfg.queries["salary_query"]
    assert "payee = 'Acme Corp'" in cfg.queries["salary_query"]
    assert "account ~ 'Income:Interest:Bank:.*{user}.*'" in cfg.queries["interest_query"]
    assert "narration = 'Interest Paid'" in cfg.queries["interest_query"]


def test_marriage_allowance_config_all_years():
    cfg = TaxReturnConfig({"marriage_allowance": {"Alice": "recipient", "Bob": "transferor"}})
    assert cfg.get_marriage_allowance("Alice", "2022/23") == "recipient"
    assert cfg.get_marriage_allowance("Alice", "2023/24") == "recipient"
    assert cfg.get_marriage_allowance("Bob", "2023/24") == "transferor"
    assert cfg.get_marriage_allowance("Charlie", "2023/24") == "none"


def test_marriage_allowance_config_year_scoped():
    cfg = TaxReturnConfig({
        "marriage_allowance": {
            "Alice": {
                "role": "recipient",
                "years": ["2022/23", "2023/24"],
            },
            "Bob": {
                "role": "transferor",
                "from_year": "2023/24",
                "to_year": "2024/25",
            },
        }
    })
    # Alice: active for 2022/23 and 2023/24, none for 2021/22 and 2024/25
    assert cfg.get_marriage_allowance("Alice", "2022/23") == "recipient"
    assert cfg.get_marriage_allowance("Alice", "2023/24") == "recipient"
    assert cfg.get_marriage_allowance("Alice", "2021/22") == "none"
    assert cfg.get_marriage_allowance("Alice", "2024/25") == "none"

    # Bob: active from 2023/24 to 2024/25
    assert cfg.get_marriage_allowance("Bob", "2022/23") == "none"
    assert cfg.get_marriage_allowance("Bob", "2023/24") == "transferor"
    assert cfg.get_marriage_allowance("Bob", "2024/25") == "transferor"
    assert cfg.get_marriage_allowance("Bob", "2025/26") == "none"


def test_marriage_allowance_config_by_tax_year():
    cfg = TaxReturnConfig({
        "marriage_allowance": {
            "2022/23": {"Alice": "recipient", "Bob": "transferor"},
            "2023/24": {"Alice": "recipient"},
        }
    })
    assert cfg.get_marriage_allowance("Alice", "2022/23") == "recipient"
    assert cfg.get_marriage_allowance("Bob", "2022/23") == "transferor"
    assert cfg.get_marriage_allowance("Alice", "2023/24") == "recipient"
    assert cfg.get_marriage_allowance("Bob", "2023/24") == "none"
    assert cfg.get_marriage_allowance("Alice", "2024/25") == "none"


def test_marriage_allowance_config_by_role():
    cfg = TaxReturnConfig({
        "marriage_allowance": {
            "recipient": ["Alice"],
            "transferor": ["Bob"],
        }
    })
    assert cfg.get_marriage_allowance("Alice", "2023/24") == "recipient"
    assert cfg.get_marriage_allowance("Bob", "2023/24") == "transferor"
    assert cfg.get_marriage_allowance("Charlie", "2023/24") == "none"

