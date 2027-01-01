# Naukri Lelo

Finds relevant jobs on Naukri using your filters, ranks them by how well they match your skills, and gives you
an HTML + Excel list with direct links so you can **apply manually**.

- 🔍 Searches by keyword, location, experience, salary, work mode, company type and freshness
- 🎯 Filters out off-target jobs and scores each job against your skills
- 🆕 Shows only new jobs on every run, and can run automatically during the day
- 🔒 Read-only: it never logs in to Naukri and never applies for you

## Screenshots

**HTML report**: search box, sortable columns, matched skills and a direct link for each job.

![HTML report](docs/images/report-html.png)

**Excel report**: the same list with a **Status** dropdown (Applied / Not interested) that colours the row.

![Excel report](docs/images/report-excel.png)

## Quick start

```powershell
git clone https://github.com/kishanrajput23/naukri-lelo.git
cd naukri-lelo
pip install -r requirements.txt
python -m playwright install chromium
```

1. Edit [`config.json`](config.json) with your roles, cities, experience and skills ([options](#configuration)).
2. Run `python main.py search --open` to get your first list.
3. Optional: run `.\schedule.ps1` to search automatically every 3 hours ([details](#automatic-runs)).

## Usage

| Command | What it does |
|---|---|
| `python main.py search --open` | Search now, write the report, open it in the browser |
| `python main.py search --all` | Also include jobs shown in earlier runs |
| `python main.py search --show-browser` | Show the browser while searching (useful if something fails) |
| `python main.py mark applied <id or link>...` | Record jobs you applied to; they never appear again |
| `python main.py mark ignored <id or link>...` | Hide jobs you're not interested in |
| `python main.py mark new <id>` | Undo a mark |
| `python main.py list applied` | List jobs you marked (`applied` or `ignored`) |

Each run saves `output\<YYYY-MM-DD>\jobs_<HHMM>.html` and `.xlsx` and refreshes `output\latest.html`. Runs with no
new jobs don't create files. A job is shown only once even if you don't mark it; marking is optional and only
needed for a permanent record. Marking can be done with the `mark` command or with the Excel **Status** column:
each run reads Applied / Not interested from the last 30 days of Excel reports (save the file first). Clearing a
Status in Excel doesn't unmark a job; use `mark new` for that.

## Configuration

All settings live in [`config.json`](config.json).

**`search`**, sent to Naukri:

| Key | Example | Notes |
|---|---|---|
| `keywords` | `["c++ qt", "c++ developer"]` | Required. One search per keyword and location |
| `locations` | `["bangalore", "pune"]` | `[]` = all India |
| `experience_years` | `4` | `null` = any. Naukri takes whole years, so `3.5` searches as `3` |
| `freshness_days` | `7` | `1`, `3`, `7`, `15` or `30`; `null` = any |
| `work_modes` | `["remote", "hybrid"]` | `office`, `hybrid`, `remote`; `[]` = any |
| `salary_ranges` | `["10to15", "15to25"]` | Lakhs: `0to3 3to6 6to10 10to15 15to25 25to50 50to75 75to100` |
| `company_types` | `["startup"]` | `foreign_mnc indian_mnc corporate startup govt_psu others` |

**`filters`**, applied to the results:

| Key | Notes |
|---|---|
| `skills` | Your skills. The **match score** is the % of them a job mentions |
| `min_match_score` | Hide jobs scoring below this (0-100) |
| `must_include_any` | Keep only jobs mentioning at least one of these. Naukri's search is fuzzy, so this removes off-target jobs |
| `title_must_include_any` | Stricter: the job title must contain one of these |
| `exclude_keywords`, `exclude_companies` | Hide jobs containing these words, or from these companies |
| `min_salary_lpa`, `include_undisclosed_salary` | Minimum disclosed salary (LPA), and whether to keep jobs that hide their salary |
| `apply_type` | `all`, `naukri_only` or `company_site_only` |

Matching respects word boundaries (`java` doesn't match `javascript`) and handles `c++`, `node.js`, `C++17`, `Qt6`.

**`run`**: `pages_per_search` (20 jobs per page), `max_jobs`, `delay_seconds` (random pause between page loads),
`show_browser`, `only_new_jobs`, `output_dir`, `database`.

## Automatic runs

```powershell
.\schedule.ps1                                  # daily at 9 AM, 12, 3, 6 and 9 PM
.\schedule.ps1 -EveryHours 2 -StartTime 08:00 -EndTime 22:00
.\schedule.ps1 -Remove                          # stop automatic runs
Start-ScheduledTask -TaskName 'Naukri Lelo'     # run once now
```

Runs happen silently in the background. A Windows notification opens `output\latest.html` when new jobs are
found, and a quiet one says "No new jobs this time" otherwise. Logs go to `logs\scheduled.log`, with the start
time and duration of every run. Run `.\schedule.ps1` again after changing its options; `config.json`
changes apply on the next run.

- **Asleep or off:** missed runs are caught up once after the laptop wakes, and later runs that day still happen.
  `-WakeToRun` wakes the laptop instead.
- **Locked screen:** runs normally. **Signed out:** doesn't run. **On battery:** runs. **Offline:** waits.

## Project structure

```
naukri-lelo/
├── main.py             # command line: search / mark / list
├── run_scheduled.py    # scheduled run: search, log, notify
├── schedule.ps1        # Windows Task Scheduler setup
├── config.json         # your settings
├── naukri_lelo/        # config, search, jobs (filters and scoring), report, storage
├── tests/
├── output/             # reports, one folder per day (created on first run)
├── data/jobs.db        # jobs already shown or marked. Keep it, or old jobs reappear
└── logs/               # scheduled run logs. Safe to delete
```

## Notes

- **Platforms:** search, reports and commands work on Windows, and should work on macOS / Linux with `python3`
  (untested). Automatic runs and notifications are Windows-only; elsewhere use `cron` or `launchd`.
- **Fair use:** this tool only reads public search results, but automated access is against most job sites'
  terms. Keep runs a few hours apart; very frequent runs can get your IP rate-limited.
- **If searches stop working**, Naukri has probably changed its website. Run with `--show-browser` and
  [open an issue](https://github.com/kishanrajput23/naukri-lelo/issues).

---

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and guidelines, and follow the
[Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately as described in [SECURITY.md](SECURITY.md).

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
