"""Himalayas and Solid.jobs adapters, on entries trimmed from their APIs (2026-11-15)."""

import pytest
import requests

from job_finder.config import load_config
from job_finder.scoring import score_job
from job_finder.sources import himalayas
from job_finder.sources.himalayas import HimalayasSource, _location
from job_finder.sources.solidjobs import SolidJobsSource
from job_finder.sources.web_utils import location_work_mode

HIMALAYAS = {
    "title": "Senior QA Engineer", "companyName": "SwingDev", "employmentType": "Full Time",
    "guid": "https://himalayas.app/companies/swingdev/jobs/senior-qa-engineer",
    "applicationLink": "https://himalayas.app/companies/swingdev/jobs/senior-qa-engineer?utm_source=api",
    "pubDate": 1794317072, "locationRestrictions": ["Poland"], "seniority": ["Senior"],
    "minSalary": 18000, "maxSalary": 23000, "currency": "PLN", "salaryPeriod": "monthly",
    "description": "<p>Playwright and <b>API testing</b> for a SaaS product.</p>",
}

SOLID = {
    "title": "Tester Systemowy", "company": "apreel", "category": "Tester", "isRemote": True, "isHybrid": False,
    "locations": ["Warszawa"], "experienceLevel": "Regular", "url": "https://solid.jobs/o/abc/joffers",
    "validFrom": "2026-11-02T17:46:19.1942703+01:00",
    "salary": {"from": 15100.0, "to": 18500.0, "currency": "PLN", "period": "Month", "employmentType": "B2B"},
    "skills": [{"name": "SQL"}, {"name": "Postman"}], "description": "<p>Testy systemowe aplikacji bankowej.</p>",
}


def test_himalayas_entry_links_back_to_himalayas_and_reads_its_fields():
    job = HimalayasSource()._job(HIMALAYAS)
    assert job.url == HIMALAYAS["guid"] and job.source == "Himalayas"
    assert (job.remote, job.location, job.contract) == (True, "Poland · Remote", "employment")
    assert (job.salary_min, job.salary_max, job.salary_currency, job.salary_period) == (18000, 23000, "PLN", "month")
    assert job.seniority == "senior" and "API testing" in job.description
    assert job.published_at.year == 2026


def test_himalayas_location_summarises_the_country_list():
    assert _location([]) == "Worldwide"
    assert _location(["Cyprus", "Georgia", "Poland"]) == "Cyprus, Georgia, Poland"
    assert _location(["Albania", "Austria", "Poland", "Spain"]) == "Poland + 3 more countries"


def test_himalayas_skips_what_is_not_software_qa():
    for title in ("Penetration Tester (UK, PL)", "LQA Game Tester (Korean)", "Electronics Assembly Quality Engineer",
                  "Audiobook QA Specialist - English", "Document QA Specialist - Expert",
                  "Senior React Full-stack Developer"):
        assert HimalayasSource()._job({**HIMALAYAS, "title": title}) is None


def _board(monkeypatch, results, fail=None):
    """Himalayas' search with `results` offers per query, 20 a page; `fail` = {(query, page): status}."""
    asked = []

    def get(url, params, **_):
        query, page = params["q"], params["page"]
        asked.append((query, page))
        response = requests.Response()
        response.status_code = (fail or {}).get((query, page), 200)
        offers = [{**HIMALAYAS, "guid": f"https://himalayas.app/{query}/{n}"} for n in range(results[query])]
        response.json = lambda: {"totalCount": len(offers), "jobs": offers[(page - 1) * 20:page * 20]}
        return response

    monkeypatch.setattr(himalayas.requests, "get", get)
    monkeypatch.setattr(himalayas.time, "sleep", lambda _: None)
    return asked


def test_himalayas_reads_every_page_of_every_query(monkeypatch):
    asked = _board(monkeypatch, {"QA": 45, "tester": 20, "SDET": 0})
    source = HimalayasSource(queries=("QA", "tester", "SDET"))
    assert len(source.fetch()) == 65 and source.candidates == 65 and source.errors == []
    assert asked == [("QA", 1), ("QA", 2), ("QA", 3), ("tester", 1), ("SDET", 1)]


def test_himalayas_keeps_what_it_read_before_a_page_failed(monkeypatch):
    _board(monkeypatch, {"QA": 45, "tester": 3}, fail={("QA", 2): 500})
    source = HimalayasSource(queries=("QA", "tester"))
    assert len(source.fetch()) == 23 and len(source.errors) == 1


def test_himalayas_stops_asking_when_over_the_limit(monkeypatch):
    asked = _board(monkeypatch, {"QA": 45, "tester": 3}, fail={("QA", 2): 429})
    source = HimalayasSource(queries=("QA", "tester"))
    assert len(source.fetch()) == 20 and asked == [("QA", 1), ("QA", 2)]


def test_himalayas_down_is_a_failed_source(monkeypatch):
    _board(monkeypatch, {"QA": 45, "tester": 3}, fail={("QA", 1): 503, ("tester", 1): 503})
    with pytest.raises(RuntimeError):
        HimalayasSource(queries=("QA", "tester")).fetch()


def test_solid_entry_keeps_the_board_work_mode_and_salary():
    job = SolidJobsSource()._job(SOLID)
    assert (job.title, job.company, job.contract) == ("Tester Systemowy", "apreel", "B2B")
    assert job.location == "Warszawa · Remote" and job.remote is True
    assert (job.salary_min, job.salary_max, job.salary_period) == (15100.0, 18500.0, "month")
    assert "Postman" in job.description and job.seniority == "regular"


def test_solid_remote_and_hybrid_is_potentially_remote():
    job = SolidJobsSource()._job({**SOLID, "isHybrid": True})
    assert job.location == "Warszawa · Remote · Hybrid" and location_work_mode(job.location) is False
    scored = score_job(job, load_config())
    assert scored.rejected is False and scored.remote_hint


def test_solid_skips_other_categories():
    assert SolidJobsSource()._job({**SOLID, "category": "Developer", "title": "Senior API Engineer (Java)"}) is None
