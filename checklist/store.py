"""Save runs in an SQLite database and read them back, in plain SQL with the standard library's sqlite3.

Three tables
  notices  one row per PDF file. A file is told apart by the SHA-256 hash of its bytes,
           so the same file uploaded under another name is still the same notice.
  runs     one row per run of the pipeline on a notice. A notice can have many runs:
           the model's answer differs from run to run, and every run is kept.
  items    one row per checklist row of a run.

  notices 1 ─── n runs 1 ─── n items
"""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from .pipeline import Result
from .verify import STATUS_LABELS

# IF NOT EXISTS: the script runs every time the database is opened and changes nothing once the tables are there.
# REFERENCES: a run must belong to a notice that exists, and an item to a run that exists.
# "when" is in quotes because WHEN is a word of SQL itself (CASE WHEN ...).
SCHEMA = """
CREATE TABLE IF NOT EXISTS notices (
    id          INTEGER PRIMARY KEY,
    sha256      TEXT    NOT NULL UNIQUE,
    file_name   TEXT    NOT NULL,          -- the name the file had when it was first uploaded
    size_bytes  INTEGER NOT NULL,
    created_at  TEXT    NOT NULL           -- Korea time, 'YYYY-MM-DD HH:MM'
);

CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY,
    notice_id     INTEGER NOT NULL REFERENCES notices (id),
    source_name   TEXT    NOT NULL,        -- the file name of this upload
    program_name  TEXT    NOT NULL,
    organization  TEXT    NOT NULL,
    model         TEXT    NOT NULL,
    seconds       REAL    NOT NULL,
    pages         INTEGER NOT NULL,
    chars         INTEGER NOT NULL,
    created_at    TEXT    NOT NULL,
    skipped       TEXT    NOT NULL         -- JSON list: one note per model that was tried before `model`
);

CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs (id),
    position    INTEGER NOT NULL,          -- place of the row in the checklist, counting from 1
    category    TEXT    NOT NULL,
    item        TEXT    NOT NULL,
    evidence    TEXT    NOT NULL,
    page        INTEGER NOT NULL,
    model_page  INTEGER NOT NULL,
    "when"      TEXT    NOT NULL,
    required    TEXT    NOT NULL,
    date        TEXT    NOT NULL,
    time        TEXT    NOT NULL,
    status      TEXT    NOT NULL,
    score       REAL    NOT NULL,
    verified    INTEGER NOT NULL CHECK (verified IN (0, 1))  -- 1 if the source check passed (Row.verified)
);

-- SQLite does not index a REFERENCES column by itself; these make "the runs of a notice" and
-- "the items of a run" a lookup instead of a scan of the whole table.
CREATE INDEX IF NOT EXISTS runs_notice_id ON runs (notice_id);
CREATE INDEX IF NOT EXISTS items_run_id ON items (run_id);
"""

# One line per run, with its row counts. The counts are not stored: they are counted from `items` each time.
# LEFT JOIN: a run without rows is still listed, as one line whose item columns are empty (NULL);
# a plain JOIN would drop it. For that line COUNT(items.id) is 0, but SUM gives NULL, not 0: COALESCE makes it 0.
RUN_SELECT = """
SELECT runs.id, runs.notice_id, notices.sha256, runs.source_name, runs.program_name, runs.organization,
       runs.model, runs.seconds, runs.pages, runs.chars, runs.created_at, runs.skipped,
       COUNT(items.id) AS items,
       COALESCE(SUM(items.verified), 0) AS verified,
       COUNT(items.id) - COALESCE(SUM(items.verified), 0) AS needs_review
FROM runs
JOIN notices ON notices.id = runs.notice_id
LEFT JOIN items ON items.run_id = runs.id
"""


@contextmanager
def open_db(path: str | Path):
    """Open the database file for one `with` block and close it at the end.

    The file and its tables are created on first use. A connection belongs to the thread that opened it,
    so each request of the API server opens its own. With SQLite that is cheap: it opens a local file,
    it does not log in to a database server.
    """
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.row_factory = sqlite3.Row  # a result row can then be read by column name: record["model"]
        connection.execute("PRAGMA foreign_keys = ON")  # SQLite enforces REFERENCES only if each connection asks
        connection.executescript(SCHEMA)
        yield connection
    finally:
        connection.close()


def save_run(connection: sqlite3.Connection, result: Result, pdf_bytes: bytes) -> int:
    """Save one run with its rows and return the id of the run. Either all of it is saved or none of it."""
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    with connection:  # one transaction: committed when the block ends, rolled back if anything in it fails
        # Every value goes in through a ? placeholder, never by building the SQL text: no SQL injection.
        connection.execute(
            "INSERT INTO notices (sha256, file_name, size_bytes, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (sha256) DO NOTHING",  # a file that is already there keeps its row
            [sha256, result.source_name, len(pdf_bytes), result.created_at],
        )
        notice_id = connection.execute("SELECT id FROM notices WHERE sha256 = ?", [sha256]).fetchone()["id"]
        cursor = connection.execute(
            "INSERT INTO runs (notice_id, source_name, program_name, organization, model, seconds, pages, chars,"
            " created_at, skipped) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [notice_id, result.source_name, result.program_name, result.organization, result.model, result.seconds,
             result.pages, result.chars, result.created_at, json.dumps(result.skipped, ensure_ascii=False)],
        )
        run_id = cursor.lastrowid  # the id SQLite gave to the new run
        connection.executemany(
            'INSERT INTO items (run_id, position, category, item, evidence, page, model_page, "when", required,'
            " date, time, status, score, verified)"
            " VALUES (:run_id, :position, :category, :item, :evidence, :page, :model_page, :when, :required,"
            " :date, :time, :status, :score, :verified)",
            [
                {**asdict(row), "run_id": run_id, "position": position, "verified": row.verified}
                for position, row in enumerate(result.rows, start=1)
            ],
        )
    return run_id


def as_run(record: sqlite3.Row) -> dict:
    saved = dict(record)
    saved["skipped"] = json.loads(saved["skipped"])
    return saved


def as_row(record: sqlite3.Row) -> dict:
    row = dict(record)
    row["status_label"] = STATUS_LABELS.get(row["status"], row["status"])  # as in Result.to_dict
    return row


def list_runs(connection: sqlite3.Connection, limit: int = 20, offset: int = 0) -> list[dict]:
    """Saved runs without their rows, newest first. `offset` runs are skipped, then at most `limit` are returned."""
    records = connection.execute(
        RUN_SELECT + "GROUP BY runs.id ORDER BY runs.id DESC LIMIT ? OFFSET ?", [limit, offset]
    ).fetchall()
    return [as_run(record) for record in records]


def get_run(connection: sqlite3.Connection, run_id: int) -> dict | None:
    """One run with its rows in checklist order: the fields of result.json plus the ids and the counts.

    None if there is no run with this id.
    """
    # GROUP BY matters here too: without it, a query with COUNT returns one row (of NULLs) even when no run matches.
    record = connection.execute(RUN_SELECT + "WHERE runs.id = ? GROUP BY runs.id", [run_id]).fetchone()
    if record is None:
        return None
    rows = connection.execute(
        'SELECT category, item, evidence, page, model_page, "when", required, date, time, status, score'
        " FROM items WHERE run_id = ? ORDER BY position",
        [run_id],
    ).fetchall()
    return {**as_run(record), "rows": [as_row(row) for row in rows]}
