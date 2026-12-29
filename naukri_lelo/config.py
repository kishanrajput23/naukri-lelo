"""Loading and validating config.json."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Values Naukri's search URL understands (verified against live search results).
WORK_MODES = {"office": "0", "remote": "2", "hybrid": "3"}
SALARY_RANGES = ["0to3", "3to6", "6to10", "10to15", "15to25", "25to50", "50to75", "75to100"]
COMPANY_TYPES = {
    "foreign_mnc": "213",
    "indian_mnc": "217",
    "corporate": "211",
    "startup": "62",
    "govt_psu": "215",
    "others": "63",
}
FRESHNESS_DAYS = [1, 3, 7, 15, 30]
APPLY_TYPES = ["all", "naukri_only", "company_site_only"]


class ConfigError(ValueError):
    pass


@dataclass
class SearchConfig:
    keywords: List[str]
    locations: List[str] = field(default_factory=list)
    experience_years: Optional[int] = None
    freshness_days: Optional[int] = None
    work_modes: List[str] = field(default_factory=list)
    salary_ranges: List[str] = field(default_factory=list)
    company_types: List[str] = field(default_factory=list)


@dataclass
class FilterConfig:
    skills: List[str] = field(default_factory=list)
    must_include_any: List[str] = field(default_factory=list)
    title_must_include_any: List[str] = field(default_factory=list)
    exclude_keywords: List[str] = field(default_factory=list)
    exclude_companies: List[str] = field(default_factory=list)
    min_salary_lpa: float = 0
    include_undisclosed_salary: bool = True
    apply_type: str = "all"
    min_match_score: float = 0


@dataclass
class RunConfig:
    pages_per_search: int = 2
    max_jobs: int = 200
    delay_seconds: Tuple[float, float] = (3, 7)
    show_browser: bool = False
    only_new_jobs: bool = True
    output_dir: str = "output"
    database: str = "data/jobs.db"


@dataclass
class Config:
    search: SearchConfig
    filters: FilterConfig
    run: RunConfig
    base_dir: Path = Path(".")

    def resolve(self, path: str) -> Path:
        p = Path(path)
        return p if p.is_absolute() else self.base_dir / p


def _str_list(section: Dict[str, Any], key: str, name: str) -> List[str]:
    value = section.get(key, [])
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"'{name}.{key}' must be a list of strings")
    return [v.strip() for v in value if v.strip()]


def _choices(values: List[str], allowed, name: str) -> List[str]:
    cleaned = [v.lower() for v in values]
    bad = [v for v in cleaned if v not in allowed]
    if bad:
        raise ConfigError(f"'{name}' has invalid value(s) {bad}; allowed: {sorted(allowed)}")
    return list(dict.fromkeys(cleaned))


def _number(section: Dict[str, Any], key: str, name: str, default, minimum=0, integer=False):
    value = section.get(key, default)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"'{name}.{key}' must be a number")
    if integer and int(value) != value:
        raise ConfigError(f"'{name}.{key}' must be a whole number")
    if value < minimum:
        raise ConfigError(f"'{name}.{key}' must be >= {minimum}")
    return int(value) if integer else value


def _bool(section: Dict[str, Any], key: str, name: str, default: bool) -> bool:
    value = section.get(key, default)
    if not isinstance(value, bool):
        raise ConfigError(f"'{name}.{key}' must be true or false")
    return value


def parse_config(raw: Dict[str, Any], base_dir: Path = Path(".")) -> Config:
    if not isinstance(raw, dict):
        raise ConfigError("Config root must be a JSON object")
    s = raw.get("search") or {}
    f = raw.get("filters") or {}
    r = raw.get("run") or {}
    for name, sec in (("search", s), ("filters", f), ("run", r)):
        if not isinstance(sec, dict):
            raise ConfigError(f"'{name}' must be a JSON object")

    keywords = _str_list(s, "keywords", "search")
    if not keywords:
        raise ConfigError("'search.keywords' needs at least one keyword")

    freshness = _number(s, "freshness_days", "search", None, minimum=1, integer=True)
    if freshness is not None and freshness not in FRESHNESS_DAYS:
        raise ConfigError(f"'search.freshness_days' must be one of {FRESHNESS_DAYS}")

    # Naukri only accepts whole years, so 3.5 searches as 3 (jobs whose range includes 3).
    experience = _number(s, "experience_years", "search", None)
    if experience is not None:
        if experience > 50:
            raise ConfigError("'search.experience_years' must be between 0 and 50")
        experience = int(math.floor(experience))

    search = SearchConfig(
        keywords=keywords,
        locations=_str_list(s, "locations", "search"),
        experience_years=experience,
        freshness_days=freshness,
        work_modes=_choices(_str_list(s, "work_modes", "search"), WORK_MODES, "search.work_modes"),
        salary_ranges=_choices(_str_list(s, "salary_ranges", "search"), SALARY_RANGES, "search.salary_ranges"),
        company_types=_choices(_str_list(s, "company_types", "search"), COMPANY_TYPES, "search.company_types"),
    )

    apply_type = str(f.get("apply_type", "all")).lower()
    if apply_type not in APPLY_TYPES:
        raise ConfigError(f"'filters.apply_type' must be one of {APPLY_TYPES}")
    min_score = _number(f, "min_match_score", "filters", 0) or 0
    if min_score > 100:
        raise ConfigError("'filters.min_match_score' must be between 0 and 100")

    filters = FilterConfig(
        skills=_str_list(f, "skills", "filters"),
        must_include_any=_str_list(f, "must_include_any", "filters"),
        title_must_include_any=_str_list(f, "title_must_include_any", "filters"),
        exclude_keywords=_str_list(f, "exclude_keywords", "filters"),
        exclude_companies=_str_list(f, "exclude_companies", "filters"),
        min_salary_lpa=_number(f, "min_salary_lpa", "filters", 0) or 0,
        include_undisclosed_salary=_bool(f, "include_undisclosed_salary", "filters", True),
        apply_type=apply_type,
        min_match_score=min_score,
    )

    delay = r.get("delay_seconds", [3, 7])
    if isinstance(delay, (int, float)) and not isinstance(delay, bool):
        delay = [delay, delay]
    if (
        not isinstance(delay, list)
        or len(delay) != 2
        or not all(isinstance(d, (int, float)) and not isinstance(d, bool) and d >= 0 for d in delay)
        or delay[0] > delay[1]
    ):
        raise ConfigError("'run.delay_seconds' must be [min, max] with 0 <= min <= max")

    run = RunConfig(
        pages_per_search=_number(r, "pages_per_search", "run", 2, minimum=1, integer=True),
        max_jobs=_number(r, "max_jobs", "run", 200, minimum=1, integer=True),
        delay_seconds=(float(delay[0]), float(delay[1])),
        show_browser=_bool(r, "show_browser", "run", False),
        only_new_jobs=_bool(r, "only_new_jobs", "run", True),
        output_dir=str(r.get("output_dir") or "output"),
        database=str(r.get("database") or "data/jobs.db"),
    )
    return Config(search=search, filters=filters, run=run, base_dir=base_dir)


def load_config(path) -> Config:
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"Invalid JSON in {path}: line {e.lineno}, column {e.colno}: {e.msg}") from e
    return parse_config(raw, base_dir=path.resolve().parent)
