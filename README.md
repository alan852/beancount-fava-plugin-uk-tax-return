# Beancount Fava Plugin: UK Tax Return (Self Assessment)

[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

A native [Fava](https://github.com/beancount/fava) extension for calculating, breaking down, and reporting UK Self Assessment income tax directly from your [Beancount](https://github.com/beancount/beancount) ledger.

---

## Features

- 🏛️ **Official HMRC Exchange Rates**: Automatically fetches and caches monthly exchange rates from the official [HMRC UK Trade Tariff service](https://www.trade-tariff.service.gov.uk/api/v2/exchange_rates/) for multi-currency transactions.
- 🧮 **Accurate UK Tax Calculations**:
  - Personal Allowance (£12,570).
  - Personal Savings Allowance (Basic Rate £1,000, Higher Rate £500, Additional Rate £0) and Starting Rate for Savings.
  - Tax brackets: Basic (20%), Higher (40%), and Additional (45%).
  - HMRC-compliant flooring rules applied per employer and per country.
  - PAYE deduction offsetting and net tax payable / refund calculation.
- 👥 **Multi-Taxpayer & Multi-Year Support**: Switch between multiple users and any tax year directly from dropdown controls.
- 📊 **Detailed Breakdowns**:
  - **Sticky Toolbar & KPI Summary Cards**: Total Income, Personal Allowance, Taxable Income, Total Tax Due, PAYE Deductions, and Net Payable/Refund.
  - **Income Tax Calculation Table**: Band by band breakdown with rates and computed tax.
  - **Salary & Benefits Schedule**: Monthly breakdown by employer showing Gross Salary, Pension Relief, Benefits, and Taxable Income.
  - **Interest & Savings Schedule**: Grouped by country (UK vs Foreign Savings) and bank account with original currencies, HMRC rates, and GBP values.
- 🌓 **Native Fava Look & Feel**: Clean UI fully responsive to Fava's dark and light themes.

---

## Installation

Install the package into the same Python environment where Fava is installed:

```bash
pip install .
```

Or for development (editable mode):

```bash
pip install -e ".[dev]"
```

---

## Configuration

Enable the extension in your Beancount ledger using the `custom "fava-extension"` directive:

```beancount
2020-01-01 custom "fava-extension" "fava_uk_tax_return" "{
    'users': ['Taxpayer1', 'Taxpayer2'],
    'first_tax_year': '2022/23',
    'account_prefixes': {
        'salary': ['Income:Salary'],
        'pension': ['Income:Pension'],
        'benefit': ['Income:Benefit'],
        'interest': ['Income:Interest'],
        'paye': ['Expenses:Tax']
    },
    'narrations': {
        'salary': ['Salary'],
        'pension': ['Pension Contribution']
    },
    'payees': {
        'salary': ['Employer A', 'Employer B']
    },
    'exclude_payees': {
        'paye': ['ExcludedPayee']
    },
    'payee_country_map': {
        'Bank of UK': 'United Kingdom',
        'Bank of HK': 'Hong Kong',
        'Bank of US': 'United States'
    }
}"
```

### Configuration Options

| Option | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `title` | `str` | `"UK Tax Return"` | The report title displayed in Fava's sidebar navigation. |
| `users` | `list[str]` | `[]` | List of taxpayer names used in account regex filters. |
| `first_tax_year` | `str` | `"2020/21"` | Earliest UK tax year (April 6 to April 5) to display in the dropdown. |
| `account_prefixes` | `dict` | *Standard prefixes* | Map of categories (`salary`, `pension`, `benefit`, `interest`, `paye`) to prefix strings or lists of prefixes. |
| `narrations` | `dict` | `{}` | Optional map of categories to included narration strings or lists of narrations. |
| `exclude_narrations` | `dict` | `{}` | Optional map of categories to excluded narration strings or lists of narrations. |
| `payees` | `dict` | `{}` | Optional map of categories to included payee strings or lists of payees. |
| `exclude_payees` | `dict` | `{}` | Optional map of categories to excluded payee strings or lists of payees. |
| `payee_country_map` | `dict` | `{}` | Maps bank / payee names to countries for classifying UK vs Foreign interest. |
| `queries` | `dict` | *Built-in BQL queries* | Optional raw BQL query templates for overriding standard query logic. |

You can also configure options per category using sub-dictionaries:
```json
{
    "salary": {
        "accounts": ["Income:Salary"],
        "narrations": ["Salary"],
        "payees": ["Employer"]
    }
}
```

---

## Default Account Structure Conventions

By default, the plugin matches account prefixes against taxpayer sub-accounts:

- **Employment Salary**: `Income:Salary:.*{user}.*`
- **Pension Relief**: `Income:Pension:.*{user}.*`
- **Taxable Benefits**: `Income:Benefit:.*{user}.*`
- **Interest Income**: `Income:Interest:.*{user}.*`
- **PAYE Tax Deducted**: `Expenses:Tax:.*{user}.*`

If your ledger uses custom account paths, narrations, or payees, configure them in `account_prefixes`, `narrations`, or `payees`.

---

## Usage

Start Fava pointing to your ledger file:

```bash
fava main.bean
```

Click on **"UK Tax Return"** in the sidebar navigation to view your self-assessment report.

---

## Running Tests

```bash
pytest -v --cov=fava_uk_tax_return
```

