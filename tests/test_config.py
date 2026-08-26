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
