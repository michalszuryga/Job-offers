"""InfoJobs adapter, on an offer shaped like the API's documented response (api/9/offer)."""

import pytest

from job_finder.sources import infojobs
from job_finder.sources.infojobs import InfoJobsSource, _amount, _contract, _period, _work_mode
from job_finder.sources.web_utils import location_work_mode

OFFER = {
    "id": "a1b2c3", "title": "QA Tester Manual - 100% REMOTO",
    "link": "https://www.infojobs.net/madrid/qa-tester-manual-100-remoto/of-ia1b2c3?applicationOrigin=api",
    "city": "Madrid", "province": {"id": 33, "value": "Madrid"},
    "author": {"id": "x", "name": "METRICA CONSULTING S.L.", "uri": "", "logoUrl": ""},
    "published": "2026-11-20T09:15:00.000Z", "updated": "2026-11-21T10:00:00.000Z",
    "salaryMin": {"id": 1, "value": "24.000 €"}, "salaryMax": {"id": 2, "value": "30.000 €"},
    "salaryPeriod": {"id": 3, "value": "Bruto/año"},
    "contractType": {"id": 1, "value": "Indefinido"},
    "experienceMin": {"id": 3, "value": "Al menos 3 años"},
    "teleworking": {"id": 3, "value": "Solo teletrabajo"},
    "requirementMin": "Experiencia en pruebas funcionales y JIRA.",
}


def test_offer_reads_company_location_salary_and_remote():
    job = InfoJobsSource()._job(OFFER)
    assert (job.company, job.source) == ("METRICA CONSULTING S.L.", "InfoJobs")
    assert job.url == "https://www.infojobs.net/madrid/qa-tester-manual-100-remoto/of-ia1b2c3"
    assert job.location == "Madrid, Madrid, Spain · Remote" and job.remote is True
    assert (job.salary_min, job.salary_max, job.salary_currency, job.salary_period) == (24000, 30000, "EUR", "year")
    assert job.contract == "employment" and "JIRA" in job.description and "3 años" in job.description
    assert job.published_at.year == 2026


def test_hybrid_offer_is_not_plainly_remote():
    job = InfoJobsSource()._job({**OFFER, "teleworking": {"id": 2, "value": "Teletrabajo posible"}})
    assert job.remote is None and location_work_mode(job.location) is False


def test_skips_what_is_not_software_qa():
    assert InfoJobsSource()._job({**OFFER, "title": "Mozo de almacén"}) is None


def test_field_helpers():
    assert _work_mode({"value": "Presencial"}) == "office"
    assert _contract({"value": "Autónomo"}) == "B2B" and _contract({"value": "Otros contratos"}) == ""
    assert _amount({"value": "1.800 €"}) == 1800 and _amount({"value": "Sin especificar"}) is None
    assert _period({"value": "Bruto/mes"}) == "month"


def test_without_credentials_the_source_says_so(monkeypatch, tmp_path):
    monkeypatch.delenv("INFOJOBS_CLIENT_ID", raising=False)
    monkeypatch.delenv("INFOJOBS_CLIENT_SECRET", raising=False)
    monkeypatch.setattr(infojobs, "SECRETS_PATH", tmp_path / "missing.toml")
    with pytest.raises(RuntimeError, match="INFOJOBS_CLIENT_ID"):
        InfoJobsSource().fetch()
    assert not InfoJobsSource().ready()
    monkeypatch.setenv("INFOJOBS_CLIENT_ID", "id")
    monkeypatch.setenv("INFOJOBS_CLIENT_SECRET", "secret")
    assert InfoJobsSource().ready()


def test_fetch_sends_basic_auth_and_telework_filter(monkeypatch):
    monkeypatch.setenv("INFOJOBS_CLIENT_ID", "id")
    monkeypatch.setenv("INFOJOBS_CLIENT_SECRET", "secret")
    calls = []

    class _Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"offers": [OFFER]}

    def fake_get(url, **kwargs):
        calls.append(kwargs)
        return _Response()

    monkeypatch.setattr(infojobs.requests, "get", fake_get)
    jobs = InfoJobsSource(queries=("QA", "tester")).fetch()
    assert len(jobs) == 1 and len(calls) == 2
    assert calls[0]["auth"] == ("id", "secret")
    assert calls[0]["params"]["teleworking"] == ["solo-teletrabajo", "teletrabajo-posible"]
