import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

ACTIVE_SPAN = ContextVar("sfc_active_span", default=None)


def uid():
    return uuid.uuid4().hex


def canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Database:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "sfc.sqlite3"
        with self.connect() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS memberships(project_id TEXT,user_id TEXT,role TEXT,PRIMARY KEY(project_id,user_id));
            CREATE TABLE IF NOT EXISTS objects(id TEXT PRIMARY KEY,kind TEXT,project_id TEXT,data TEXT,created REAL);
            CREATE INDEX IF NOT EXISTS objects_scope ON objects(project_id,kind);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,project_id TEXT,actor_id TEXT,plan_id TEXT,
              task_key TEXT UNIQUE,idempotency_key TEXT,payload_hash TEXT,status TEXT,attempt INTEGER DEFAULT 0,
              lease_until REAL,worker_id TEXT,created REAL,started REAL,ended REAL,result_ref TEXT,error TEXT,
              trace_id TEXT,checkpoint TEXT,kind TEXT NOT NULL DEFAULT 'analysis',dataset_id TEXT,
              UNIQUE(project_id,actor_id,idempotency_key));
            CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,project_id TEXT,actor_id TEXT,trace_id TEXT,
              span_id TEXT,parent_id TEXT,stage TEXT,event TEXT,created REAL,data TEXT);
            CREATE INDEX IF NOT EXISTS events_scope ON events(project_id,trace_id,created);
            CREATE TABLE IF NOT EXISTS costs(id TEXT PRIMARY KEY,project_id TEXT,trace_id TEXT,provider TEXT,
              input_tokens INTEGER,output_tokens INTEGER,amount REAL,status TEXT,created REAL);
            CREATE TABLE IF NOT EXISTS threads(id TEXT PRIMARY KEY,project_id TEXT,actor_id TEXT,busy_until REAL DEFAULT 0,busy_owner TEXT);
            CREATE TABLE IF NOT EXISTS idempotency_requests(project_id TEXT,actor_id TEXT,key TEXT,payload_hash TEXT,job_id TEXT,
                PRIMARY KEY(project_id,actor_id,key));
            CREATE TABLE IF NOT EXISTS agent_tasks(thread_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,
                actor_id TEXT NOT NULL,state TEXT NOT NULL,revision INTEGER NOT NULL,updated REAL NOT NULL);
            """)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA busy_timeout=10000")
        try:
            yield c
        finally:
            c.close()

    def issue_user(self, name):
        user_id, token = uid(), secrets.token_urlsafe(32)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT INTO users VALUES(?,?)", (user_id, name))
            c.execute(
                "INSERT INTO tokens(hash,user_id) VALUES(?,?)",
                (hashlib.sha256(token.encode()).hexdigest(), user_id),
            )
            c.commit()
        return {"user_id": user_id, "token": token}

    def authenticate(self, token):
        with self.connect() as c:
            row = c.execute(
                "SELECT user_id FROM tokens WHERE hash=? AND active=1",
                (hashlib.sha256(token.encode()).hexdigest(),),
            ).fetchone()
        return row["user_id"] if row else None

    def role(self, project_id, user_id):
        with self.connect() as c:
            row = c.execute(
                "SELECT role FROM memberships WHERE project_id=? AND user_id=?",
                (project_id, user_id),
            ).fetchone()
        return row["role"] if row else None

    def put(self, kind, project_id, data, object_id=None, connection=None):
        object_id = object_id or uid()
        value = dict(data, id=object_id, project_id=project_id)
        args = (object_id, kind, project_id, canonical(value), time.time())
        sql = "INSERT INTO objects VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data"
        if connection:
            connection.execute(sql, args)
        else:
            with self.connect() as c:
                c.execute(sql, args)
        return value

    def get(self, kind, object_id, project_id):
        with self.connect() as c:
            row = c.execute(
                "SELECT data FROM objects WHERE id=? AND kind=? AND project_id=?",
                (object_id, kind, project_id),
            ).fetchone()
        return json.loads(row["data"]) if row else None

    def list(self, kind, project_id):
        with self.connect() as c:
            rows = c.execute(
                "SELECT data FROM objects WHERE kind=? AND project_id=? ORDER BY created,id",
                (kind, project_id),
            ).fetchall()
        return [json.loads(r["data"]) for r in rows]

    def event(self, ctx, stage, event, details=None, span_id=None, parent_id=None):
        # Durable local audit. Failure is propagated, never silently discarded.
        span_id = span_id or uid()[:16]
        details = dict(details or {})
        if getattr(ctx, "session_id", None):
            details.setdefault("analysis_session_id", ctx.session_id)
        if stage == "api.request":
            parent_id = None
        elif parent_id is None:
            parent_id = (
                ACTIVE_SPAN.get()
                or getattr(ctx, "parent_span_id", None)
                or ctx.trace_id[:16]
            )
        if parent_id == span_id:
            parent_id = ctx.trace_id[:16] if span_id != ctx.trace_id[:16] else None
        with self.connect() as c:
            c.execute(
                "INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    uid(),
                    ctx.project_id,
                    ctx.user_id,
                    ctx.trace_id,
                    span_id,
                    parent_id,
                    stage,
                    event,
                    time.time(),
                    canonical(details),
                ),
            )
        return span_id

    def events(self, project_id, trace_id=None):
        with self.connect() as c:
            rows = c.execute(
                "SELECT * FROM events WHERE project_id=?"
                + (" AND trace_id=?" if trace_id else "")
                + " ORDER BY created,id",
                (project_id, trace_id) if trace_id else (project_id,),
            ).fetchall()
        return [dict(r, data=json.loads(r["data"])) for r in rows]
