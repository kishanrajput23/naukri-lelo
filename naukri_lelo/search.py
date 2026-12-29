"""Fetching search results from Naukri with a real browser (read-only, logged out)."""

from __future__ import annotations

import random
import re
import time
from typing import Callable, Dict, Iterator, List, Optional, Tuple
from urllib.parse import parse_qs, urlencode, urlparse

from .config import COMPANY_TYPES, WORK_MODES, Config
from .jobs import NAUKRI_BASE, Job, parse_job

RESULTS_PER_PAGE = 20
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)


class BlockedError(RuntimeError):
    """Naukri refused the request (bot protection / access denied)."""


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = text.replace("c++", "c plus plus").replace("c#", "c sharp")
    text = re.sub(r"(^|\s)\.net\b", r"\1dot net", text)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def build_search_url(cfg: Config, keyword: str, location: str = "", page: int = 1) -> str:
    """Build a Naukri search URL. Naukri reads keyword/location from the path, filters from the query."""
    kw = slugify(keyword)
    if not kw:
        raise ValueError(f"Keyword '{keyword}' has no usable characters")
    path = f"{kw}-jobs"
    loc = slugify(location)
    if loc:
        path += f"-in-{loc}"
    if page > 1:
        path += f"-{page}"

    s = cfg.search
    params: List[Tuple[str, str]] = []
    if s.experience_years is not None:
        params.append(("experience", str(s.experience_years)))
    if s.freshness_days is not None:
        params.append(("jobAge", str(s.freshness_days)))
    params += [("wfhType", WORK_MODES[m]) for m in s.work_modes]
    params += [("ctcFilter", r) for r in s.salary_ranges]
    params += [("qbusinessSize", COMPANY_TYPES[c]) for c in s.company_types]
    query = urlencode(params)
    return f"{NAUKRI_BASE}/{path}" + (f"?{query}" if query else "")


def is_search_response(url: str, keyword: str, location: str, page_no: int) -> bool:
    """True only for the search API call belonging to this exact keyword/location/page."""
    if "/jobapi/v3/search" not in url:
        return False
    q = parse_qs(urlparse(url).query)

    def norm(v: str) -> str:
        return slugify(v)

    return (
        q.get("pageNo", [""])[0] == str(page_no)
        and norm(q.get("keyword", [""])[0]) == norm(keyword)
        and norm(q.get("location", [""])[0]) == norm(location)
    )


class NaukriSearcher:
    """Context manager owning one browser session for the whole run."""

    def __init__(self, cfg: Config, log: Callable[[str], None] = print):
        self.cfg = cfg
        self.log = log
        self._pw = None
        self._browser = None
        self._page = None
        self._first_request = True

    def __enter__(self) -> "NaukriSearcher":
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise RuntimeError(
                "Playwright is not installed. Run: pip install -r requirements.txt "
                "and then: python -m playwright install chromium"
            ) from e

        args = ["--disable-blink-features=AutomationControlled"]
        if not self.cfg.run.show_browser:
            # Naukri blocks headless browsers, so use a real window placed off-screen.
            args.append("--window-position=-32000,-32000")
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=False, args=args)
            context = self._browser.new_context(
                user_agent=USER_AGENT, locale="en-IN", viewport={"width": 1366, "height": 850}
            )
            self._page = context.new_page()
        except Exception:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc) -> None:
        for closer in (self._browser, self._pw):
            if closer is None:
                continue
            try:
                closer.close() if closer is self._browser else closer.stop()
            except Exception:
                pass
        self._browser = self._pw = self._page = None

    def _pause(self) -> None:
        if self._first_request:
            self._first_request = False
            return
        lo, hi = self.cfg.run.delay_seconds
        time.sleep(random.uniform(lo, hi))

    def fetch_page(self, keyword: str, location: str, page_no: int) -> Tuple[List[Job], int]:
        """Return (jobs on this page, total matching jobs reported by Naukri)."""
        url = build_search_url(self.cfg, keyword, location, page_no)
        last_error: Optional[Exception] = None
        for attempt in (1, 2):
            self._pause()
            try:
                with self._page.expect_response(
                    lambda r: is_search_response(r.url, keyword, location, page_no), timeout=45000
                ) as info:
                    self._page.goto(url, wait_until="domcontentloaded", timeout=60000)
                response = info.value
                if response.status == 400 and page_no > 1:
                    # Naukri answers 400 when asked for a page past the last one.
                    return [], 0
                if response.status != 200:
                    raise RuntimeError(f"search API returned HTTP {response.status}")
                data = response.json()
                break
            except Exception as e:
                last_error = e
                if self._is_blocked():
                    raise BlockedError(
                        "Naukri denied access (bot protection). Wait a while, increase "
                        "run.delay_seconds, or set run.show_browser to true."
                    ) from e
                if attempt == 1:
                    self.log(f"    retrying ({type(e).__name__}: {str(e).splitlines()[0][:120]})")
        else:
            raise RuntimeError(f"Could not load {url}: {last_error}")

        if not isinstance(data, dict):
            return [], 0
        total = data.get("noOfJobs") or 0
        try:
            total = int(total)
        except (TypeError, ValueError):
            total = 0
        jobs = [parse_job(raw, keyword, location) for raw in data.get("jobDetails") or []]
        return [j for j in jobs if j is not None], total

    def _is_blocked(self) -> bool:
        try:
            title = (self._page.title() or "").lower()
        except Exception:
            return False
        return "access denied" in title or "captcha" in title

    def search_all(self) -> Iterator[Tuple[str, str, List[Job], Optional[str]]]:
        """Yield (keyword, location, jobs, error) for every keyword x location combination."""
        locations = self.cfg.search.locations or [""]
        for keyword in self.cfg.search.keywords:
            for location in locations:
                found: List[Job] = []
                error = None
                try:
                    for page_no in range(1, self.cfg.run.pages_per_search + 1):
                        jobs, total = self.fetch_page(keyword, location, page_no)
                        found.extend(jobs)
                        if not jobs or page_no * RESULTS_PER_PAGE >= total:
                            break
                except BlockedError:
                    yield keyword, location, found, "blocked"
                    raise
                except Exception as e:
                    error = str(e).splitlines()[0][:200]
                yield keyword, location, found, error


def dedupe(jobs: List[Job]) -> List[Job]:
    seen: Dict[str, Job] = {}
    for job in jobs:
        seen.setdefault(job.job_id, job)
    return list(seen.values())
