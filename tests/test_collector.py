import json

import pytest

from job_finder import collector as collector_mod
from job_finder.models import Job
from job_finder.storage import JobStore


def _fake_source(name, jobs, sensitive=False, tier="full"):
    class _Fake:
        def fetch(self, known_urls=None):
            return jobs

    fake = _Fake()
    fake.name = name
    fake.sensitive = sensitive
    fake.tier = tier
    return fake


ATS_SOURCES = {"WorkableSource": "Workable", "SmartRecruitersSource": "SmartRecruiters",
               "TalentClueSource": "TalentClue", "WorkableSearchSource": "Workable (search)",
               "HimalayasSource": "Himalayas", "SolidJobsSource": "Solid.jobs", "InfoJobsSource": "InfoJobs",
               "GreenhouseSource": "Greenhouse", "LeverSource": "Lever", "AshbySource": "Ashby",
               "RecruiteeSource": "Recruitee", "WorkdaySource": "Workday"}


@pytest.fixture(autouse=True)
def _no_ats_network(monkeypatch):
    # The ATS sources read config/companies.yaml and would hit the network.
    for attr, name in ATS_SOURCES.items():
        monkeypatch.setattr(collector_mod, attr, lambda name=name: _fake_source(name, []))


def test_skip_sensitive_excludes_only_flagged_sources(monkeypatch, tmp_path):
    monkeypatch.setattr(collector_mod, "NoFluffSource", lambda: _fake_source("No Fluff Jobs", [], sensitive=True))
    monkeypatch.setattr(collector_mod, "PracujSource", lambda: _fake_source("Pracuj.pl", [], sensitive=True))
    monkeypatch.setattr(collector_mod, "JustJoinSource", lambda: _fake_source("JustJoin.IT", [], sensitive=False))
    monkeypatch.setattr(collector_mod, "RemoteOKSource", lambda: _fake_source("RemoteOK", [], sensitive=False))
    monkeypatch.setattr(collector_mod, "WeWorkRemotelySource", lambda: _fake_source("We Work Remotely", [], sensitive=False))
    monkeypatch.setattr(collector_mod, "BulldogJobSource", lambda: _fake_source("Bulldogjob", [], sensitive=False))
    monkeypatch.setattr(collector_mod, "TestDevJobsSource", lambda: _fake_source("TestDevJobs", [], sensitive=False))
    monkeypatch.setattr(collector_mod, "EldoradoSource", lambda: _fake_source("CzyJestEldorado", [], sensitive=True))
    monkeypatch.setattr(collector_mod, "JobStore", lambda: JobStore(str(tmp_path / "test_jobs.db")))

    results, _ = collector_mod.collect_live_jobs(skip_sensitive=True)
    names = {r.name for r in results}
    assert names == {"JustJoin.IT", "RemoteOK", "We Work Remotely", "Bulldogjob", "TestDevJobs",
                     *ATS_SOURCES.values()}

    results_all, _ = collector_mod.collect_live_jobs(skip_sensitive=False)
    assert len(results_all) == collector_mod.SOURCE_COUNT == 20


def test_collect_live_jobs_dedups_cross_source_by_title_and_company(monkeypatch, tmp_path):
    description = (
        "A sufficiently detailed remote QA engineering role description used "
        "purely for scoring and cross-source dedup testing purposes here."
    )
    justjoin_job = Job(
        title="Senior QA Engineer", company="Acme Sp. z o.o.",
        url="https://justjoin.it/job-offer/acme-senior-qa", source="JustJoin.IT",
        description=description, location="Remote", remote=True, contract="B2B",
    )
    # Same underlying posting, cross-posted on the aggregator: different URL,
    # slightly different title/company formatting (gender marker, no legal suffix).
    eldorado_job = Job(
        title="Senior QA Engineer (m/k)", company="Acme",
        url="https://czyjesteldorado.pl/praca/999-senior-qa-engineer-acme", source="CzyJestEldorado",
        description=description, location="Remote", remote=True, contract="B2B",
    )
    unrelated_job = Job(
        title="QA Automation Lead", company="Other Co",
        url="https://czyjesteldorado.pl/praca/1000-qa-automation-lead-other-co", source="CzyJestEldorado",
        description=description, location="Remote", remote=True, contract="B2B",
    )

    monkeypatch.setattr(collector_mod, "NoFluffSource", lambda: _fake_source("No Fluff Jobs", []))
    monkeypatch.setattr(collector_mod, "PracujSource", lambda: _fake_source("Pracuj.pl", []))
    monkeypatch.setattr(collector_mod, "JustJoinSource", lambda: _fake_source("JustJoin.IT", [justjoin_job]))
    monkeypatch.setattr(collector_mod, "RemoteOKSource", lambda: _fake_source("RemoteOK", []))
    monkeypatch.setattr(collector_mod, "WeWorkRemotelySource", lambda: _fake_source("We Work Remotely", []))
    monkeypatch.setattr(collector_mod, "BulldogJobSource", lambda: _fake_source("Bulldogjob", []))
    monkeypatch.setattr(collector_mod, "TestDevJobsSource", lambda: _fake_source("TestDevJobs", []))
    monkeypatch.setattr(
        collector_mod, "EldoradoSource",
        lambda: _fake_source("CzyJestEldorado", [eldorado_job, unrelated_job]),
    )

    db_path = str(tmp_path / "test_jobs.db")
    monkeypatch.setattr(collector_mod, "JobStore", lambda: JobStore(db_path))

    results, _ = collector_mod.collect_live_jobs()
    by_name = {r.name: r for r in results}

    # The direct board's copy wins whichever finishes first: if the aggregator's came first,
    # the direct one is stored too (superseded) and the aggregator's is hidden as a Duplicate.
    jj, eld = by_name["JustJoin.IT"], by_name["CzyJestEldorado"]
    assert jj.inserted == 1 and jj.duplicate == 0
    assert (eld.duplicate, jj.superseded) in ((1, 0), (0, 1))

    store = JobStore(db_path)
    stored = store.list(0, remote_only=True)
    companies = {row["company"] for row in stored}
    assert "Other Co" in companies
    assert {row["source"] for row in stored if "Acme" in row["company"]} == {"JustJoin.IT"}
    assert len(stored) == 2  # the Acme posting is visible exactly once, not twice


def test_collect_live_jobs_seeds_dedup_from_existing_rows(monkeypatch, tmp_path):
    description = "A sufficiently detailed description for dedup seeding tests." * 2
    db_path = str(tmp_path / "test_jobs.db")

    # Pre-populate the store as if a previous fetch already saved this posting.
    from job_finder.scoring import score_job

    store = JobStore(db_path)
    existing = Job(
        title="QA Engineer", company="Acme", url="https://justjoin.it/job-offer/acme-qa",
        source="JustJoin.IT", description=description, location="Remote", remote=True, contract="B2B",
    )
    store.upsert(score_job(existing, {"candidate": {}, "scoring": {"weights": {}}, "filters": {}, "hard_exclusions": {}}))

    duplicate_from_aggregator = Job(
        title="QA Engineer", company="Acme Sp. z o.o.",
        url="https://czyjesteldorado.pl/praca/1-qa-engineer-acme", source="CzyJestEldorado",
        description=description, location="Remote", remote=True, contract="B2B",
    )

    monkeypatch.setattr(collector_mod, "NoFluffSource", lambda: _fake_source("No Fluff Jobs", []))
    monkeypatch.setattr(collector_mod, "PracujSource", lambda: _fake_source("Pracuj.pl", []))
    monkeypatch.setattr(collector_mod, "JustJoinSource", lambda: _fake_source("JustJoin.IT", []))
    monkeypatch.setattr(collector_mod, "RemoteOKSource", lambda: _fake_source("RemoteOK", []))
    monkeypatch.setattr(collector_mod, "WeWorkRemotelySource", lambda: _fake_source("We Work Remotely", []))
    monkeypatch.setattr(collector_mod, "BulldogJobSource", lambda: _fake_source("Bulldogjob", []))
    monkeypatch.setattr(collector_mod, "TestDevJobsSource", lambda: _fake_source("TestDevJobs", []))
    monkeypatch.setattr(
        collector_mod, "EldoradoSource",
        lambda: _fake_source("CzyJestEldorado", [duplicate_from_aggregator]),
    )
    monkeypatch.setattr(collector_mod, "JobStore", lambda: JobStore(db_path))

    results, _ = collector_mod.collect_live_jobs()
    by_name = {r.name: r for r in results}
    assert by_name["CzyJestEldorado"].inserted == 0
    assert by_name["CzyJestEldorado"].duplicate == 1


def test_fetch_expires_only_offers_gone_from_a_loaded_listing(monkeypatch, tmp_path):
    db = tmp_path / "jobs.db"
    store = JobStore(str(db))
    still_listed = Job("QA Known", "A", "https://justjoin.it/job-offer/known", "JustJoin.IT")
    gone = Job("QA Gone", "B", "https://justjoin.it/job-offer/gone", "JustJoin.IT")
    blocked_source_job = Job("QA Pracuj", "C", "https://pracuj.pl/oferta/1", "Pracuj.pl")
    for job in (still_listed, gone, blocked_source_job):
        store.upsert(job)
    with store._connect() as conn:
        store._exec(conn, "UPDATE jobs SET last_seen_at='2020-01-01 00:00:00'")

    class _SkipsKnown:
        name = "JustJoin.IT"
        sensitive = False

        def fetch(self, known_urls=None):
            # Like the real boards: the known offer is on the listing but skipped.
            assert still_listed.external_id in known_urls
            self.candidates, self.parsed = 1, 0
            return []

    class _Blocked:
        name = "Pracuj.pl"
        sensitive = False

        def fetch(self, known_urls=None):
            raise RuntimeError("403")

    for attr in ("NoFluffSource", "RemoteOKSource", "WeWorkRemotelySource",
                 "BulldogJobSource", "TestDevJobsSource", "EldoradoSource"):
        monkeypatch.setattr(collector_mod, attr, lambda: _fake_source("x", []))
    monkeypatch.setattr(collector_mod, "JustJoinSource", _SkipsKnown)
    monkeypatch.setattr(collector_mod, "PracujSource", _Blocked)

    results, _ = collector_mod.collect_live_jobs(store=store)
    remaining = {row["external_id"] for row in store.list_all()}
    assert remaining == {still_listed.external_id, blocked_source_job.external_id}
    assert next(r for r in results if r.name == "JustJoin.IT").expired == 1


def test_run_fetch_records_last_fetch_state(monkeypatch, tmp_path):
    store = JobStore(str(tmp_path / "jobs.db"))
    job = Job("QA Engineer", "Acme", "https://remoteok.com/remote-jobs/1", "RemoteOK",
              description="Remote QA role", location="Remote", remote=True, contract="B2B")
    for attr in ("NoFluffSource", "PracujSource", "JustJoinSource", "WeWorkRemotelySource",
                 "BulldogJobSource", "TestDevJobsSource", "EldoradoSource"):
        monkeypatch.setattr(collector_mod, attr, lambda: _fake_source("x", []))
    monkeypatch.setattr(collector_mod, "RemoteOKSource", lambda: _fake_source("RemoteOK", [job]))

    collector_mod.run_fetch(store, "scheduled")
    meta = store.get_all_meta()
    assert json.loads(meta["last_fetch_new_ids"]) == [job.external_id]
    assert json.loads(meta["last_run_new_ids"]) == [job.external_id]
    assert meta["last_fetch_at"] and meta["last_full_fetch_at"] == meta["last_fetch_at"]
    run = store.last_fetch_run()
    assert run["trigger"] == "scheduled"
    assert next(r for r in run["results"] if r["name"] == "RemoteOK")["inserted"] == 1


def test_a_fast_run_reads_only_fast_sources_and_keeps_the_slot_open(monkeypatch, tmp_path):
    store = JobStore(str(tmp_path / "jobs.db"))
    earlier = Job("QA Earlier", "Beta", "https://justjoin.it/offers/0", "JustJoin.IT", description="Remote QA",
                  location="Remote", remote=True)
    store.upsert_many([earlier])
    job = Job("QA Engineer", "Acme", "https://justjoin.it/offers/1", "JustJoin.IT",
              description="Remote QA role", location="Remote", remote=True, contract="B2B")
    for attr in _SOURCE_ATTRS:
        monkeypatch.setattr(collector_mod, attr, lambda attr=attr: _fake_source(attr, []))
    monkeypatch.setattr(collector_mod, "JustJoinSource", lambda: _fake_source("JustJoin.IT", [job], tier="fast"))

    results = collector_mod.run_fetch(store, "workflow_dispatch", tier="fast")
    assert [r.name for r in results] == ["JustJoin.IT"]
    meta = store.get_all_meta()
    # The e-mail lists this run's offer only; the web "New" view keeps the last 24 hours.
    assert json.loads(meta["last_run_new_ids"]) == [job.external_id]
    assert set(json.loads(meta["last_fetch_new_ids"])) == {job.external_id, earlier.external_id}
    assert "last_full_fetch_at" not in meta
    assert store.last_fetch_run()["trigger"] == "workflow_dispatch (fast)"


_SOURCE_ATTRS = ("NoFluffSource", "PracujSource", "JustJoinSource", "RemoteOKSource",
                 "WeWorkRemotelySource", "BulldogJobSource", "TestDevJobsSource", "EldoradoSource")


def _empty_fetch(monkeypatch):
    for attr in _SOURCE_ATTRS:
        monkeypatch.setattr(collector_mod, attr, lambda: _fake_source("x", []))


def test_collect_live_jobs_returns_the_effective_config(monkeypatch, tmp_path):
    store = JobStore(str(tmp_path / "jobs.db"))
    store.set_meta("config_overrides", json.dumps({"scoring": {"penalties": {"stale_after_days": 5}}}))
    _empty_fetch(monkeypatch)
    _, cfg = collector_mod.collect_live_jobs(store=store)
    assert cfg["scoring"]["penalties"]["stale_after_days"] == 5
    assert cfg["scoring"]["weights"]["role"] == 20  # the rest still comes from profile.yaml


def test_run_fetch_writes_the_scoring_profile_it_scored_with(monkeypatch, tmp_path):
    from job_finder.config import load_config, overrides_from_meta
    from job_finder.rescore import scoring_inputs
    store = JobStore(str(tmp_path / "jobs.db"))
    store.set_meta("config_overrides", json.dumps({"scoring": {"salary_bonus": {"points": 10}}}))
    _empty_fetch(monkeypatch)

    collector_mod.run_fetch(store, "scheduled")
    meta = store.get_all_meta()
    profile = json.loads(meta["scoring_profile"])
    assert set(profile) == {"candidate", "scoring", "filters", "hard_exclusions", "scoring_version"}
    assert profile["scoring"]["salary_bonus"]["points"] == 10
    assert profile == scoring_inputs(load_config(overrides=overrides_from_meta(meta)))
    # Same dict as the rescore signature, so the web shows what the scores used.
    assert json.dumps(profile, sort_keys=True, ensure_ascii=False) == meta["score_config_signature"]


def test_run_fetch_rescores_known_offers_daily(monkeypatch, tmp_path):
    from datetime import datetime, timedelta, timezone
    from job_finder.config import load_config
    from job_finder.rescore import config_signature
    from job_finder.scoring import score_job
    store = JobStore(str(tmp_path / "jobs.db"))
    published = datetime.now(timezone.utc) - timedelta(days=9)
    # Scored on the day it was published and never touched since: the board
    # still lists it, so the fetch skips it as known.
    job = Job("QA Engineer", "Acme", "https://justjoin.it/job-offer/acme-qa-9d", "JustJoin.IT",
              description="Playwright and TypeScript", location="Remote", remote=True, contract="B2B",
              published_at=published)
    store.upsert(score_job(job, load_config(), now=published + timedelta(hours=1)))
    before = store.list_all()[0]
    assert before["recency_score"] == 10
    # Already refreshed today with this config: only the fetch's forced rescore runs.
    store.set_meta("score_config_signature", config_signature(load_config()))
    store.set_meta("scores_refreshed_on", datetime.now(timezone.utc).date().isoformat())
    _empty_fetch(monkeypatch)

    collector_mod.run_fetch(store, "scheduled")
    after = store.list_all()[0]
    assert after["recency_score"] == 3
    assert json.loads(after["score_breakdown"])["freshness"] == 3
    assert after["score"] == before["score"] - 7
    assert after["last_seen_at"] == before["last_seen_at"]  # a rescore isn't a sighting


def test_collect_live_jobs_can_leave_out_a_source_by_name(monkeypatch, tmp_path):
    store = JobStore(str(tmp_path / "jobs.db"))
    for attr in ("NoFluffSource", "PracujSource", "JustJoinSource", "RemoteOKSource", "WeWorkRemotelySource",
                 "BulldogJobSource", "TestDevJobsSource", "EldoradoSource"):
        monkeypatch.setattr(collector_mod, attr, lambda attr=attr: _fake_source(attr, []))
    results, _ = collector_mod.collect_live_jobs(store=store, skip_names=["eldoradosource"])
    assert "EldoradoSource" not in {r.name for r in results}
    assert len(results) == 19


def test_a_source_that_is_not_set_up_is_left_out(monkeypatch, tmp_path):
    for attr in ("NoFluffSource", "PracujSource", "JustJoinSource", "RemoteOKSource", "WeWorkRemotelySource",
                 "BulldogJobSource", "TestDevJobsSource", "EldoradoSource"):
        monkeypatch.setattr(collector_mod, attr, lambda attr=attr: _fake_source(attr, []))
    waiting = _fake_source("InfoJobs", [])
    waiting.ready = lambda: False
    monkeypatch.setattr(collector_mod, "InfoJobsSource", lambda: waiting)
    results, _ = collector_mod.collect_live_jobs(store=JobStore(str(tmp_path / "jobs.db")))
    assert "InfoJobs" not in {r.name for r in results} and len(results) == 19


def test_a_direct_ats_copy_replaces_an_aggregators_stored_earlier(monkeypatch, tmp_path):
    from job_finder.config import load_config
    from job_finder.scoring import score_job
    description = "Manual testing of an insurance platform, API testing with Postman, SQL. " * 3
    db_path = str(tmp_path / "test_jobs.db")
    store = JobStore(db_path)
    himalayas = Job("Senior QA Engineer", "SwingDev", "https://himalayas.app/companies/swingdev/jobs/senior-qa-engineer",
                    "Himalayas", description=description, location="Poland · Remote", remote=True, contract="B2B")
    store.upsert_many([score_job(himalayas, load_config())])
    lever = Job("Senior QA Engineer", "SwingDev", "https://jobs.lever.co/swingdev/a77f0c0f",
                "Lever", description=description, location="Remote in Poland · Remote", remote=True, contract="B2B")
    for attr in ("NoFluffSource", "PracujSource", "JustJoinSource", "RemoteOKSource", "WeWorkRemotelySource",
                 "BulldogJobSource", "TestDevJobsSource", "EldoradoSource"):
        monkeypatch.setattr(collector_mod, attr, lambda attr=attr: _fake_source(attr, []))
    monkeypatch.setattr(collector_mod, "LeverSource", lambda: _fake_source("Lever", [lever]))
    monkeypatch.setattr(collector_mod, "JobStore", lambda: JobStore(db_path))

    results, _ = collector_mod.collect_live_jobs()
    assert {r.name: r for r in results}["Lever"].superseded == 1
    visible = JobStore(db_path).list(0)
    assert [row["url"] for row in visible] == ["https://jobs.lever.co/swingdev/a77f0c0f"]


def test_a_light_fetch_never_downloads_whole_rows(monkeypatch, tmp_path):
    # Supabase counts what is read, and the descriptions are most of the database.
    text = "Manual testing of an insurance platform, API testing with Postman, SQL. " * 3
    for attr in ("NoFluffSource", "PracujSource", "JustJoinSource", "RemoteOKSource", "WeWorkRemotelySource",
                 "BulldogJobSource", "TestDevJobsSource", "EldoradoSource"):
        monkeypatch.setattr(collector_mod, attr, lambda attr=attr: _fake_source(attr, []))
    himalayas = Job("QA Engineer", "SwingDev", "https://himalayas.app/companies/swingdev/jobs/qa", "Himalayas", description=text, remote=True)
    lever = Job("QA Engineer", "SwingDev", "https://jobs.lever.co/swingdev/1", "Lever", description=text, remote=True)
    store = JobStore(str(tmp_path / "jobs.db"))
    monkeypatch.setattr(collector_mod, "HimalayasSource", lambda: _fake_source("Himalayas", [himalayas]))
    collector_mod.run_fetch(store, "test")  # the day's full one rescores, which needs the texts

    def refuse(*args, **kwargs):
        raise AssertionError("a light fetch read whole rows")
    for name in ("list", "list_all", "new_since"):
        monkeypatch.setattr(store, name, refuse)
    monkeypatch.setattr(store, "record_fetch_run", lambda *args: None)  # its key is the second the run started in
    monkeypatch.setattr(collector_mod, "HimalayasSource", lambda: _fake_source("Himalayas", []))
    monkeypatch.setattr(collector_mod, "LeverSource", lambda: _fake_source("Lever", [lever], tier="fast"))
    collector_mod.run_fetch(store, "test", tier="fast")
    assert [r["url"] for r in JobStore(str(tmp_path / "jobs.db")).list(0)] == ["https://jobs.lever.co/swingdev/1"]
