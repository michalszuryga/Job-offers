"""Who may read and write what through the web app: db/web_access.sql on a real Postgres (tests.yml)."""

import base64
from pathlib import Path

import pytest

from job_finder.models import Job
from job_finder.storage import JobStore

RULES = (Path(__file__).parents[1] / "db" / "web_access.sql").read_text(encoding="utf-8")
# What a Supabase project has before its first table: the API's two roles, with every right on what is made in
# `public`, and the function that says who is asking.
SUPABASE = """
do $$ begin create role anon nologin; exception when duplicate_object then null; end $$;
do $$ begin create role authenticated nologin; exception when duplicate_object then null; end $$;
create schema auth;
create table auth.users (id uuid primary key);
create function auth.uid() returns uuid language sql stable as
  $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
grant usage on schema public, auth to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
alter default privileges in schema public grant all on functions to anon, authenticated;
"""
MEMBER, STRANGER = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
JOB = Job("QA Engineer", "Acme", "https://example.com/jobs/1", "test")
CV_COLUMNS = ("blockers", "fit", "cv_state", "cv_requested_at")


class Project:
    """A Supabase project as the web app sees it."""

    def __init__(self, url):
        self.url = url
        self.run(SUPABASE)

    def run(self, sql, params=None, role=None, user=""):
        """One request, or one Run in the SQL Editor: all of it is stored, or nothing."""
        import psycopg2
        conn = psycopg2.connect(self.url)
        try:
            with conn, conn.cursor() as cur:
                if role:
                    cur.execute("select set_config('request.jwt.claim.sub', %s, true)", (user,))
                    cur.execute(f"set local role {role}")
                cur.execute(sql, params)
                return cur.fetchall() if cur.description else cur.rowcount
        finally:
            conn.close()

    def member(self, sql, *params):
        return self.run(sql, params or None, "authenticated", MEMBER)

    def stranger(self, sql, *params):
        return self.run(sql, params or None, "authenticated", STRANGER)

    def visitor(self, sql, *params):
        return self.run(sql, params or None, "anon")


@pytest.fixture
def denied():
    psycopg2 = pytest.importorskip("psycopg2")
    return lambda: pytest.raises(psycopg2.errors.InsufficientPrivilege)


@pytest.fixture
def refused():
    psycopg2 = pytest.importorskip("psycopg2")
    return lambda why: pytest.raises(psycopg2.errors.RaiseException, match=why)


@pytest.fixture
def empty(new_postgres):
    return Project(new_postgres())


@pytest.fixture
def project(empty):
    empty.store = JobStore(database_url=empty.url)
    empty.store.upsert(JOB)
    empty.store.set_meta("last_fetch_at", "2026-10-05T10:00:00+00:00")
    empty.store.record_fetch_run("2026-10-05T10:00:00+00:00", "2026-10-05T10:01:00+00:00", "manual", [])
    empty.store.save_cv(JOB.external_id, "Jan CV.pdf", b"%PDF", "notes")
    empty.run(RULES)
    empty.run(RULES)  # as its header promises
    for user in (MEMBER, STRANGER):
        empty.run("insert into auth.users values (%s)", (user,))
    empty.run("insert into app_members (user_id) values (%s)", (MEMBER,))
    return empty


def test_cvs_are_closed_before_the_rules_are_applied(empty, denied):
    store = JobStore(database_url=empty.url)
    store.upsert(JOB)
    store.save_cv(JOB.external_id, "Jan CV.pdf", b"%PDF")
    for ask in (empty.visitor, empty.stranger):
        assert ask("select * from offer_cvs") == []
        with denied():
            ask("insert into offer_cvs (external_id) values ('x')")


@pytest.mark.parametrize("rules_first", [True, False])
def test_the_rules_and_the_code_go_live_in_either_order(empty, rules_first):
    JobStore(database_url=empty.url).upsert(JOB)
    # The database as it was before the CVs.
    empty.run("drop table offer_cvs")
    empty.run("alter table jobs " + ", ".join(f"drop column {name}" for name in CV_COLUMNS))
    if rules_first:
        empty.run(RULES)
        store = JobStore(database_url=empty.url)
    else:
        store = JobStore(database_url=empty.url)
        empty.run(RULES)
    assert {row[0]: row[1] for row in empty.run(
        "select relname, relrowsecurity from pg_class where relkind = 'r' and relnamespace = 'public'::regnamespace")} == {
        name: True for name in ("jobs", "meta", "fetch_runs", "app_members", "offer_skips", "offer_cvs",
                                "ats_companies", "ats_probes")}
    store.request_cv(JOB.external_id)
    store.save_cv(JOB.external_id, "Jan CV.pdf", b"%PDF")
    assert store.get(JOB.external_id)["cv_state"] == "ready"


@pytest.mark.parametrize("table", ["jobs", "meta", "fetch_runs", "offer_cvs"])
def test_only_members_read(project, denied, table):
    assert len(project.member(f"select * from {table}")) == 1
    assert project.stranger(f"select * from {table}") == []
    with denied():
        project.visitor(f"select * from {table}")


@pytest.mark.parametrize("table", ["offer_skips", "ats_companies", "ats_probes"])
def test_what_the_app_never_shows_is_closed_to_members_too(project, denied, table):
    for ask in (project.member, project.stranger, project.visitor):
        with denied():
            ask(f"select * from {table}")


def test_a_user_sees_only_their_own_membership(project):
    project.run("insert into app_members (user_id) values (%s)", (STRANGER,))
    assert [str(row[0]) for row in project.member("select user_id from app_members")] == [MEMBER]


def test_a_member_changes_an_offer_only_in_the_tracking_fields(project, denied):
    for change in ("title = 'x'", "score = 100", "cv_state = 'ready'", "fit = '{}'"):
        with denied():
            project.member(f"update jobs set {change}")
    for sql in ("delete from jobs", "delete from offer_cvs", "update offer_cvs set notes = 'x'", "delete from meta",
                "insert into app_members (user_id) values (gen_random_uuid())"):
        with denied():
            project.member(sql)
    assert project.stranger("update jobs set applied_rate = 'x'") == 0  # no row is theirs to see


def test_the_app_saves_through_its_functions(project, refused):
    offer = lambda: project.store.get(JOB.external_id)
    project.member("select save_offer_tracking(%s, 'APPLIED', '120 PLN/h', null)", JOB.external_id)
    assert (offer()["application_status"], offer()["applied_rate"], offer()["notice_period"]) == ("APPLIED", "120 PLN/h", "")
    assert offer()["applied_at"]
    with refused("unknown status"):
        project.member("select save_offer_tracking(%s, 'HIRED', '', '')", JOB.external_id)

    project.member("select save_skip_reason(%s, 'rate')", JOB.external_id)
    project.member("select save_skip_reason(%s, 'fit')", JOB.external_id)
    assert [(row["company"], row["reason"]) for row in project.store.offer_skips()] == [("Acme", "fit")]
    with refused("unknown reason"):
        project.member("select save_skip_reason(%s, 'mood')", JOB.external_id)

    project.store.add_ats_candidate("lever", "acme", "Acme", 9, 2)
    assert project.member("select decide_ats_company('lever', 'acme', true)") == [("Acme",)]
    assert project.store.approved_ats("lever") == [{"slug": "acme", "name": "Acme"}]

    for call in ("save_offer_tracking('gone', 'REVIEW', '', '')", "save_skip_reason('gone', 'rate')", "request_cv('gone')"):
        with refused("offer not found"):
            project.member(f"select {call}")
    with refused("company not found"):
        project.member("select decide_ats_company('lever', 'gone', true)")


def test_a_cv_asked_for_in_the_app_is_made_and_comes_back(project):
    store = project.store
    store.set_status(JOB.external_id, "DISMISSED")
    assert store.cv_requests() == []
    project.member("select request_cv(%s)", JOB.external_id)
    assert [row["external_id"] for row in store.cv_requests()] == [JOB.external_id] and store.cv_wanted(JOB.external_id)
    assert store.get(JOB.external_id)["application_status"] == "REVIEW"  # back in the game

    store.save_cv(JOB.external_id, "Jan CV 2.pdf", b"%PDF-2", "new notes")
    [(name, pdf, notes)] = project.member("select file_name, pdf_base64, notes from offer_cvs where external_id = %s", JOB.external_id)
    assert (name, base64.b64decode(pdf), notes) == ("Jan CV 2.pdf", b"%PDF-2", "new notes")
    assert project.member("select cv_state from jobs") == [("ready",)] and store.cv_requests() == []


@pytest.mark.parametrize("call", ["save_offer_tracking('{id}', 'APPLIED', '', '')", "save_skip_reason('{id}', 'rate')",
                                  "request_cv('{id}')", "decide_ats_company('lever', 'acme', true)"])
def test_nobody_else_saves_anything(project, denied, refused, call):
    project.store.add_ats_candidate("lever", "acme", "Acme", 9, 2)
    before = project.store.list_all(), project.store.offer_skips(), project.store.ats_companies()
    with refused("not allowed"):
        project.stranger("select " + call.format(id=JOB.external_id))
    with denied():
        project.visitor("select " + call.format(id=JOB.external_id))
    assert (project.store.list_all(), project.store.offer_skips(), project.store.ats_companies()) == before
