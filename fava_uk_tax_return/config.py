import ast
import json
import logging
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

DEFAULT_ACCOUNT_PREFIXES: Dict[str, List[str]] = {
    "salary": ["Income:Salary"],
    "pension": ["Income:Pension"],
    "benefit": ["Income:Benefit"],
    "interest": ["Income:Interest"],
    "paye": ["Expenses:Tax"],
}

DEFAULT_NARRATIONS: Dict[str, List[str]] = {
    "salary": [],
    "pension": [],
    "benefit": [],
    "interest": [],
    "paye": [],
}

DEFAULT_EXCLUDE_NARRATIONS: Dict[str, List[str]] = {
    "salary": [],
    "pension": [],
    "benefit": [],
    "interest": [],
    "paye": [],
}

DEFAULT_PAYEES: Dict[str, List[str]] = {
    "salary": [],
    "pension": [],
    "benefit": [],
    "interest": [],
    "paye": [],
}

DEFAULT_EXCLUDE_PAYEES: Dict[str, List[str]] = {
    "salary": [],
    "pension": [],
    "benefit": [],
    "interest": [],
    "paye": [],
}


def build_account_condition(prefixes: List[str]) -> str:
    """Builds a BQL account regex condition matching any of the given prefixes for the taxpayer {user}."""
    if not prefixes:
        return "1=0"
    conditions = []
    for p in prefixes:
        p_clean = str(p).strip()
        if not p_clean:
            continue
        if "{user}" in p_clean:
            conditions.append(f"account ~ '{p_clean}'")
        else:
            conditions.append(f"account ~ '{p_clean.rstrip(':')}:.*{{user}}.*'")
    if not conditions:
        return "1=0"
    if len(conditions) == 1:
        return conditions[0]
    return f"({' or '.join(conditions)})"


def build_field_conditions(
    field: str,
    includes: Optional[List[str]] = None,
    excludes: Optional[List[str]] = None,
) -> List[str]:
    """Builds inclusion and exclusion conditions for a BQL field (e.g. narration, payee)."""
    conditions: List[str] = []

    if includes:
        inc_conds = []
        for val in includes:
            val_clean = str(val).strip()
            if not val_clean:
                continue
            if val_clean.startswith("~"):
                inc_conds.append(f"{field} ~ '{val_clean[1:].strip()}'")
            else:
                inc_conds.append(f"{field} = '{val_clean}'")
        if inc_conds:
            if len(inc_conds) == 1:
                conditions.append(inc_conds[0])
            else:
                conditions.append(f"({' or '.join(inc_conds)})")

    if excludes:
        for val in excludes:
            val_clean = str(val).strip()
            if not val_clean:
                continue
            if val_clean.startswith("~"):
                conditions.append(f"not ({field} ~ '{val_clean[1:].strip()}')")
            else:
                conditions.append(f"{field} != '{val_clean}'")

    return conditions


def build_where_clause(
    account_prefixes: List[str],
    narrations: Optional[List[str]] = None,
    exclude_narrations: Optional[List[str]] = None,
    payees: Optional[List[str]] = None,
    exclude_payees: Optional[List[str]] = None,
) -> str:
    """Combines account prefixes, narration filters, and payee filters into a unified WHERE clause."""
    clauses: List[str] = []
    acc_clause = build_account_condition(account_prefixes)
    if acc_clause:
        clauses.append(acc_clause)

    clauses.extend(build_field_conditions("narration", narrations, exclude_narrations))
    clauses.extend(build_field_conditions("payee", payees, exclude_payees))

    return " and ".join(clauses) if clauses else "1=1"


def _normalize_string_list_map(
    input_dict: Optional[Dict[str, Any]],
    defaults: Dict[str, List[str]],
) -> Dict[str, List[str]]:
    """Helper to normalize dict of category -> string or list of strings."""
    result: Dict[str, List[str]] = {k: list(v) for k, v in defaults.items()}
    if not input_dict or not isinstance(input_dict, dict):
        return result

    for k, v in input_dict.items():
        norm_k = str(k).lower().replace("_query", "").strip()
        if v is None:
            result[norm_k] = []
        elif isinstance(v, str):
            result[norm_k] = [v] if v.strip() else []
        elif isinstance(v, (list, tuple)):
            result[norm_k] = [str(x) for x in v if str(x).strip()]
    return result


def build_default_queries(
    account_prefixes: Optional[Dict[str, Any]] = None,
    narrations: Optional[Dict[str, Any]] = None,
    exclude_narrations: Optional[Dict[str, Any]] = None,
    payees: Optional[Dict[str, Any]] = None,
    exclude_payees: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Generates standard BQL query templates with configured accounts, narrations, and payees."""
    acc_map = _normalize_string_list_map(account_prefixes, DEFAULT_ACCOUNT_PREFIXES)
    nar_map = _normalize_string_list_map(narrations, DEFAULT_NARRATIONS)
    ex_nar_map = _normalize_string_list_map(exclude_narrations, DEFAULT_EXCLUDE_NARRATIONS)
    payee_map = _normalize_string_list_map(payees, DEFAULT_PAYEES)
    ex_payee_map = _normalize_string_list_map(exclude_payees, DEFAULT_EXCLUDE_PAYEES)

    salary_where = build_where_clause(
        acc_map.get("salary", []),
        nar_map.get("salary", []),
        ex_nar_map.get("salary", []),
        payee_map.get("salary", []),
        ex_payee_map.get("salary", []),
    )
    pension_where = build_where_clause(
        acc_map.get("pension", []),
        nar_map.get("pension", []),
        ex_nar_map.get("pension", []),
        payee_map.get("pension", []),
        ex_payee_map.get("pension", []),
    )
    benefit_where = build_where_clause(
        acc_map.get("benefit", []),
        nar_map.get("benefit", []),
        ex_nar_map.get("benefit", []),
        payee_map.get("benefit", []),
        ex_payee_map.get("benefit", []),
    )
    interest_where = build_where_clause(
        acc_map.get("interest", []),
        nar_map.get("interest", []),
        ex_nar_map.get("interest", []),
        payee_map.get("interest", []),
        ex_payee_map.get("interest", []),
    )
    paye_where = build_where_clause(
        acc_map.get("paye", []),
        nar_map.get("paye", []),
        ex_nar_map.get("paye", []),
        payee_map.get("paye", []),
        ex_payee_map.get("paye", []),
    )

    return {
        "salary_query": (
            f"select date, payee, abs(sum(position)) as amount "
            f"where {salary_where} "
            f"and date >= {{start_year}}-04-06 and date <= {{end_year}}-04-05 "
            f"group by date, payee"
        ),
        "pension_query": (
            f"select date, payee, sum(position) as amount "
            f"where {pension_where} "
            f"and date >= {{start_year}}-04-06 and date <= {{end_year}}-04-05 "
            f"group by date, payee"
        ),
        "benefit_query": (
            f"select date, payee, abs(sum(position)) as amount "
            f"where {benefit_where} "
            f"and date >= {{start_year}}-04-06 and date <= {{end_year}}-04-05 "
            f"group by date, payee"
        ),
        "interest_query": (
            f"select date, payee, account, other_accounts, any_meta('country') as meta_country, abs(position) as amount "
            f"where {interest_where} "
            f"and date >= {{start_year}}-04-06 and date <= {{end_year}}-04-05"
        ),
        "paye_query": (
            f"select date_trunc('month', date) as date, payee, sum(position) as amount "
            f"where {paye_where} "
            f"and date >= {{start_year}}-04-06 and date <= {{end_year}}-04-05 "
            f"group by date_trunc('month', date), payee"
        ),
    }


DEFAULT_QUERIES = build_default_queries()
DEFAULT_PAYEE_COUNTRY_MAP: Dict[str, str] = {}


class TaxReturnConfig:
    def __init__(self, raw_config: Optional[Any] = None):
        self.title = "UK Tax Return"
        self.first_tax_year = "2020/21"
        self.users: List[str] = []
        self.account_prefixes: Dict[str, List[str]] = {k: list(v) for k, v in DEFAULT_ACCOUNT_PREFIXES.items()}
        self.narrations: Dict[str, List[str]] = {k: list(v) for k, v in DEFAULT_NARRATIONS.items()}
        self.exclude_narrations: Dict[str, List[str]] = {k: list(v) for k, v in DEFAULT_EXCLUDE_NARRATIONS.items()}
        self.payees: Dict[str, List[str]] = {k: list(v) for k, v in DEFAULT_PAYEES.items()}
        self.exclude_payees: Dict[str, List[str]] = {k: list(v) for k, v in DEFAULT_EXCLUDE_PAYEES.items()}

        self.queries: Dict[str, str] = self._generate_queries()
        self.payee_country_map: Dict[str, str] = dict(DEFAULT_PAYEE_COUNTRY_MAP)
        self.marriage_allowance: Any = None
        self.parse_config(raw_config)

    def _generate_queries(self) -> Dict[str, str]:
        return build_default_queries(
            account_prefixes=self.account_prefixes,
            narrations=self.narrations,
            exclude_narrations=self.exclude_narrations,
            payees=self.payees,
            exclude_payees=self.exclude_payees,
        )

    def parse_config(self, raw_config: Optional[Any]) -> None:
        if not raw_config:
            return

        cfg_dict: Dict[str, Any] = {}
        if isinstance(raw_config, str):
            raw_config_str = raw_config.strip()
            if raw_config_str:
                try:
                    cfg_dict = json.loads(raw_config_str)
                except Exception:
                    try:
                        parsed = ast.literal_eval(raw_config_str)
                        if isinstance(parsed, dict):
                            cfg_dict = parsed
                    except Exception as e:
                        logger.error(f"Failed to parse inline configuration string: {e}")
        elif isinstance(raw_config, dict):
            cfg_dict = raw_config

        if not isinstance(cfg_dict, dict):
            return

        if "title" in cfg_dict and isinstance(cfg_dict["title"], str):
            self.title = cfg_dict["title"]

        if "first_tax_year" in cfg_dict and isinstance(cfg_dict["first_tax_year"], str):
            self.first_tax_year = cfg_dict["first_tax_year"]

        if "users" in cfg_dict and isinstance(cfg_dict["users"], list):
            self.users = [str(u) for u in cfg_dict["users"]]

        # 1. Configurable account prefixes
        prefixes_input = cfg_dict.get("account_prefixes") or cfg_dict.get("accounts") or cfg_dict.get("account_prefix")
        if prefixes_input and isinstance(prefixes_input, dict):
            for k, v in prefixes_input.items():
                norm_k = str(k).lower().replace("_query", "").strip()
                if isinstance(v, str):
                    self.account_prefixes[norm_k] = [v]
                elif isinstance(v, (list, tuple)):
                    self.account_prefixes[norm_k] = [str(x) for x in v]

        # 2. Configurable narrations
        narrations_input = cfg_dict.get("narrations") or cfg_dict.get("narration")
        if narrations_input and isinstance(narrations_input, dict):
            for k, v in narrations_input.items():
                norm_k = str(k).lower().replace("_query", "").strip()
                if v is None:
                    self.narrations[norm_k] = []
                elif isinstance(v, str):
                    self.narrations[norm_k] = [v] if v.strip() else []
                elif isinstance(v, (list, tuple)):
                    self.narrations[norm_k] = [str(x) for x in v]

        # 3. Configurable excluded narrations
        ex_narrations_input = cfg_dict.get("exclude_narrations") or cfg_dict.get("exclude_narration")
        if ex_narrations_input and isinstance(ex_narrations_input, dict):
            for k, v in ex_narrations_input.items():
                norm_k = str(k).lower().replace("_query", "").strip()
                if isinstance(v, str):
                    self.exclude_narrations[norm_k] = [v]
                elif isinstance(v, (list, tuple)):
                    self.exclude_narrations[norm_k] = [str(x) for x in v]

        # 4. Configurable payees
        payees_input = cfg_dict.get("payees") or cfg_dict.get("payee")
        if payees_input and isinstance(payees_input, dict):
            for k, v in payees_input.items():
                norm_k = str(k).lower().replace("_query", "").strip()
                if v is None:
                    self.payees[norm_k] = []
                elif isinstance(v, str):
                    self.payees[norm_k] = [v] if v.strip() else []
                elif isinstance(v, (list, tuple)):
                    self.payees[norm_k] = [str(x) for x in v]

        # 5. Configurable excluded payees
        ex_payees_input = cfg_dict.get("exclude_payees") or cfg_dict.get("exclude_payee")
        if ex_payees_input and isinstance(ex_payees_input, dict):
            for k, v in ex_payees_input.items():
                norm_k = str(k).lower().replace("_query", "").strip()
                if isinstance(v, str):
                    self.exclude_payees[norm_k] = [v]
                elif isinstance(v, (list, tuple)):
                    self.exclude_payees[norm_k] = [str(x) for x in v]

        # 6. Also support per-category sub-dictionaries (e.g. {"salary": {"accounts": [...], "narrations": [...]}})
        for category in ("salary", "pension", "benefit", "interest", "paye"):
            cat_cfg = cfg_dict.get(category)
            if cat_cfg and isinstance(cat_cfg, dict):
                if "accounts" in cat_cfg or "account_prefixes" in cat_cfg:
                    val = cat_cfg.get("accounts") or cat_cfg.get("account_prefixes")
                    self.account_prefixes[category] = [val] if isinstance(val, str) else list(val)
                if "narrations" in cat_cfg or "narration" in cat_cfg:
                    val = cat_cfg.get("narrations") if "narrations" in cat_cfg else cat_cfg.get("narration")
                    self.narrations[category] = [val] if isinstance(val, str) else list(val)
                if "exclude_narrations" in cat_cfg or "exclude_narration" in cat_cfg:
                    val = cat_cfg.get("exclude_narrations") if "exclude_narrations" in cat_cfg else cat_cfg.get("exclude_narration")
                    self.exclude_narrations[category] = [val] if isinstance(val, str) else list(val)
                if "payees" in cat_cfg or "payee" in cat_cfg:
                    val = cat_cfg.get("payees") if "payees" in cat_cfg else cat_cfg.get("payee")
                    self.payees[category] = [val] if isinstance(val, str) else list(val)
                if "exclude_payees" in cat_cfg or "exclude_payee" in cat_cfg:
                    val = cat_cfg.get("exclude_payees") if "exclude_payees" in cat_cfg else cat_cfg.get("exclude_payee")
                    self.exclude_payees[category] = [val] if isinstance(val, str) else list(val)

        # Regenerate queries with all parsed options
        self.queries = self._generate_queries()

        # Direct raw query overrides (highest precedence)
        if "queries" in cfg_dict and isinstance(cfg_dict["queries"], dict):
            self.queries.update(cfg_dict["queries"])

        if "payee_country_map" in cfg_dict and isinstance(cfg_dict["payee_country_map"], dict):
            self.payee_country_map.update(cfg_dict["payee_country_map"])

        if "marriage_allowance" in cfg_dict:
            self.marriage_allowance = cfg_dict["marriage_allowance"]

    def get_marriage_allowance(self, user: Optional[str] = None, tax_year: Optional[str] = None) -> str:
        """
        Resolves the Marriage Allowance role ('recipient', 'transferor', or 'none')
        for the given user and tax year according to the parsed configuration.
        """
        if self.marriage_allowance is None:
            return "none"

        def _normalize_role(val: Any) -> str:
            if val is True:
                return "recipient"
            if not val or val is False:
                return "none"
            s = str(val).strip().lower()
            if s in ("recipient", "receiver", "received"):
                return "recipient"
            if s in ("transferor", "giver", "transferred"):
                return "transferor"
            return "none"

        def _tax_year_start(ty: str) -> int:
            try:
                return int(str(ty).replace("-", "/").split("/")[0])
            except Exception:
                return 0

        # Case 1: Simple string or bool (applies to all users and all tax years)
        if isinstance(self.marriage_allowance, (str, bool)):
            return _normalize_role(self.marriage_allowance)

        if not isinstance(self.marriage_allowance, dict):
            return "none"

        u_clean = str(user).strip().lower() if user else ""
        ty_clean = str(tax_year).strip().replace("-", "/") if tax_year else ""

        # Case 2: Config is keyed by tax year, e.g. {"2022/23": {"Alice": "recipient"}}
        if ty_clean:
            for y_k, y_val in self.marriage_allowance.items():
                if str(y_k).strip().replace("-", "/") == ty_clean:
                    if isinstance(y_val, dict):
                        for u_k, u_v in y_val.items():
                            if u_clean and str(u_k).strip().lower() == u_clean:
                                return _normalize_role(u_v)
                    else:
                        return _normalize_role(y_val)

        # Case 3: Config is keyed by user, e.g. {"Alice": ...}
        for u_k, u_val in self.marriage_allowance.items():
            if u_clean and str(u_k).strip().lower() == u_clean:
                if isinstance(u_val, (str, bool)):
                    return _normalize_role(u_val)
                if isinstance(u_val, dict):
                    role = _normalize_role(
                        u_val.get("role") or u_val.get("status") or u_val.get("type") or u_val.get("value")
                    )
                    # Check explicit years list
                    if "years" in u_val and ty_clean:
                        allowed_years = [str(y).strip().replace("-", "/") for y in u_val["years"]]
                        if ty_clean not in allowed_years:
                            return "none"
                    # Check year range
                    if "from_year" in u_val and ty_clean:
                        if _tax_year_start(ty_clean) < _tax_year_start(u_val["from_year"]):
                            return "none"
                    if "to_year" in u_val and ty_clean:
                        if _tax_year_start(ty_clean) > _tax_year_start(u_val["to_year"]):
                            return "none"
                    # Check if dict maps tax_year -> role, e.g. {"2022/23": "recipient"}
                    if ty_clean:
                        for sub_k, sub_v in u_val.items():
                            if str(sub_k).strip().replace("-", "/") == ty_clean:
                                return _normalize_role(sub_v)
                    if role != "none":
                        return role

        # Case 4: Config is keyed by role name, e.g. {"recipient": ["Alice"], "transferor": ["Bob"]}
        for role_name in ("recipient", "receiver", "received", "transferor", "giver", "transferred"):
            if role_name in self.marriage_allowance:
                users_spec = self.marriage_allowance[role_name]
                if isinstance(users_spec, (list, tuple)):
                    if any(u_clean and str(u).strip().lower() == u_clean for u in users_spec):
                        return _normalize_role(role_name)
                elif isinstance(users_spec, dict) and u_clean:
                    for u_k, u_years in users_spec.items():
                        if str(u_k).strip().lower() == u_clean:
                            if isinstance(u_years, (list, tuple)) and ty_clean:
                                allowed_years = [str(y).strip().replace("-", "/") for y in u_years]
                                if ty_clean in allowed_years:
                                    return _normalize_role(role_name)
                            else:
                                return _normalize_role(role_name)

        return "none"

