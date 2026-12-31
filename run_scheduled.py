"""Entry point for the Windows scheduled task.

Run with pythonw.exe (no console window). Output goes to logs/, the newest report is copied to
output/latest.html, and a Windows notification is shown when new jobs are found.
"""

import contextlib
import io
import re
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
MAX_LOG_BYTES = 1_000_000

sys.path.insert(0, str(ROOT))


def notify(title: str, message: str, open_path: Path = None, silent: bool = False) -> None:
    """Show a Windows toast. Failures are ignored: notifications are a convenience only."""
    def esc(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                .replace('"', "&quot;").replace("'", "''"))
    launch = f' activationType="protocol" launch="{esc(open_path.resolve().as_uri())}"' if open_path else ""
    xml = (f'<toast{launch}><visual><binding template="ToastGeneric">'
           f"<text>{esc(title)}</text><text>{esc(message)}</text></binding></visual>"
           + ('<audio silent="true"/>' if silent else "") + "</toast>")
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType=WindowsRuntime] | Out-Null;"
        f"$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml('{xml}');"
        "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app)"
        ".Show([Windows.UI.Notifications.ToastNotification]::new($x))"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def main() -> int:
    LOG_DIR.mkdir(exist_ok=True)
    log_path = LOG_DIR / "scheduled.log"
    if log_path.exists() and log_path.stat().st_size > MAX_LOG_BYTES:
        log_path.replace(LOG_DIR / "scheduled.old.log")

    # Log the start right away, so a run that is interrupted (sleep, time limit) still leaves a trace.
    started = datetime.now()
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(f"\n----- {started:%Y-%m-%d %H:%M:%S}  run started\n")

    buf = io.StringIO()
    code = 1
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            import main as cli
            code = cli.main(["search"])
        except BaseException:
            traceback.print_exc()
    output = buf.getvalue()
    took = int((datetime.now() - started).total_seconds())

    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(f"===== {datetime.now():%Y-%m-%d %H:%M:%S}  exit={code}  took={took}s =====\n{output}")

    reports = re.findall(r"^\s+(.+\.html)\s*$", output, flags=re.M)
    m = re.search(r"^(\d+) job\(s\) to review", output, flags=re.M)
    new_jobs = int(m.group(1)) if m else 0

    if reports and new_jobs > 0:
        # Reports live in <output_dir>/<date>/; latest.html sits in <output_dir>.
        latest = Path(reports[-1]).parents[1] / "latest.html"
        if not latest.exists():
            latest = Path(reports[-1])
        notify("Naukri Lelo", f"{new_jobs} new job(s) found. Click to open the list.", latest)
    elif code == 0 and m:
        checked = re.search(r"fetched (\d+) unique", output)
        detail = f" ({checked.group(1)} jobs checked)" if checked else ""
        latest = ROOT / "output" / "latest.html"
        notify("Naukri Lelo", f"No new jobs this time{detail}.", latest if latest.exists() else None, silent=True)
    elif code != 0:
        reason = "Naukri blocked the search for now" if "denied access" in output else "Search failed"
        notify("Naukri Lelo", f"{reason}. See logs\\scheduled.log", log_path)
    return code


if __name__ == "__main__":
    sys.exit(main())
