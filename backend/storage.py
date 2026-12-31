"""One local SQLite database. Each request owns its connection."""

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3

from .models import Sentinel


@contextmanager
def connection(path: Path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with connection(path) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            raise RuntimeError("Unsupported database schema")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY,
                project TEXT NOT NULL,
                kind TEXT NOT NULL,
                outcome TEXT NOT NULL,
                imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                digest TEXT NOT NULL,
                summary TEXT NOT NULL,
                UNIQUE (project, digest)
            );
            CREATE INDEX IF NOT EXISTS history ON runs(project, id DESC);
            PRAGMA user_version = 1;
        """)


def unpack(row):
    return {**dict(row), "summary": json.loads(row["summary"])}


def save(db, project, original, report):
    # The digest distinguishes separate runs even if their retained metrics match.
    canonical = json.dumps(original, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    kind = "sast" if isinstance(report, Sentinel) else "dast"
    cursor = db.execute("""
        INSERT INTO runs(project, kind, outcome, digest, summary) VALUES (?,?,?,?,?)
        ON CONFLICT(project, digest) DO NOTHING
    """, (project, kind, report.outcome(), digest, report.model_dump_json(exclude_none=True)))
    created = cursor.rowcount == 1
    if not created:
        # Reimporting a v0.2 report restores the newly supported metrics in place.
        db.execute("UPDATE runs SET summary=? WHERE project=? AND digest=?",
                   (report.model_dump_json(exclude_none=True), project, digest))
    row = db.execute("SELECT * FROM runs WHERE project=? AND digest=?", (project, digest)).fetchone()
    return unpack(row), created


def history(db, project, kind, outcome, limit, offset, before_id=None):
    filters, args = [], []
    for field, value in (("project", project), ("kind", kind), ("outcome", outcome)):
        if value is not None:
            filters.append(field + "=?")
            args.append(value)
    if before_id is not None:
        filters.append("id < ?")
        args.append(before_id)
    where = " WHERE " + " AND ".join(filters) if filters else ""
    db.execute("BEGIN")
    total = db.execute("SELECT count(*) FROM runs" + where, args).fetchone()[0]
    rows = db.execute("SELECT * FROM runs" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
                      [*args, limit, offset])
    return {"total": total, "items": [unpack(row) for row in rows]}
