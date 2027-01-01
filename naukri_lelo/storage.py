"""SQLite tracking of jobs already seen / applied / ignored."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple

from .jobs import Job

STATUSES = ("new", "applied", "ignored")


class JobStore:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                status TEXT NOT NULL DEFAULT 'new',
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                status_changed TEXT,
                data TEXT NOT NULL
            )"""
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "JobStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def statuses(self, job_ids: Iterable[str]) -> Dict[str, str]:
        ids = list(job_ids)
        result: Dict[str, str] = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i : i + 500]
            marks = ",".join("?" * len(chunk))
            for job_id, status in self.conn.execute(
                f"SELECT job_id, status FROM jobs WHERE job_id IN ({marks})", chunk
            ):
                result[job_id] = status
        return result

    def upsert(self, jobs: Iterable[Job]) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.executemany(
            """INSERT INTO jobs (job_id, status, first_seen, last_seen, data)
               VALUES (?, 'new', ?, ?, ?)
               ON CONFLICT(job_id) DO UPDATE SET last_seen = excluded.last_seen, data = excluded.data""",
            [(j.job_id, now, now, json.dumps(j.to_dict())) for j in jobs],
        )
        self.conn.commit()

    def set_status(self, job_ids: Iterable[str], status: str) -> Tuple[List[str], List[str]]:
        """Return (updated ids, unknown ids)."""
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        now = datetime.now().isoformat(timespec="seconds")
        updated, missing = [], []
        for job_id in job_ids:
            cur = self.conn.execute(
                "UPDATE jobs SET status = ?, status_changed = ? WHERE job_id = ?", (status, now, job_id)
            )
            (updated if cur.rowcount else missing).append(job_id)
        self.conn.commit()
        return updated, missing

    def sync_statuses(self, statuses: Dict[str, str]) -> int:
        """Apply {job_id: status} for known jobs whose status differs. Returns how many changed."""
        now = datetime.now().isoformat(timespec="seconds")
        changed = 0
        for job_id, status in statuses.items():
            if status not in STATUSES:
                continue
            cur = self.conn.execute(
                "UPDATE jobs SET status = ?, status_changed = ? WHERE job_id = ? AND status != ?",
                (status, now, job_id, status),
            )
            changed += cur.rowcount
        self.conn.commit()
        return changed

    def list_jobs(self, status: str) -> List[Tuple[Job, str, str]]:
        rows = self.conn.execute(
            "SELECT data, first_seen, COALESCE(status_changed, '') FROM jobs WHERE status = ? "
            "ORDER BY COALESCE(status_changed, first_seen) DESC",
            (status,),
        ).fetchall()
        return [(Job.from_dict(json.loads(d)), first, changed) for d, first, changed in rows]

    def known_ids(self) -> Set[str]:
        return {row[0] for row in self.conn.execute("SELECT job_id FROM jobs")}
