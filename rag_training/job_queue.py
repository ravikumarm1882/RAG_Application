"""Short transactional claims, one active job per owner, fenced progress and bounded retries."""
from contextlib import contextmanager
from contextlib import closing
import json
import os
from pathlib import Path
import random
import sqlite3
import time
from uuid import uuid4

from fastapi import HTTPException


def setting(name, default, low, high):
    value = os.getenv("DOCGEMS_" + name, str(default))
    if not value.isdecimal() or not low <= int(value) <= high:
        raise ValueError("Invalid DOCGEMS_" + name)
    return int(value)


def public(row):
    data = json.loads(row["report"])
    state = row["state"]
    return dict(data, id=row["id"], state=state, attempts=row["attempts"], priority=row["priority"],
                created=row["created"], updated=row["updated"], due=row["due"])


class Queue:
    def __init__(self, accounts=None, path=None):
        self.accounts = accounts
        self.limit = setting("JOB_ATTEMPTS", 4, 1, 12)
        self.capacity = setting("QUEUE_CAPACITY", 32, 1, 500)
        self.table = "docgems.document_jobs" if accounts else "document_jobs"
        if not accounts:
            self.path = Path(path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as db:
                db.executescript("""CREATE TABLE IF NOT EXISTS document_jobs (
                    id TEXT PRIMARY KEY, owner TEXT, workspace TEXT, actor TEXT, state TEXT,
                    created REAL, due REAL, updated REAL, priority INTEGER DEFAULT 0,
                    attempts INTEGER DEFAULT 0, token TEXT DEFAULT '', report TEXT DEFAULT '{}');
                    CREATE INDEX IF NOT EXISTS ready ON document_jobs(state,due);
                    CREATE UNIQUE INDEX IF NOT EXISTS exclusive_job ON document_jobs(owner)
                    WHERE state='running';""")

    @contextmanager
    def transaction(self, write=False):
        if self.accounts:
            with self.accounts.connection() as db:
                # Only serialize short queue mutations. No database lock spans indexing.
                if write:
                    db.execute("SELECT pg_advisory_xact_lock(173716)")
                yield lambda sql, args=(): db.execute(sql.replace("jobs_table", self.table).replace("?", "%s"), args)
        else:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    if write:
                        db.execute("BEGIN IMMEDIATE")
                    yield lambda sql, args=(): db.execute(sql.replace("jobs_table", self.table), args)
            finally:
                db.close()

    def push(self, job, owner, workspace, actor):
        now = time.time()
        with self.transaction(True) as execute:
            total = execute("SELECT count(*) AS n FROM jobs_table WHERE owner=? AND state IN ('queued','retry','running','dead')",
                            (owner,)).fetchone()["n"]
            if total >= self.capacity:
                raise HTTPException(429, "Queue full. Finish or discard pending jobs.")
            execute("""INSERT INTO jobs_table(id,owner,workspace,actor,state,created,due,updated,report)
                       VALUES (?,?,?,?,'queued',?,?,?,?)""",
                    (job, owner, workspace, actor, now, now, now, json.dumps(dict(phase="Queued", percent=0))))

    def claim(self):
        now = time.time()
        with self.transaction(True) as execute:
            execute("""UPDATE jobs_table SET state='retry', token='', due=?, report=?
                    WHERE state='running' AND updated<?""",
                    (now, json.dumps(dict(phase="Recovering interrupted job", percent=0)), now - 120))
            execute("""UPDATE jobs_table SET state='dead',report=?,updated=? WHERE state='retry' AND attempts>=?""",
                    (json.dumps(dict(detail="Worker interrupted repeatedly.", percent=0)), now, self.limit))
            row = execute("""SELECT * FROM jobs_table j WHERE state IN ('queued','retry') AND due<=?
                AND NOT EXISTS(SELECT 1 FROM jobs_table r WHERE r.owner=j.owner AND r.state='running')
                ORDER BY COALESCE((SELECT max(f.updated) FROM jobs_table f WHERE f.owner=j.owner AND f.attempts>0),0),
                priority DESC, created,id LIMIT 1""", (now,)).fetchone()
            if not row:
                return None
            token = uuid4().hex
            execute("""UPDATE jobs_table SET state='running', attempts=attempts+1,token=?,updated=?,report=?
                    WHERE id=?""", (token, now, json.dumps(dict(phase="Preparing index", percent=0)), row["id"]))
            return dict(row, attempts=row["attempts"]+1, token=token)

    def update(self, row, state="running", delay=0, **data):
        now = time.time()
        with self.transaction() as execute:
            values = [now, state, now + delay]
            sql = "UPDATE jobs_table SET updated=?,state=?,due=?"
            if data:
                sql += ", report=?"
                values.append(json.dumps(data))
            return execute(sql + " WHERE id=? AND token=? AND state='running'",
                           (*values, row["id"], row["token"])).rowcount == 1

    def failure(self, row, retryable, code):
        if retryable and row["attempts"] < self.limit:
            delay = min(900, 5 * 2 ** (row["attempts"]-1) * random.uniform(.8, 1.2))
            return self.update(row, "retry", delay, phase="Waiting to retry", percent=0, code=code)
        return self.update(row, "dead", detail="Processing stopped. Review files and permissions before retrying.",
                           percent=0, code=code)

    def history(self, owner=None, workspace=None, job=None):
        with self.transaction() as execute:
            where, args = [], []
            for field, value in (("owner", owner), ("workspace", workspace), ("id", job)):
                if value is not None:
                    where.append(field + "=?")
                    args.append(value)
            clause = " WHERE " + " AND ".join(where) if where else ""
            rows = execute("SELECT * FROM jobs_table" + clause + " ORDER BY created DESC LIMIT 100", args)
            return [public(row) for row in rows.fetchall()]

    def change(self, job, action, owner=None, workspace=None):
        with self.transaction(True) as execute:
            row = execute("SELECT * FROM jobs_table WHERE id=?", (job,)).fetchone()
            if not row or (owner is not None and (row["owner"], row["workspace"]) != (owner, workspace)):
                raise HTTPException(404, "Job unavailable.")
            if action == "retry" and row["state"] == "dead":
                execute("UPDATE jobs_table SET state='queued',due=?,attempts=0,report=? WHERE id=?",
                        (time.time(), json.dumps(dict(phase="Queued", percent=0)), job))
            elif action == "prioritize" and row["state"] in ("queued", "retry"):
                execute("UPDATE jobs_table SET priority=1 WHERE id=?", (job,))
            elif action == "cancel" and row["state"] in ("queued", "retry", "dead"):
                execute("UPDATE jobs_table SET state='cancelled',updated=?,report=? WHERE id=?",
                        (time.time(), json.dumps(dict(detail="Cancelled", percent=0)), job))
            else:
                raise HTTPException(409, "Job already started or action unavailable.")
            return dict(row)

    def prune(self):
        with self.transaction(True) as execute:
            execute("DELETE FROM jobs_table WHERE state IN ('cancelled','complete') AND updated<?",
                    (time.time()-30*86400,))
