"""Turning raw Naukri search results into jobs, then filtering and scoring them."""

from __future__ import annotations

import html
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .config import FilterConfig

NAUKRI_BASE = "https://www.naukri.com"


@dataclass
class Job:
    job_id: str
    title: str
    company: str
    experience: str = ""
    salary: str = ""
    location: str = ""
    skills: str = ""
    description: str = ""
    posted: str = ""
    posted_at: Optional[str] = None
    url: str = ""
    company_apply_url: str = ""
    min_salary_lpa: Optional[float] = None
    max_salary_lpa: Optional[float] = None
    min_experience: Optional[int] = None
    max_experience: Optional[int] = None
    rating: str = ""
    matched_skills: List[str] = field(default_factory=list)
    match_score: float = 0.0
    search_keyword: str = ""
    search_location: str = ""

    @property
    def apply_on(self) -> str:
        return "Company site" if self.company_apply_url else "Naukri"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Job":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)


def _clean_text(value: Any) -> str:
    if not value:
        return ""
    text = re.sub(r"<br\s*/?>", " ", str(value), flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _placeholder(raw: Dict[str, Any], kind: str) -> str:
    for p in raw.get("placeholders") or []:
        if isinstance(p, dict) and p.get("type") == kind:
            return str(p.get("label") or "").strip()
    return ""


def _salary_lpa(raw: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    detail = raw.get("salaryDetail") or {}
    if not isinstance(detail, dict) or detail.get("hideSalary"):
        return None, None
    try:
        lo = float(detail.get("minimumSalary") or 0)
        hi = float(detail.get("maximumSalary") or 0)
    except (TypeError, ValueError):
        return None, None
    if lo <= 0 and hi <= 0:
        return None, None
    hi = hi or lo
    return round(lo / 100000, 2), round(hi / 100000, 2)


def _absolute_url(path: Any) -> str:
    if not path:
        return ""
    path = str(path)
    if path.startswith("http"):
        return path
    return NAUKRI_BASE + (path if path.startswith("/") else "/" + path)


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def parse_job(raw: Dict[str, Any], keyword: str = "", location: str = "") -> Optional[Job]:
    """Convert one item of the search API's ``jobDetails`` list. Returns None if unusable."""
    if not isinstance(raw, dict):
        return None
    job_id = str(raw.get("jobId") or "").strip()
    title = _clean_text(raw.get("title"))
    if not job_id or not title:
        return None

    posted_at = None
    created = raw.get("createdDate")
    if isinstance(created, (int, float)) and created > 0:
        try:
            posted_at = datetime.fromtimestamp(created / 1000).strftime("%Y-%m-%d %H:%M")
        except (OverflowError, OSError, ValueError):
            posted_at = None

    rating = ""
    amb = raw.get("ambitionBoxData")
    if isinstance(amb, dict) and amb.get("AggregateRating"):
        rating = f"{amb.get('AggregateRating')} ({amb.get('ReviewsCount', 0)} reviews)"

    lo, hi = _salary_lpa(raw)
    return Job(
        job_id=job_id,
        title=title,
        company=_clean_text(raw.get("companyName")),
        experience=raw.get("experienceText") or _placeholder(raw, "experience"),
        salary=_placeholder(raw, "salary") or "Not disclosed",
        location=_placeholder(raw, "location"),
        skills=_clean_text(raw.get("tagsAndSkills")),
        description=_clean_text(raw.get("jobDescription")),
        posted=str(raw.get("footerPlaceholderLabel") or ""),
        posted_at=posted_at,
        url=_absolute_url(raw.get("jdURL")),
        company_apply_url=str(raw.get("applyRedirectUrl") or ""),
        min_salary_lpa=lo,
        max_salary_lpa=hi,
        min_experience=_int_or_none(raw.get("minimumExperience")),
        max_experience=_int_or_none(raw.get("maximumExperience")),
        rating=rating,
        search_keyword=keyword,
        search_location=location,
    )


def _term_pattern(term: str) -> "re.Pattern[str]":
    # Boundaries that also work for terms like "c++", ".net" or "node.js", stop "java" from
    # matching inside "javascript", but still let versions match ("c++17", "qt6", "java8").
    return re.compile(r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z])")


def contains_term(text: str, term: str) -> bool:
    return bool(term) and bool(_term_pattern(term).search(text.lower()))


def match_skills(job: Job, skills: Iterable[str]) -> Tuple[List[str], float]:
    skills = [s for s in skills if s.strip()]
    if not skills:
        return [], 0.0
    haystack = " ".join([job.title, job.skills, job.description])
    matched = [s for s in skills if contains_term(haystack, s)]
    return matched, round(100.0 * len(matched) / len(skills), 1)


def rejection_reason(
    job: Job,
    f: FilterConfig,
    freshness_days: Optional[int] = None,
    experience_years: Optional[int] = None,
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Return why a job fails the filters, or None if it passes. Also sets the match score.

    freshness_days / experience_years re-check the search filters locally, because Naukri
    sometimes loosens a search and returns older or off-target jobs.
    """
    if freshness_days and job.posted_at:
        try:
            posted = datetime.strptime(job.posted_at, "%Y-%m-%d %H:%M")
        except ValueError:
            posted = None
        # One day of slack for time zones and Naukri's own rounding.
        if posted and (now or datetime.now()) - posted > timedelta(days=freshness_days + 1):
            return f"older than {freshness_days} days"

    if experience_years is not None:
        if job.min_experience is not None and job.min_experience > experience_years:
            return "experience mismatch"
        if job.max_experience is not None and job.max_experience < experience_years:
            return "experience mismatch"

    full_text = " ".join([job.title, job.company, job.skills, job.description])

    for word in f.exclude_keywords:
        if contains_term(job.title, word) or contains_term(job.description, word):
            return f"excluded keyword '{word}'"

    company = job.company.lower()
    for name in f.exclude_companies:
        if name.lower() in company:
            return f"excluded company '{name}'"

    if f.title_must_include_any and not any(contains_term(job.title, t) for t in f.title_must_include_any):
        return "title has none of title_must_include_any"

    if f.must_include_any and not any(contains_term(full_text, t) for t in f.must_include_any):
        return "none of must_include_any found"

    if f.min_salary_lpa > 0:
        if job.max_salary_lpa is None:
            if not f.include_undisclosed_salary:
                return "salary not disclosed"
        elif job.max_salary_lpa < f.min_salary_lpa:
            return f"salary below {f.min_salary_lpa} LPA"
    elif job.max_salary_lpa is None and not f.include_undisclosed_salary:
        return "salary not disclosed"

    if f.apply_type == "naukri_only" and job.company_apply_url:
        return "applies on company site"
    if f.apply_type == "company_site_only" and not job.company_apply_url:
        return "applies on Naukri"

    job.matched_skills, job.match_score = match_skills(job, f.skills)
    if f.skills and job.match_score < f.min_match_score:
        return f"match score {job.match_score} < {f.min_match_score}"
    return None


def apply_filters(
    jobs: Iterable[Job],
    f: FilterConfig,
    freshness_days: Optional[int] = None,
    experience_years: Optional[int] = None,
) -> Tuple[List[Job], Dict[str, int]]:
    """Filter jobs and sort the keepers by score (best first), then by newest."""
    kept: List[Job] = []
    rejected: Dict[str, int] = {}
    for job in jobs:
        reason = rejection_reason(job, f, freshness_days, experience_years)
        if reason is None:
            kept.append(job)
        else:
            key = reason.split(" '")[0]
            rejected[key] = rejected.get(key, 0) + 1
    kept.sort(key=lambda j: (j.match_score, j.posted_at or ""), reverse=True)
    return kept, rejected
