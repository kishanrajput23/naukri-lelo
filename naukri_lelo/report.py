"""Writing the job list as an HTML page and an Excel (or CSV) file."""

from __future__ import annotations

import csv
import html
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .jobs import Job

LATEST_HTML = "latest.html"

COLUMNS = [
    ("Score %", lambda j: j.match_score),
    ("Title", lambda j: j.title),
    ("Company", lambda j: j.company),
    ("Experience", lambda j: j.experience),
    ("Salary", lambda j: j.salary),
    ("Location", lambda j: j.location),
    ("Posted", lambda j: j.posted_at or j.posted),
    ("Apply on", lambda j: j.apply_on),
    ("Matched skills", lambda j: ", ".join(j.matched_skills)),
    ("Job skills", lambda j: j.skills),
    ("Rating", lambda j: j.rating),
    ("Job ID", lambda j: j.job_id),
    ("Naukri link", lambda j: j.url),
]


STATUS_CHOICES = ["Applied", "Not interested"]


def add_status_column(ws, rows: int) -> None:
    """Append a 'Status' column with an Applied / Not interested dropdown and row colouring."""
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    col = ws.max_column + 1
    header = ws.cell(row=1, column=col, value="Status")
    header.font = Font(bold=True, color="FFFFFF")
    header.fill = PatternFill("solid", fgColor="275DF5")
    letter = header.column_letter
    ws.column_dimensions[letter].width = 16

    last = max(rows + 1, 2)
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUS_CHOICES) + '"', allow_blank=True)
    dv.error = "Pick Applied or Not interested from the list"
    dv.prompt = "Mark this job"
    ws.add_data_validation(dv)
    dv.add(f"{letter}2:{letter}{last}")

    add_status_colours(ws, letter, last)
    ws.auto_filter.ref = f"A1:{letter}{last}"


def add_status_colours(ws, letter: str, last: int) -> None:
    """Colour a row green when its Status is Applied and grey when Not interested."""
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Font, PatternFill

    def fill(colour: str) -> PatternFill:
        # Excel reads conditional-format fills from bgColor, so set both colours.
        return PatternFill(fill_type="solid", fgColor=colour, bgColor=colour)

    full_row = f"A2:{letter}{last}"
    ws.conditional_formatting.add(full_row, FormulaRule(formula=[f'${letter}2="Applied"'], fill=fill("C6EFCE")))
    ws.conditional_formatting.add(
        full_row,
        FormulaRule(formula=[f'${letter}2="Not interested"'], fill=fill("E7E7E7"), font=Font(color="808080")),
    )


def write_excel(jobs: Sequence[Job], path: Path) -> Optional[Path]:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        return None
    wb = Workbook()
    ws = wb.active
    ws.title = "Jobs"
    ws.append([c[0] for c in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="275DF5")
    link_col = len(COLUMNS)
    for row, job in enumerate(jobs, start=2):
        ws.append([fn(job) for _, fn in COLUMNS])
        if job.url:
            cell = ws.cell(row=row, column=link_col)
            cell.value = "Open job"
            cell.hyperlink = job.url
            cell.font = Font(color="0563C1", underline="single")
    widths = [9, 40, 28, 12, 18, 24, 17, 13, 30, 45, 18, 15, 12]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    ws.freeze_panes = "A2"
    add_status_column(ws, len(jobs))
    wb.save(str(path))
    return path


EXCEL_STATUS_MAP = {"applied": "applied", "not interested": "ignored"}


def read_excel_statuses(output_dir: Path, days: int = 30) -> Tuple[Dict[str, str], List[str]]:
    """Read the Status column from the report Excel files of the last `days` days.

    Returns ({job_id: "applied" | "ignored"}, [files that could not be read]). Blank statuses are ignored,
    and newer files win when the same job appears in more than one.
    """
    try:
        from openpyxl import load_workbook
    except ImportError:
        return {}, []
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    files = sorted(p for p in Path(output_dir).glob("*/jobs_*.xlsx") if p.parent.name >= cutoff)
    statuses: Dict[str, str] = {}
    skipped: List[str] = []
    for path in files:
        try:
            wb = load_workbook(str(path), read_only=True, data_only=True)
        except Exception:
            skipped.append(str(path))
            continue
        try:
            rows = wb.active.iter_rows(values_only=True)
            header = [str(h).strip() if h is not None else "" for h in next(rows, [])]
            if "Job ID" not in header or "Status" not in header:
                continue
            id_col, status_col = header.index("Job ID"), header.index("Status")
            for row in rows:
                if row is None or len(row) <= max(id_col, status_col):
                    continue
                status = EXCEL_STATUS_MAP.get(str(row[status_col] or "").strip().lower())
                job_id = str(row[id_col] or "").strip()
                if job_id.endswith(".0"):
                    job_id = job_id[:-2]
                if status and job_id:
                    statuses[job_id] = status
        except Exception:
            skipped.append(str(path))
        finally:
            wb.close()
    return statuses, skipped


def write_csv(jobs: Sequence[Job], path: Path) -> Path:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow([c[0] for c in COLUMNS])
        for job in jobs:
            writer.writerow([fn(job) for _, fn in COLUMNS])
    return path


def write_html(jobs: Sequence[Job], path: Path, summary: str) -> Path:
    e = html.escape
    rows: List[str] = []
    for j in jobs:
        apply_badge = (
            f'<a class="badge ext" href="{e(j.company_apply_url)}" target="_blank" rel="noopener">Company site</a>'
            if j.company_apply_url
            else '<span class="badge">Naukri</span>'
        )
        skills = ", ".join(j.matched_skills)
        rows.append(
            f"""<tr data-id="{e(j.job_id)}">
  <td class="score">{j.match_score:g}</td>
  <td><a href="{e(j.url)}" target="_blank" rel="noopener"><b>{e(j.title)}</b></a>
      <div class="muted">{e(j.company)}{(" &middot; &#9733; " + e(j.rating)) if j.rating else ""}</div>
      <div class="desc">{e(j.description[:280])}{"&hellip;" if len(j.description) > 280 else ""}</div></td>
  <td>{e(j.experience)}</td><td>{e(j.salary)}</td><td>{e(j.location)}</td>
  <td>{e(j.posted_at or "")}<div class="muted">{e(j.posted)}</div></td>
  <td>{apply_badge}</td>
  <td><div class="ok">{e(skills)}</div><div class="muted small">{e(j.skills)}</div></td>
  <td class="muted small">{e(j.job_id)}</td>
  <td><input type="checkbox" class="done" title="Mark as applied (this page only)"></td>
</tr>"""
        )
    body = "\n".join(rows) or '<tr><td colspan="10">No matching jobs this time.</td></tr>'
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Naukri Lelo - {len(jobs)} jobs</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#222}}
h1{{margin:0 0 4px}} .muted{{color:#777}} .small{{font-size:12px}}
input#q{{padding:8px;width:340px;margin:12px 0;border:1px solid #ccc;border-radius:6px}}
table{{border-collapse:collapse;width:100%}} th,td{{border-bottom:1px solid #eee;padding:8px;vertical-align:top;font-size:14px}}
th{{background:#275df5;color:#fff;text-align:left;position:sticky;top:0;cursor:pointer}}
tr.applied{{opacity:.4}} .score{{font-weight:bold;color:#275df5}} .ok{{color:#16803c}}
.desc{{font-size:12px;color:#555;margin-top:4px;max-width:520px}}
.badge{{background:#eef2ff;padding:2px 8px;border-radius:10px;font-size:12px;white-space:nowrap}}
.ext{{background:#fff4e5;color:#a35a00;text-decoration:none}}
</style></head><body>
<h1>Naukri Lelo</h1>
<div class="muted">{e(summary)}</div>
<div class="muted small">Tick the box to grey out a row here, and record it permanently with
<code>python main.py mark applied &lt;Job ID&gt;</code> so it never shows again.</div>
<input id="q" placeholder="Filter this list (title, company, skill...)">
<table id="t"><thead><tr><th>Score %</th><th>Job</th><th>Exp</th><th>Salary</th><th>Location</th>
<th>Posted</th><th>Apply on</th><th>Skills (matched / listed)</th><th>Job ID</th><th>Done</th></tr></thead>
<tbody>
{body}
</tbody></table>
<script>
const KEY = "naukri-lelo-done";
const done = new Set(JSON.parse(localStorage.getItem(KEY) || "[]"));
document.querySelectorAll("tbody tr[data-id]").forEach(tr => {{
  const cb = tr.querySelector(".done"), id = tr.dataset.id;
  cb.checked = done.has(id); tr.classList.toggle("applied", cb.checked);
  cb.addEventListener("change", () => {{
    cb.checked ? done.add(id) : done.delete(id); tr.classList.toggle("applied", cb.checked);
    localStorage.setItem(KEY, JSON.stringify([...done]));
  }});
}});
document.getElementById("q").addEventListener("input", ev => {{
  const q = ev.target.value.toLowerCase();
  document.querySelectorAll("tbody tr").forEach(tr => tr.style.display = tr.textContent.toLowerCase().includes(q) ? "" : "none");
}});
document.querySelectorAll("th").forEach((th, i) => th.addEventListener("click", () => {{
  const tb = document.querySelector("tbody"), rows = [...tb.querySelectorAll("tr[data-id]")];
  const asc = th.dataset.asc = th.dataset.asc === "1" ? "0" : "1";
  rows.sort((a, b) => {{
    const x = a.children[i].innerText, y = b.children[i].innerText, nx = parseFloat(x), ny = parseFloat(y);
    const c = (!isNaN(nx) && !isNaN(ny)) ? nx - ny : x.localeCompare(y);
    return asc === "1" ? c : -c;
  }}).forEach(r => tb.appendChild(r));
}}));
</script>
</body></html>"""
    path.write_text(page, encoding="utf-8")
    return path


def write_reports(jobs: Sequence[Job], output_dir: Path, summary: str) -> List[Path]:
    """Write output/<YYYY-MM-DD>/jobs_<HHMM>.html and .xlsx (or .csv), and refresh output/latest.html."""
    now = datetime.now()
    day_dir = output_dir / now.strftime("%Y-%m-%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    stem = f"jobs_{now:%H%M}"
    if (day_dir / f"{stem}.html").exists():
        stem = f"jobs_{now:%H%M%S}"
    html_path = write_html(jobs, day_dir / f"{stem}.html", summary)
    shutil.copyfile(html_path, output_dir / LATEST_HTML)
    xlsx = write_excel(jobs, day_dir / f"{stem}.xlsx")
    return [html_path, xlsx if xlsx else write_csv(jobs, day_dir / f"{stem}.csv")]
