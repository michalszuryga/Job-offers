import base64
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Job, canonical_job_url


# Mirrored by web/src/lib/types.ts STATUSES and the allow-list in db/web_access.sql.
# DISMISSED ("Not for me") is set from the web app's triage action.
DEFAULT_STATUSES = ["TO_REVIEW", "REVIEW", "INTERESTED", "CV_GENERATED", "READY_TO_APPLY", "APPLIED", "INTERVIEW", "REJECTED", "WITHDRAWN", "DISMISSED"]
# An application went out, whatever came of it (web: wasSent). The date alone doesn't say so: an
# "Applied" that was taken back keeps it.
SENT_STATUSES = ("APPLIED", "INTERVIEW", "REJECTED", "WITHDRAWN")

# All timestamp columns are plain TEXT (matches how SQLite already stores
# job.published_at.isoformat() etc.). SQLite's CURRENT_TIMESTAMP already
# yields a text string, but Postgres's is a real `timestamp with time zone`
# value — assigning it straight into a text column raises "DatatypeMismatch".
# Casting makes the exact same SQL text work correctly on both backends.
_NOW = "CAST(CURRENT_TIMESTAMP AS TEXT)"

# All queries in this file are written once, using SQLite's "?" placeholder
# style; _q() swaps them for Postgres's "%s" when talking to a real Postgres
# server. The two dialects otherwise agree closely enough (TEXT/REAL/INTEGER
# column types, DEFAULT CURRENT_TIMESTAMP, ON CONFLICT ... DO UPDATE SET with
# EXCLUDED) that no separate schema is needed.


class JobStore:
    def __init__(self, path="jobs.db", database_url=None):
        # No DATABASE_URL configured (local dev, tests) -> plain SQLite file,
        # zero setup, no network. Configured (via env var, or app.py bridging
        # st.secrets into the environment) -> shared, persistent Postgres,
        # e.g. so the same data shows up whether you're on your laptop or
        # opening the Streamlit Cloud app from your phone.
        self.database_url = database_url or os.environ.get("DATABASE_URL")
        self.backend = "postgres" if self.database_url else "sqlite"
        self.path = str(Path(path)) if self.backend == "sqlite" else None
        self.init()

    def _connect(self):
        if self.backend == "postgres":
            import psycopg2

            dsn = self.database_url
            if "sslmode=" not in dsn:
                dsn = f"{dsn}{'&' if '?' in dsn else '?'}sslmode=require"
            return psycopg2.connect(dsn, connect_timeout=10)
        return sqlite3.connect(self.path)

    def _q(self, sql):
        return sql.replace("?", "%s") if self.backend == "postgres" else sql

    def _exec(self, conn, sql, params=()):
        """Execute a write/lookup query, returning a cursor either way (sqlite3's
        conn.execute() shorthand doesn't exist on psycopg2 connections)."""
        sql = self._q(sql)
        if self.backend == "postgres":
            cur = conn.cursor()
            cur.execute(sql, params)
            return cur
        return conn.execute(sql, params)

    def _query_dicts(self, conn, sql, params=()):
        sql = self._q(sql)
        if self.backend == "postgres":
            from psycopg2.extras import RealDictCursor

            cur = conn.cursor(cursor_factory=RealDictCursor)
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def _existing_columns(self, conn):
        if self.backend == "postgres":
            cur = conn.cursor()
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'jobs'")
            return {row[0] for row in cur.fetchall()}
        return {row[1] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}

    def init(self):
        with self._connect() as conn:
            self._exec(
                conn,
                """CREATE TABLE IF NOT EXISTS jobs (
                    external_id TEXT PRIMARY KEY, title TEXT, company TEXT, url TEXT, source TEXT,
                    description TEXT, location TEXT, remote INTEGER, contract TEXT, salary_min REAL,
                    salary_max REAL, salary_currency TEXT, salary_period TEXT DEFAULT '', seniority TEXT, published_at TEXT,
                    score REAL, recency_score REAL DEFAULT 0, matched_keywords TEXT, penalties TEXT,
                    application_status TEXT DEFAULT 'TO_REVIEW', ai_analysis TEXT, tailored_cv_path TEXT,
                    first_seen_at TEXT DEFAULT ({now}), last_seen_at TEXT DEFAULT ({now}),
                    analyzed_at TEXT
                )""".format(now=_NOW),
            )
            # Lightweight migration for an existing V1 database.
            existing = self._existing_columns(conn)
            migrations = {
                "recency_score": "REAL DEFAULT 0",
                "application_status": "TEXT DEFAULT 'TO_REVIEW'",
                "ai_analysis": "TEXT",
                "tailored_cv_path": "TEXT",
                "last_seen_at": "TEXT",
                "analyzed_at": "TEXT",
                "rejected": "INTEGER DEFAULT 0",
                "reject_reason": "TEXT",
                "score_breakdown": "TEXT",
                "salary_period": "TEXT DEFAULT ''",
                "applied_rate": "TEXT DEFAULT ''",
                "notice_period": "TEXT DEFAULT ''",
                "applied_at": "TEXT",
                "remote_hint": "TEXT DEFAULT ''",
                # Why an offer may be a waste of time (blockers.find_blockers), as JSON [[what, phrase]].
                "blockers": "TEXT DEFAULT ''",
                # The verdict in short, as JSON: what a list needs without the whole ai_analysis.
                "fit": "TEXT",
                # The tailored CV: '' | requested (you asked for it) | ready | failed. The file is in offer_cvs.
                "cv_state": "TEXT DEFAULT ''",
                "cv_requested_at": "TEXT",
            }
            for column, definition in migrations.items():
                if column not in existing:
                    self._exec(conn, f"ALTER TABLE jobs ADD COLUMN {column} {definition}")
            self._exec(conn, f"UPDATE jobs SET last_seen_at={_NOW} WHERE last_seen_at IS NULL")
            # "NEW" used to mean "not triaged yet"; it now reads as "new in the
            # last fetch" in the UI, so the untouched state was renamed.
            self._exec(conn, "UPDATE jobs SET application_status='TO_REVIEW' "
                             "WHERE application_status='NEW' OR application_status IS NULL")
            self._exec(conn, "CREATE TABLE IF NOT EXISTS meta (meta_key TEXT PRIMARY KEY, meta_value TEXT)")
            self._exec(conn, "CREATE TABLE IF NOT EXISTS fetch_runs ("
                             "started_at TEXT PRIMARY KEY, finished_at TEXT, trigger TEXT, results TEXT)")
            # Companies' ATS boards found by discover-ats: pending until you approve or skip
            # them (Monday e-mail → web app → rpc decide_ats_company, db/web_access.sql).
            self._exec(conn, "CREATE TABLE IF NOT EXISTS ats_companies ("
                             "ats TEXT NOT NULL, slug TEXT NOT NULL, name TEXT, status TEXT DEFAULT 'pending', "
                             "jobs INTEGER DEFAULT 0, qa_jobs INTEGER DEFAULT 0, board_name TEXT DEFAULT '', "
                             f"found_at TEXT DEFAULT ({_NOW}), decided_at TEXT, PRIMARY KEY (ats, slug))")
            # Why you skipped an offer (the e-mail's one-tap reasons). A copy of the offer's basics,
            # because skipped offers expire from jobs. Access rules: db/web_access.sql.
            self._exec(conn, "CREATE TABLE IF NOT EXISTS offer_skips ("
                             "external_id TEXT PRIMARY KEY, reason TEXT NOT NULL, title TEXT, company TEXT, "
                             f"source TEXT, score REAL, decided_at TEXT DEFAULT ({_NOW}))")
            self._create_private_table(conn, "offer_cvs", "external_id TEXT PRIMARY KEY, file_name TEXT, "
                                                          f"pdf_base64 TEXT, notes TEXT, created_at TEXT DEFAULT ({_NOW})")
            # Company names already looked up, so each is probed once.
            self._exec(conn, "CREATE TABLE IF NOT EXISTS ats_probes ("
                             f"company_key TEXT PRIMARY KEY, probed_at TEXT DEFAULT ({_NOW}))")

    def _create_private_table(self, conn, name, columns):
        """Supabase lets every API role read and write a new public table until row level security
        is on, and the web app's key is public. So the two happen in one transaction."""
        if self.backend == "postgres":
            if self._exec(conn, "SELECT to_regclass(?)", (f"public.{name}",)).fetchone()[0]:
                return
        self._exec(conn, f"CREATE TABLE IF NOT EXISTS {name} ({columns})")
        if self.backend == "postgres":
            self._exec(conn, f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")

    def offer_skips(self):
        with self._connect() as conn:
            return self._query_dicts(conn, "SELECT * FROM offer_skips")

    def approved_ats(self, ats):
        with self._connect() as conn:
            rows = self._query_dicts(conn, "SELECT slug, name FROM ats_companies WHERE ats=? AND status='approved'", (ats,))
        return [{"slug": r["slug"], "name": r["name"] or r["slug"]} for r in rows]

    def ats_companies(self, status=None):
        sql = "SELECT * FROM ats_companies" + (" WHERE status=?" if status else "") + " ORDER BY qa_jobs DESC, jobs DESC"
        with self._connect() as conn:
            return self._query_dicts(conn, sql, (status,) if status else ())

    def add_ats_candidate(self, ats, slug, name, jobs, qa_jobs, board_name=""):
        """A new candidate only: a company already approved or skipped keeps its decision."""
        with self._connect() as conn:
            self._exec(conn, "INSERT INTO ats_companies (ats, slug, name, jobs, qa_jobs, board_name) "
                             "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(ats, slug) DO NOTHING",
                       (ats, slug, name, jobs, qa_jobs, board_name))

    def decide_ats(self, ats, slug, approve):
        """False when there is no such candidate."""
        with self._connect() as conn:
            return self._exec(conn, f"UPDATE ats_companies SET status=?, decided_at={_NOW} WHERE ats=? AND slug=?",
                              ("approved" if approve else "skipped", ats, slug)).rowcount > 0

    def unprobed_companies(self, days=90, limit=40):
        """Company names from recent offers (rejected ones too: they still hire testers)
        that discover-ats hasn't looked up yet, most frequent first."""
        with self._connect() as conn:
            rows = self._query_dicts(
                conn,
                "SELECT company, COUNT(*) AS n FROM jobs WHERE company IS NOT NULL AND company <> '' "
                f"AND first_seen_at >= {self._ago(days, 'days')} GROUP BY company ORDER BY n DESC")
            probed = {r["company_key"] for r in self._query_dicts(conn, "SELECT company_key FROM ats_probes")}
        from .models import _normalize_for_dedup
        seen, names = set(probed), []
        for row in rows:
            key = _normalize_for_dedup(row["company"])
            if key and key not in seen:
                seen.add(key)
                names.append((key, row["company"]))
        return names[:limit]

    def mark_probed(self, keys):
        with self._connect() as conn:
            for key in keys:
                self._exec(conn, "INSERT INTO ats_probes (company_key) VALUES (?) ON CONFLICT(company_key) DO NOTHING",
                           (key,))

    def _ago(self, amount, unit):
        """SQL expression for "now minus N units", in the same text format the
        timestamp columns are stored in, so plain string comparison works."""
        if self.backend == "postgres":
            return f"CAST(CURRENT_TIMESTAMP - INTERVAL '{int(amount)} {unit}' AS TEXT)"
        return f"datetime('now', '-{int(amount)} {unit}')"

    def record_fetch_run(self, started_at, finished_at, trigger, results):
        with self._connect() as conn:
            self._exec(
                conn,
                "INSERT INTO fetch_runs (started_at, finished_at, trigger, results) VALUES (?, ?, ?, ?)",
                (started_at, finished_at, trigger, json.dumps(results, ensure_ascii=False)),
            )

    def fetch_runs(self, days=2):
        """Fetch runs started in the last N days, newest first, results parsed."""
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._connect() as conn:
            runs = self._query_dicts(conn, "SELECT * FROM fetch_runs WHERE started_at > ? ORDER BY started_at DESC",
                                     (since,))
        for run in runs:
            run["results"] = json.loads(run["results"] or "[]")
        return runs

    def last_fetch_run(self):
        with self._connect() as conn:
            rows = self._query_dicts(conn, "SELECT * FROM fetch_runs ORDER BY started_at DESC LIMIT 1")
        if not rows:
            return None
        run = rows[0]
        run["results"] = json.loads(run["results"] or "[]")
        return run

    def new_ids_since(self, hours):
        """The ids of new_since(), without downloading the offers themselves."""
        with self._connect() as conn:
            rows = self._query_dicts(conn, "SELECT external_id FROM jobs WHERE COALESCE(rejected, 0)=0 "
                                           f"AND first_seen_at >= {self._ago(hours, 'hours')}")
        return [row["external_id"] for row in rows]

    def new_since(self, hours):
        """Visible (not hard-rejected) offers first stored within the last N hours, best first."""
        with self._connect() as conn:
            return self._query_dicts(
                conn,
                f"SELECT * FROM jobs WHERE COALESCE(rejected, 0)=0 AND first_seen_at >= {self._ago(hours, 'hours')} "
                "ORDER BY score DESC",
            )

    def visible_by_ids(self, external_ids):
        """Visible (not hard-rejected) offers among the given ids, best first —
        e.g. the last fetch's new ids, some of which a rescore may have rejected."""
        ids = sorted(set(external_ids))
        sql = "SELECT * FROM jobs WHERE COALESCE(rejected, 0)=0 AND external_id {}"
        rows = []
        with self._connect() as conn:
            if self.backend == "postgres" and ids:
                rows = self._query_dicts(conn, sql.format("= ANY(?)"), (ids,))
            else:
                for start in range(0, len(ids), 500):
                    chunk = ids[start:start + 500]
                    rows += self._query_dicts(conn, sql.format(f"IN ({','.join('?' * len(chunk))})"), chunk)
        # Sorted here, not in SQL: the two backends disagree on where NULL scores go.
        return sorted(rows, key=lambda row: row.get("score") or 0, reverse=True)

    def get_meta(self, key, default=None):
        with self._connect() as conn:
            row = self._exec(conn, "SELECT meta_value FROM meta WHERE meta_key=?", (key,)).fetchone()
        return row[0] if row else default

    def get_all_meta(self):
        with self._connect() as conn:
            return dict(self._exec(conn, "SELECT meta_key, meta_value FROM meta").fetchall())

    def set_meta(self, key, value):
        with self._connect() as conn:
            self._exec(
                conn,
                "INSERT INTO meta (meta_key, meta_value) VALUES (?, ?) "
                "ON CONFLICT(meta_key) DO UPDATE SET meta_value=excluded.meta_value",
                (key, value),
            )

    _UPSERT_COLUMNS = ("external_id,title,company,url,source,description,location,remote,contract,"
                       "salary_min,salary_max,salary_currency,salary_period,seniority,published_at,score,recency_score,"
                       "matched_keywords,penalties,application_status,first_seen_at,last_seen_at,rejected,reject_reason,score_breakdown,remote_hint,blockers")

    _CONFLICT_SET = """title=excluded.title, company=excluded.company, description=excluded.description,
                location=excluded.location, remote=excluded.remote, contract=excluded.contract,
                salary_min=excluded.salary_min, salary_max=excluded.salary_max, salary_currency=excluded.salary_currency,
                salary_period=excluded.salary_period,
                seniority=excluded.seniority, published_at=excluded.published_at, score=excluded.score,
                recency_score=excluded.recency_score, matched_keywords=excluded.matched_keywords,
                penalties=excluded.penalties, rejected=excluded.rejected,
                reject_reason=excluded.reject_reason, score_breakdown=excluded.score_breakdown,
                remote_hint=excluded.remote_hint, blockers=excluded.blockers"""

    # last_seen_at drives expiry, so only a real fetch may bump it — a rescore
    # after a config change must not make every stored offer look freshly seen.
    _UPSERT_CONFLICT_CLAUSE = f"ON CONFLICT(external_id) DO UPDATE SET {_CONFLICT_SET}, last_seen_at={_NOW}"
    _RESCORE_CONFLICT_CLAUSE = f"ON CONFLICT(external_id) DO UPDATE SET {_CONFLICT_SET}"

    # 20 values supplied per row, then the two server-side NOW() timestamps,
    # then 5 more supplied values — see _upsert_params()'s 25-item tuple.
    _UPSERT_ROW_TEMPLATE = "(" + ",".join(["?"] * 20) + f",{_NOW},{_NOW}," + ",".join(["?"] * 5) + ")"

    _UPSERT_SQL = f"INSERT INTO jobs ({_UPSERT_COLUMNS}) VALUES {_UPSERT_ROW_TEMPLATE} {_UPSERT_CONFLICT_CLAUSE}"

    @staticmethod
    def _upsert_params(job: Job):
        canonical_url = canonical_job_url(job.url)
        return (
            job.external_id, job.title, job.company, canonical_url, job.source, job.description, job.location,
            None if job.remote is None else int(job.remote), job.contract, job.salary_min, job.salary_max,
            job.salary_currency, job.salary_period, job.seniority, job.published_at.isoformat() if job.published_at else None,
            job.score, job.recency_score, json.dumps(job.matched_keywords), json.dumps(job.penalties),
            job.application_status, int(getattr(job, "rejected", False)), getattr(job, "reject_reason", ""),
            json.dumps(getattr(job, "score_breakdown", {}), ensure_ascii=False),
            getattr(job, "remote_hint", "") or "",
            json.dumps(job.blockers, ensure_ascii=False) if getattr(job, "blockers", None) else "",
        )

    def upsert(self, job: Job) -> bool:
        with self._connect() as conn:
            old = self._exec(conn, "SELECT external_id FROM jobs WHERE external_id=?", (job.external_id,)).fetchone()
            self._exec(conn, self._UPSERT_SQL, self._upsert_params(job))
        return old is None

    def upsert_many(self, jobs, touch_last_seen=True):
        """Like upsert(), but as one bulk statement instead of one round trip
        per row — critical for rescore.rescore(), which can rewrite
        hundreds of rows at once. A per-row loop (even reusing one connection)
        still pays the DB's network latency once per row; with a cross-region
        connection (e.g. Streamlit Cloud -> Supabase) that alone turned ~750
        rows into a multi-minute wait. Postgres gets a true multi-row INSERT
        via execute_values (1-2 round trips total); SQLite (no meaningful
        per-call latency) just loops with a single connection."""
        # Postgres rejects one statement touching the same row twice, and a
        # stable key order keeps two concurrent bulk writers from deadlocking.
        unique = {job.external_id: job for job in jobs}
        jobs = [unique[key] for key in sorted(unique)]
        if not jobs:
            return
        conflict = self._UPSERT_CONFLICT_CLAUSE if touch_last_seen else self._RESCORE_CONFLICT_CLAUSE
        if self.backend == "postgres":
            from psycopg2.extras import execute_values

            sql = f"INSERT INTO jobs ({self._UPSERT_COLUMNS}) VALUES %s {conflict}"
            template = self._q(self._UPSERT_ROW_TEMPLATE)
            with self._connect() as conn:
                cur = conn.cursor()
                execute_values(cur, sql, [self._upsert_params(job) for job in jobs], template=template)
        else:
            sql = f"INSERT INTO jobs ({self._UPSERT_COLUMNS}) VALUES {self._UPSERT_ROW_TEMPLATE} {conflict}"
            with self._connect() as conn:
                for job in jobs:
                    self._exec(conn, sql, self._upsert_params(job))

    def touch_seen(self, external_ids):
        """Mark offers as still listed on their board. Sources skip already-known
        offers without re-parsing them, so without this their last_seen_at
        would go stale and they would be expired while still live."""
        ids = sorted(set(external_ids))
        if not ids:
            return
        with self._connect() as conn:
            if self.backend == "postgres":
                self._exec(conn, f"UPDATE jobs SET last_seen_at={_NOW} WHERE external_id = ANY(?)", (ids,))
            else:
                for start in range(0, len(ids), 500):
                    chunk = ids[start:start + 500]
                    marks = ",".join("?" * len(chunk))
                    self._exec(conn, f"UPDATE jobs SET last_seen_at={_NOW} WHERE external_id IN ({marks})", chunk)

    # Statuses that mean nothing was done with an offer yet. The web app moves an offer
    # to REVIEW just by opening it, so "opened" still counts as untouched; DISMISSED
    # ("Not for me") is a triage verdict, so it expires the same way.
    UNTOUCHED_STATUSES = ("TO_REVIEW", "REVIEW", "DISMISSED")

    def delete_expired(self, source, older_than_days=14):
        """Drop offers of `source` not seen on its listing for N days. Only
        untouched offers go: To review, Reviewed (merely opened) or Not for me
        (DISMISSED), with no rate or notice period recorded. One you asked a CV for stays,
        unless you turned it down. Anything else you've acted on is kept, even after the
        posting disappears."""
        cutoff = self._ago(older_than_days, "days")
        statuses = ", ".join("?" * len(self.UNTOUCHED_STATUSES))
        with self._connect() as conn:
            cur = self._exec(
                conn,
                f"DELETE FROM jobs WHERE source=? AND application_status IN ({statuses}) "
                "AND COALESCE(applied_rate, '')='' AND COALESCE(notice_period, '')='' "
                "AND (cv_requested_at IS NULL OR application_status='DISMISSED') "
                f"AND last_seen_at < {cutoff}",
                (source, *self.UNTOUCHED_STATUSES),
            )
            return cur.rowcount

    def list(self, min_score=0, status=None, limit=None, remote_only=False):
        sql = "SELECT * FROM jobs WHERE score>=? AND COALESCE(rejected, 0)=0"
        params = [min_score]
        if remote_only:
            sql += " AND remote=1"
        if status:
            sql += " AND application_status=?"
            params.append(status)
        sql += " ORDER BY score DESC, recency_score DESC, published_at DESC"
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        with self._connect() as conn:
            return self._query_dicts(conn, sql, params)

    def list_fields(self, *fields):
        """Every stored row, only the named columns. The descriptions are most of the database,
        and Supabase's free plan counts what is read (egress): a fetch every 30 minutes must
        not download them just to know which offers are stored."""
        with self._connect() as conn:
            return self._query_dicts(conn, f"SELECT {', '.join(fields)} FROM jobs")

    def list_all(self):
        """Return every stored row so changed scoring rules can be reapplied."""
        with self._connect() as conn:
            return self._query_dicts(conn, "SELECT * FROM jobs")

    def get(self, external_id):
        with self._connect() as conn:
            rows = self._query_dicts(conn, "SELECT * FROM jobs WHERE external_id=?", (external_id,))
        return rows[0] if rows else None

    def contains(self, url: str) -> bool:
        with self._connect() as conn:
            return self._exec(conn, "SELECT 1 FROM jobs WHERE external_id=?", (canonical_job_url(url),)).fetchone() is not None

    def delete_source(self, source):
        with self._connect() as conn:
            self._exec(conn, "DELETE FROM jobs WHERE source=?", (source,))

    def delete_all(self):
        with self._connect() as conn:
            self._exec(conn, "DELETE FROM jobs")

    def set_status(self, external_id, status):
        if status not in DEFAULT_STATUSES:
            raise ValueError(f"Unknown status: {status}")
        with self._connect() as conn:
            if status == "APPLIED":
                self._exec(
                    conn,
                    "UPDATE jobs SET application_status=?, "
                    f"applied_at=COALESCE(applied_at, {_NOW}) WHERE external_id=?",
                    (status, external_id),
                )
            else:
                self._exec(conn, "UPDATE jobs SET application_status=? WHERE external_id=?", (status, external_id))

    def save_application_details(self, external_id, applied_rate="", notice_period=""):
        """The rate and notice period you actually told the employer — kept
        separate from the offer's own listed salary, which may differ from
        what you negotiated or stated."""
        with self._connect() as conn:
            self._exec(
                conn,
                "UPDATE jobs SET applied_rate=?, notice_period=? WHERE external_id=?",
                (applied_rate, notice_period, external_id),
            )

    _TO_PREPARE = ("SELECT external_id, url, title, company, source, location, contract, salary_min, salary_max, "
                   "salary_currency, salary_period, remote_hint, application_status, score, description, ai_analysis, "
                   "cv_state FROM jobs ")
    # How often Claude is asked about an offer whose answers can't be read.
    ANALYSIS_TRIES = 3
    # Statuses of an offer the owner still has to decide on.
    UNDECIDED = ("TO_REVIEW", "REVIEW", "INTERESTED")

    def offers_to_analyze(self, days, limit):
        """New visible offers still to decide on that `prepare` hasn't judged, best first."""
        with self._connect() as conn:
            return self._query_dicts(
                conn,
                self._TO_PREPARE +
                f"WHERE COALESCE(rejected, 0)=0 AND (ai_analysis IS NULL OR ai_analysis IN ({', '.join('?' * (self.ANALYSIS_TRIES - 1))})) "
                f"AND COALESCE(application_status, 'TO_REVIEW') IN {self.UNDECIDED} "
                f"AND first_seen_at >= {self._ago(days, 'days')} ORDER BY score DESC LIMIT {int(limit)}",
                [json.dumps({"attempts": n}) for n in range(1, self.ANALYSIS_TRIES)],
            )

    def undecided(self, external_id):
        """Whether the owner still has to decide on the offer."""
        with self._connect() as conn:
            row = self._exec(conn, "SELECT application_status FROM jobs WHERE external_id=?", (external_id,)).fetchone()
        return bool(row) and (row[0] or "TO_REVIEW") in self.UNDECIDED

    def note_failed_analysis(self, external_id, attempts):
        """Claude's answer about this offer couldn't be read `attempts` times."""
        with self._connect() as conn:
            self._exec(conn, "UPDATE jobs SET ai_analysis=? WHERE external_id=?", (json.dumps({"attempts": attempts}), external_id))

    def applied_projects(self, days=60):
        """[{id, title, company, project}]: judged offers applied to lately, to spot the same
        project posted again by another agency."""
        with self._connect() as conn:
            rows = self._query_dicts(
                conn,
                f"SELECT title, company, ai_analysis FROM jobs WHERE application_status IN {SENT_STATUSES} "
                f"AND ai_analysis IS NOT NULL AND applied_at >= {self._ago(days, 'days')}",
            )
        found = [(r, json.loads(r["ai_analysis"]).get("project")) for r in rows]
        return [{"id": f"P{n}", "title": r["title"], "company": r["company"], "project": project}
                for n, (r, project) in enumerate(found, 1) if project]

    def applications(self):
        """[{external_id, title, company, applied_at}]: every offer an application went out for."""
        with self._connect() as conn:
            return self._query_dicts(conn, "SELECT external_id, title, company, applied_at FROM jobs "
                                           f"WHERE application_status IN {SENT_STATUSES}")

    def save_ai_analysis(self, external_id, analysis: dict):
        requirements = analysis.get("requirements") or []
        fit = {"verdict": analysis.get("verdict"), "met": sum(r["covered"] == "yes" for r in requirements),
               "total": len(requirements), "missing": (analysis.get("missing") or [])[:4],
               "blocker": analysis.get("blocker") or ""}
        with self._connect() as conn:
            self._exec(
                conn,
                f"UPDATE jobs SET ai_analysis=?, fit=?, analyzed_at={_NOW} WHERE external_id=?",
                (json.dumps(analysis, ensure_ascii=False), json.dumps(fit, ensure_ascii=False), external_id),
            )

    def request_cv(self, external_id):
        """What the web app's "Make a CV" does (rpc request_cv, db/web_access.sql). An offer you had
        turned down is back in the game."""
        with self._connect() as conn:
            self._exec(conn, f"UPDATE jobs SET cv_state='requested', cv_requested_at={_NOW}, application_status = "
                             "CASE WHEN application_status='DISMISSED' THEN 'REVIEW' ELSE application_status END "
                             "WHERE external_id=?", (external_id,))

    _CV_WANTED = f"cv_state='requested' AND COALESCE(application_status, '') NOT IN {('DISMISSED', *SENT_STATUSES)}"

    def cv_requests(self, limit=10):
        """Offers you asked a CV for and haven't applied to or turned down since, the oldest request first."""
        with self._connect() as conn:
            return self._query_dicts(
                conn, self._TO_PREPARE + f"WHERE {self._CV_WANTED} ORDER BY cv_requested_at LIMIT {int(limit)}")

    def cv_wanted(self, external_id):
        """Whether the CV you asked for is still of use."""
        with self._connect() as conn:
            return self._exec(conn, f"SELECT 1 FROM jobs WHERE external_id=? AND {self._CV_WANTED}",
                              (external_id,)).fetchone() is not None

    def save_cv(self, external_id, file_name, pdf, notes="", path=""):
        """The tailored CV for the web app, and where its folder is on the computer that made it."""
        with self._connect() as conn:
            self._exec(
                conn,
                "INSERT INTO offer_cvs (external_id, file_name, pdf_base64, notes) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(external_id) DO UPDATE SET file_name=excluded.file_name, pdf_base64=excluded.pdf_base64, "
                f"notes=excluded.notes, created_at={_NOW}",
                (external_id, file_name, base64.b64encode(pdf).decode("ascii"), notes))
            self._exec(conn, "UPDATE jobs SET cv_state='ready', tailored_cv_path=? WHERE external_id=?", (path, external_id))
            row = self._exec(conn, "SELECT ai_analysis FROM jobs WHERE external_id=?", (external_id,)).fetchone()
            analysis = json.loads(row[0] or "{}") if row else {}
            if analysis.pop("cv_error", None):  # why an earlier try failed
                self._exec(conn, "UPDATE jobs SET ai_analysis=? WHERE external_id=?",
                           (json.dumps(analysis, ensure_ascii=False), external_id))
            # Offers expire; their CVs must not stay behind.
            self._exec(conn, "DELETE FROM offer_cvs WHERE external_id NOT IN (SELECT external_id FROM jobs)")

    def fail_cv(self, external_id):
        """An earlier CV for the offer, when there is one, stays the one to use."""
        with self._connect() as conn:
            self._exec(conn, "UPDATE jobs SET cv_state = CASE WHEN EXISTS (SELECT 1 FROM offer_cvs c "
                             "WHERE c.external_id = jobs.external_id) THEN 'ready' ELSE 'failed' END WHERE external_id=?",
                       (external_id,))
