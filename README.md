# Naukri Lelo

Finds relevant jobs on Naukri using your filters and gives you a ranked list (HTML + Excel) with direct
links, so you can **apply manually**. It never logs in and never applies, so it has no access to your account.

## Screenshots

**HTML report** (`output\latest.html`): ranked jobs with match score, salary, location, matched skills and a
direct link. Use the box at the top to filter, and click a column header to sort.

![HTML report](docs/images/report-html.png)

**Excel report**: the same list, with a **Status** dropdown in the last column. Applied rows turn green, and
Not interested rows turn grey. (A few columns are hidden in this screenshot to fit the page.)

![Excel report](docs/images/report-excel.png)

## Setup (one time)

```powershell
cd naukri-lelo
pip install -r requirements.txt
python -m playwright install chromium
```

## Daily use

Once the scheduled task is set up (see [Automatic runs](#automatic-runs-windows-task-scheduler)), there is
nothing to type: wait for the notification, open `output\latest.html` or the day's Excel file, and apply.
The commands below are optional, for running a search yourself or keeping a permanent record.

```powershell
python main.py search --open          # search now, write report, open it in your browser
python main.py mark applied 281226018290 https://www.naukri.com/job-listings-...-281226013731
python main.py mark ignored 281226010669   # not interested; hide forever
python main.py mark new 281226010669       # undo a mark
python main.py list applied               # what you've applied to
python main.py search --all               # also include jobs shown in earlier runs
python main.py search --show-browser      # watch the browser (useful if something fails)
```

Each run writes its report to a folder for that day, `output\<YYYY-MM-DD>\jobs_<HHMM>.html` and `.xlsx`, and
refreshes `output\latest.html` (bookmark it). Runs that find no new jobs don't create any files.

- **Excel:** the last column, **Status**, has an Applied / Not interested dropdown that colours the row. It is
  for your own tracking only; the tool does not read it back.
- **HTML:** search box, column sorting, and a "Done" tick box. The tick box is saved only in that browser.
- **Hiding a job from future runs** needs `mark applied` / `mark ignored`. Even without marking, a job is shown
  only once, because each run lists only new jobs (`only_new_jobs`).

## Folder structure

```
naukri-lelo/
├── main.py                 # command line: search / mark / list
├── run_scheduled.py        # used by the scheduled task: runs a search, logs, shows a notification
├── schedule.ps1            # registers / removes the Windows scheduled task
├── config.json             # your search settings and filters
├── requirements.txt
├── README.md
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── LICENSE
├── naukri_lelo/            # the Python package (underscore: hyphens are not allowed in imports)
│   ├── config.py           # loads and validates config.json
│   ├── search.py           # opens Naukri in a browser and reads the search results
│   ├── jobs.py             # job parsing, filters, and match score
│   ├── report.py           # HTML and Excel reports
│   └── storage.py          # SQLite record of seen / applied / ignored jobs
├── tests/
│   └── test_naukri_lelo.py
├── docs/
│   └── images/             # screenshots used in this README
├── .github/
│   ├── ISSUE_TEMPLATE/     # bug report and feature request forms
│   ├── workflows/ci.yml    # runs the tests on every push and pull request
│   ├── dependabot.yml      # monthly pull requests for dependency updates
│   └── pull_request_template.md
│
│   Created when the tool runs (not committed to git):
├── output/
│   ├── latest.html         # newest report
│   └── 2026-12-29/
│       ├── jobs_0900.html
│       ├── jobs_0900.xlsx
│       └── ...
├── data/
│   └── jobs.db             # which jobs were already shown / marked. Keep it: deleting it makes old jobs reappear
└── logs/
    └── scheduled.log       # output of each scheduled run. Safe to delete any time
```

## Configuration (`config.json`)

### `search`: sent to Naukri
| Key | Example | Notes |
|---|---|---|
| `keywords` | `["python developer", "django"]` | Required. One search per keyword |
| `locations` | `["bangalore", "pune", "hyderabad"]` | One search per keyword x location; `[]` = all India |
| `experience_years` | `3` | Your experience; `null` = any. Decimals allowed: Naukri only takes whole years, so `3.5` searches as `3`. Write `4` to also see jobs that start at 4 years |
| `freshness_days` | `3` | One of `1, 3, 7, 15, 30`; `null` = any |
| `work_modes` | `["remote", "hybrid"]` | `office`, `hybrid`, `remote`; `[]` = any |
| `salary_ranges` | `["10to15", "15to25"]` | Lakhs: `0to3 3to6 6to10 10to15 15to25 25to50 50to75 75to100` |
| `company_types` | `["foreign_mnc", "startup"]` | `foreign_mnc indian_mnc corporate startup govt_psu others` |

### `filters`: applied locally on the results
| Key | Notes |
|---|---|
| `skills` | Your skills; used to compute the **match score** (% of your skills found in the job) |
| `min_match_score` | 0-100; hide jobs scoring below this |
| `must_include_any` | Job must mention at least one of these (title/skills/description) |
| `title_must_include_any` | Job title must contain at least one of these |
| `exclude_keywords` | Hide jobs whose title/description contains any of these |
| `exclude_companies` | Hide these companies (partial, case-insensitive match) |
| `min_salary_lpa` | Hide jobs whose disclosed maximum salary is below this (in lakhs per annum) |
| `include_undisclosed_salary` | `false` hides jobs that don't show a salary |
| `apply_type` | `all`, `naukri_only` (easy apply on Naukri), `company_site_only` |

Word matching respects word boundaries: `java` does not match `javascript`, while `c++`, `node.js`, and
versions such as `C++17` or `Qt6` work.

Naukri's search is fuzzy: a "python developer" search can also return Java or full-stack jobs. Use
`must_include_any` (or `title_must_include_any` for a stricter filter) to keep only the relevant ones.
The tool also re-checks freshness and experience locally, in case Naukri loosens those filters.

### `run`
| Key | Default | Notes |
|---|---|---|
| `pages_per_search` | `2` | 20 jobs per page |
| `max_jobs` | `200` | Maximum rows in a report |
| `delay_seconds` | `[3, 7]` | Random pause between page loads; keep it polite |
| `show_browser` | `false` | Naukri blocks headless browsers, so a real window is opened off-screen |
| `only_new_jobs` | `true` | Skip jobs already shown in an earlier run |

## Automatic runs (Windows Task Scheduler)

```powershell
.\schedule.ps1                                   # every 3 hours, 09:00-22:00 (9 AM, 12, 3, 6, 9 PM)
.\schedule.ps1 -EveryHours 2 -StartTime 08:00 -EndTime 22:00
.\schedule.ps1 -WakeToRun                        # also wake the laptop from sleep
.\schedule.ps1 -Remove                           # stop automatic runs
Start-ScheduledTask -TaskName 'Naukri Lelo'      # run it right now
```

The end time is a cutoff: a run exactly at the end time does not happen. After editing `schedule.ps1` or
changing options, run `.\schedule.ps1` again to apply them. Changes to `config.json` need no re-run.

Each scheduled run works silently in the background. When new jobs are found you get a Windows
notification; click it to open `output\latest.html`. Logs are in `logs\scheduled.log`.

- **Sleep / shut down / lid closed:** no runs happen. Missed runs are caught up once, shortly after the
  laptop wakes and is online (not once per missed slot), and the remaining runs that day still happen on time.
- **Locked screen:** runs normally. **Signed out:** no runs (the task needs your session).
- **On battery:** runs. **No internet:** waits until connected.
- `-WakeToRun` wakes the laptop for each run; avoid it if the laptop is often in a bag.

## Platform support

| Feature | Windows | macOS / Linux (untested) |
|---|---|---|
| `search`, filters, reports, `mark`, `list` | ✅ | Should work. Use `python3` instead of `python`; the browser window may be visible while searching |
| Automatic runs (`schedule.ps1`) | ✅ | ❌ Windows Task Scheduler only. Use `cron` or `launchd` to run `python3 main.py search` |
| Desktop notifications (`run_scheduled.py`) | ✅ | ❌ Skipped silently; the search and report still work |

## Notes

- Keep usage moderate (every 2-3 hours is fine). Automated access is against most job sites' terms; this tool
  is read-only and logged-out to keep the risk minimal, but very frequent runs can get your IP rate-limited.
- If Naukri changes its website the search may stop working; run with `--show-browser` to see what happens.

## Development

```powershell
pip install -r requirements.txt
python -m unittest discover -s tests -t .
```

CI runs the tests on Windows and Linux for every push and pull request.

---

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the setup, project structure, and
guidelines, and please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues as described
in [SECURITY.md](SECURITY.md).

## License

Released under the [MIT License](LICENSE).

---

## 🙋‍♂️ Author

**Kishan Kumar Rai**

- GitHub: https://github.com/kishanrajput23

---

<div align="center">

⭐ If you found this repository useful, consider giving it a star!

Made with ❤️ using **Python** & **Playwright**

</div>
