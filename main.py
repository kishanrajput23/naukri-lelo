"""Naukri Lelo command line.

  python main.py search              find jobs and write an HTML + Excel report
  python main.py mark applied ID...  never show these jobs again (IDs or Naukri job URLs)
  python main.py list applied        show jobs you marked
"""

from __future__ import annotations

import argparse
import re
import sys
import webbrowser
from pathlib import Path
from typing import List

from naukri_lelo.config import ConfigError, load_config
from naukri_lelo.jobs import Job, apply_filters
from naukri_lelo.report import read_excel_statuses, write_reports
from naukri_lelo.search import BlockedError, NaukriSearcher, dedupe
from naukri_lelo.storage import STATUSES, JobStore

DEFAULT_CONFIG = Path(__file__).resolve().parent / "config.json"


def sync_excel_marks(cfg, store: JobStore) -> None:
    """Copy Applied / Not interested choices from recent Excel reports into the database."""
    statuses, skipped = read_excel_statuses(cfg.resolve(cfg.run.output_dir))
    changed = store.sync_statuses(statuses)
    if changed:
        print(f"Synced {changed} mark(s) from Excel reports.")
    for path in skipped:
        print(f"  ! Could not read {path} (close it in Excel if it's open); its marks will sync next time.")


def cmd_search(args) -> int:
    cfg = load_config(args.config)
    if args.show_browser:
        cfg.run.show_browser = True
    only_new = cfg.run.only_new_jobs and not args.all

    combos = len(cfg.search.keywords) * max(1, len(cfg.search.locations))
    print(f"Searching Naukri: {combos} search(es), up to {cfg.run.pages_per_search} page(s) each...")

    fetched: List[Job] = []
    failures = 0
    blocked = False
    try:
        with NaukriSearcher(cfg) as searcher:
            for keyword, location, jobs, error in searcher.search_all():
                where = f" in {location}" if location else ""
                if error and error != "blocked":
                    failures += 1
                    print(f"  ! '{keyword}'{where}: failed ({error})")
                else:
                    print(f"  - '{keyword}'{where}: {len(jobs)} job(s)")
                fetched.extend(jobs)
    except BlockedError as e:
        blocked = True
        print(f"\nStopped early: {e}")
    except KeyboardInterrupt:
        print("\nInterrupted - building report from what was collected so far.")

    if not fetched:
        print("\nNo jobs were fetched." + ("" if blocked or failures else " Try wider search settings."))
        return 1 if (blocked or failures) else 0

    unique = dedupe(fetched)
    matched, rejected = apply_filters(
        unique, cfg.filters, cfg.search.freshness_days, cfg.search.experience_years
    )

    with JobStore(cfg.resolve(cfg.run.database)) as store:
        sync_excel_marks(cfg, store)
        status = store.statuses(j.job_id for j in matched)
        done = [j for j in matched if status.get(j.job_id) in ("applied", "ignored")]
        seen_before = [j for j in matched if status.get(j.job_id) == "new"]
        result = [j for j in matched if status.get(j.job_id) not in ("applied", "ignored")]
        if only_new:
            result = [j for j in result if j.job_id not in status]
        result = result[: cfg.run.max_jobs]
        store.upsert(result)

    summary = (
        f"{len(result)} job(s) to review | fetched {len(unique)} unique, "
        f"{len(unique) - len(matched)} filtered out, {len(done)} already applied/ignored"
        + (f", {len(seen_before)} shown in earlier runs" if only_new else "")
    )
    print(f"\n{summary}")
    if rejected:
        print("Filtered out because: " + ", ".join(f"{k} ({v})" for k, v in sorted(rejected.items())))
    if not result:
        print("No new jobs, so no report was written.")
        return 0

    paths = write_reports(result, cfg.resolve(cfg.run.output_dir), summary)
    for job in result[:10]:
        print(f"  {job.match_score:5.1f}%  {job.title[:45]:45}  {job.company[:25]:25}  {job.url}")
    if len(result) > 10:
        print(f"  ... and {len(result) - 10} more in the report")
    print("\nReport:")
    for p in paths:
        print(f"  {p}")
    if args.open and paths:
        webbrowser.open(paths[0].resolve().as_uri())
    return 0


def _job_ids(values: List[str]) -> List[str]:
    ids = []
    for v in values:
        # Accept plain IDs or Naukri job URLs (the ID is the trailing number).
        m = re.search(r"(\d{6,})(?:[/?#].*)?$", v.strip())
        if not m:
            raise ValueError(f"Not a job ID or Naukri job URL: {v}")
        ids.append(m.group(1))
    return ids


def cmd_mark(args) -> int:
    cfg = load_config(args.config)
    ids = _job_ids(args.job_ids)
    with JobStore(cfg.resolve(cfg.run.database)) as store:
        updated, missing = store.set_status(ids, args.status)
    if updated:
        print(f"Marked {len(updated)} job(s) as {args.status}: {', '.join(updated)}")
    if missing:
        print(f"Unknown job ID(s), not in any report yet: {', '.join(missing)}")
    return 0 if updated else 1


def cmd_list(args) -> int:
    cfg = load_config(args.config)
    with JobStore(cfg.resolve(cfg.run.database)) as store:
        sync_excel_marks(cfg, store)
        rows = store.list_jobs(args.status)
    if not rows:
        print(f"No jobs with status '{args.status}'.")
        return 0
    for job, first_seen, changed in rows:
        print(f"{job.job_id}  {(changed or first_seen)[:10]}  {job.title[:45]:45}  {job.company[:25]:25}  {job.url}")
    print(f"\n{len(rows)} job(s)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="naukri-lelo", description="Find relevant Naukri jobs to apply to manually.")
    parser.add_argument("-c", "--config", default=str(DEFAULT_CONFIG), help="path to config.json")
    sub = parser.add_subparsers(dest="command")

    s = sub.add_parser("search", help="search Naukri and write a report (default)")
    s.add_argument("--all", action="store_true", help="include jobs already shown in earlier runs")
    s.add_argument("--show-browser", action="store_true", help="show the browser window while searching")
    s.add_argument("--open", action="store_true", help="open the HTML report when done")
    s.set_defaults(func=cmd_search)

    m = sub.add_parser("mark", help="mark jobs as applied/ignored (hidden from future reports)")
    m.add_argument("status", choices=STATUSES)
    m.add_argument("job_ids", nargs="+", help="job IDs or Naukri job URLs")
    m.set_defaults(func=cmd_mark)

    l = sub.add_parser("list", help="list tracked jobs by status")
    l.add_argument("status", nargs="?", default="applied", choices=STATUSES)
    l.set_defaults(func=cmd_list)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        args = parser.parse_args(["--config", args.config, "search"])
    try:
        return args.func(args)
    except (ConfigError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
