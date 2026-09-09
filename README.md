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
- 💍 **Marriage Allowance Support (with Tax Year Scoping)**:
  - Supports both **Recipient** (+£252 tax relief deduction) and **Transferor** (-£1,260 Personal Allowance reduction) roles according to HMRC rules.
  - Configurable per taxpayer and scoped to specific tax years (or year ranges).
  - Dynamic dropdown selector in Fava's toolbar to toggle or test calculations on the fly.
- 📄 **Export Reports (Print / PDF & CSV Spreadsheet)**:
  - **Print / Save as PDF**: Dedicated print stylesheet (`@media print`) formats a clean, official report with report header metadata, KPI cards, and avoids breaking table rows across pages while hiding Fava navigation chrome.
  - **Export CSV**: Instant download of structured, tabular CSV reports containing the executive summary, income breakdown, calculation bands, employment schedules, and interest accounts.
- 📊 **Detailed Breakdowns**:
  - **Sticky Toolbar & KPI Summary Cards**: Total Income, Personal Allowance, Taxable Income, Total Tax Due, PAYE Deductions, and Net Payable/Refund.
  - **Income Tax Calculation Table**: Band by band breakdown with rates and computed tax.
  - **Salary & Benefits Schedule**: Monthly breakdown by employer showing Gross Salary, Pension Relief, Benefits, and Taxable Income.
  - **Interest & Savings Schedule**: Grouped by country (UK vs Foreign Savings) and bank account with original currencies, HMRC rates, and GBP values.
- 🌓 **Native Fava Look & Feel**: Clean UI fully responsive to Fava's dark and light themes.

---

## Installation

Install the package via pip:

```bash
pip install fava-uk-tax-return
```

Or from source:

```bash
pip install .
```

For development (editable mode):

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
    ; Optional: payee_country_map is only needed if country metadata is not specified on accounts
    'payee_country_map': {
        'Bank of US': 'United States'
    }
}"
```

### Automatic Country Resolution via Beancount Metadata

You do **not** need to maintain `payee_country_map` in the configuration if your Beancount accounts or transactions include `country` metadata:

1. **Account Metadata on `open` Directives (Recommended)**:
   Add `country: "Country Name"` metadata to your asset or income accounts. When an interest transaction posts to that account, the plugin automatically resolves the country:
   ```beancount
   2020-01-01 open Assets:Bank:HK:Savings                 HKD
     country: "Hong Kong"

   2020-01-01 open Assets:Bank:UK:Current                 GBP
     country: "United Kingdom"
   ```
2. **Transaction or Posting Metadata**:
   You can also specify `country: "..."` on individual transactions or postings:
   ```beancount
   2023-05-01 * "Bank HK" "Monthly Interest"
     country: "Hong Kong"
     Income:Interest:Alice:BankHK            -3500.00 HKD
     Assets:Bank:Savings                      3500.00 HKD
   ```
3. **Resolution Precedence**:
   - Transaction / posting metadata (`country: "..."`)
   - Income account metadata (`open Income:Interest:...`)
   - Counterpart asset account metadata (`open Assets:Bank:...`)
   - Config `payee_country_map` (fallback)
   - Default: `"United Kingdom"`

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
| `marriage_allowance` | `dict` / `str` | `None` | Optional Marriage Allowance claim roles (`recipient` or `transferor`) scoped per user and tax year. |
| `payee_country_map` | `dict` | `{}` | Optional fallback map of bank / payee names to countries for classifying UK vs Foreign interest. |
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

### Marriage Allowance Configuration

Marriage Allowance lets spouses and civil partners transfer 10% of their Personal Allowance (£1,260 for 2021/22+, or £1,250 for 2020/21) between each other. The **recipient** receives a 20% tax reduction (up to £252.00 relief), while the **transferor's** Personal Allowance is reduced to £11,310.00.

Because Marriage Allowance claims are often specific to certain tax years, you can configure it with year scoping:

1. **Scoped to Specific Tax Years (Recommended)**:
   ```beancount
   'marriage_allowance': {
       'Alice': {
           'role': 'recipient',
           'years': ['2022/23', '2023/24']
       },
       'Bob': {
           'role': 'transferor',
           'years': ['2022/23', '2023/24']
       }
   }
   ```

2. **Scoped by Year Range**:
   ```beancount
   'marriage_allowance': {
       'Alice': {
           'role': 'recipient',
           'from_year': '2022/23',
           'to_year': '2024/25'
       }
   }
   ```

3. **Per Tax Year Mapping**:
   ```beancount
   'marriage_allowance': {
       '2022/23': {'Alice': 'recipient', 'Bob': 'transferor'},
       '2023/24': {'Alice': 'recipient', 'Bob': 'transferor'}
   }
   ```

4. **All Tax Years**:
   ```beancount
   'marriage_allowance': {
       'Alice': 'recipient',
       'Bob': 'transferor'
   }
   ```

In Fava's interface, the toolbar dropdown automatically syncs with your configured setting for the chosen taxpayer and tax year, and can also be toggled interactively on the fly.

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

### Exporting Reports
Use the action buttons in the sticky toolbar:
- 🖨️ **Print / PDF**: Opens the browser print preview with dedicated print styles formatting a clean, official report (report header metadata, KPI summary grid, and all Fava web navigation hidden).
- 📥 **Export CSV**: Instantly downloads a complete, structured `.csv` spreadsheet of the assessment calculations, employer schedules, and interest breakdowns.

---

## Running Tests

```bash
pytest -v --cov=fava_uk_tax_return
```

