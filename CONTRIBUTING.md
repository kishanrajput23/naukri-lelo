# Contributing to Naukri Lelo

Thanks for your interest in contributing! Naukri Lelo finds relevant jobs on Naukri, filters and ranks them
against your skills, and writes an HTML + Excel list so you can apply manually. This guide will help you get
set up and make a useful contribution.

---

## Ground rules

These keep the tool safe for its users, so pull requests that break them won't be merged:

- **Read-only.** The tool must never log in to Naukri, apply to jobs, or send anything on the user's behalf.
- **Polite traffic.** Keep the random delay between page loads and don't add parallel requests or
  features that multiply page loads.
- **Personal data stays local.** Resumes, the job database, reports and logs must never be committed
  (see `.gitignore`), and nothing may be sent to third-party services.

---

## Getting Started

### Prerequisites

- Python 3.8+
- Windows for the scheduled-run features (`schedule.ps1`, notifications). Search, filters, reports and
  tests work on any OS.

### Local Setup

1. Fork this repository and clone your fork:
   ```bash
   git clone https://github.com/<your-username>/naukri-lelo.git
   cd naukri-lelo
   ```
2. Install dependencies and the browser:
   ```bash
   pip install -r requirements.txt
   python -m playwright install chromium
   ```
3. Run the tests:
   ```bash
   python -m unittest discover -s tests -t .
   ```
4. Try a real search with a **separate config**, so your own job history isn't affected. Copy
   `config.json`, point `run.database` and `run.output_dir` to a temporary folder, then:
   ```bash
   python main.py -c path/to/test-config.json search --show-browser
   ```

---

## Project Structure

See the **Project structure** section of the [README](README.md). In more detail:

| File | Responsibility |
|---|---|
| `naukri_lelo/config.py` | Loads and validates `config.json`. New options get a default and a validation error message here |
| `naukri_lelo/search.py` | Builds Naukri search URLs and reads results from the page's search API response |
| `naukri_lelo/jobs.py` | Parses raw results into `Job` objects, applies filters, computes the match score |
| `naukri_lelo/report.py` | Writes the HTML and Excel reports |
| `naukri_lelo/storage.py` | SQLite record of seen / applied / ignored jobs |
| `main.py` | Command line (`search`, `mark`, `list`) |
| `run_scheduled.py`, `schedule.ps1` | Windows scheduled runs, logging and notifications |

If Naukri changes its website, the fix almost always belongs in `search.py` (URL format or which
response is captured) or in `parse_job()` in `jobs.py` (field names).

---

## How to Contribute

1. **Check open issues** first, or open one to discuss your idea before writing a lot of code.
2. **Comment on the issue** before starting, so two people don't work on the same thing.
3. **Create a branch** off `main` with a descriptive name, e.g. `fix/salary-parsing`.
4. **Make your changes** following the conventions below, and add or update tests in `tests/`.
5. **Run the tests**, then do one real search with a test config if you touched searching or parsing.
6. **Open a Pull Request** against `main`, referencing the issue (e.g. `Fixes #12`). The PR template has a
   short checklist, and CI runs the tests automatically.

---

## Code Conventions

- Python 3.8 compatible: use `typing.List` / `Optional`, not `list[str]` or `X | None` at runtime.
- Standard library first. Avoid new dependencies unless there's no reasonable alternative.
- Validate user input in `config.py` with a clear error message rather than failing later.
- Comments explain **why**, not what.
- Keep changes focused; update the README when behaviour or options change.

---

## Reporting Bugs

Use the **Bug report** issue template. Include the relevant part of `logs/scheduled.log` or the command
output, and your OS and Python version. Remove anything personal before posting.

## Suggesting Features

Use the **Feature request** issue template and describe the problem it solves.

---

## Questions?

Open an issue with the `question` label. Happy to help you get started.
