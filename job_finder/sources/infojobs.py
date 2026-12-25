"""InfoJobs (infojobs.net), Spain's largest job board, through its official API.

Spanish IT consultancies (Metrica Consulting and the like) post their remote QA roles
here and nowhere else. The API needs an app registered at developer.infojobs.net:
its Client ID and Client secret go in INFOJOBS_CLIENT_ID / INFOJOBS_CLIENT_SECRET
(environment, or .streamlit/secrets.toml locally). Without them the source is left out.

Each query reads its first page, newest first, from the last 7 days, only offers
that allow telework ("solo teletrabajo" or "teletrabajo posible").
"""

import os
import re
import tomllib
from datetime import datetime
from pathlib import Path

import requests

from .ats import JSON_HEADERS, software_qa_title
from .base import JobSource
from .web_utils import clean, infer_seniority, with_work_mode
from ..models import Job

SEARCH_URL = "https://api.infojobs.net/api/9/offer"
QUERIES = ("QA", "tester", "test engineer", "quality assurance", "test automation")
TELEWORKING = ("solo-teletrabajo", "teletrabajo-posible")
SECRETS_PATH = Path(".streamlit/secrets.toml")


def _credentials():
    client_id = os.environ.get("INFOJOBS_CLIENT_ID")
    secret = os.environ.get("INFOJOBS_CLIENT_SECRET")
    if (not client_id or not secret) and SECRETS_PATH.exists():
        stored = tomllib.loads(SECRETS_PATH.read_text(encoding="utf-8"))
        client_id = client_id or stored.get("INFOJOBS_CLIENT_ID")
        secret = secret or stored.get("INFOJOBS_CLIENT_SECRET")
    return (client_id, secret) if client_id and secret else None


def _value(field):
    """InfoJobs dictionary fields come as {"id": .., "value": ".."}."""
    return clean(str((field or {}).get("value") or "")) if isinstance(field, dict) else clean(str(field or ""))


def _work_mode(teleworking):
    value = _value(teleworking).lower()
    if "solo" in value or value in {"teletrabajo", "remoto"}:
        return "remote"
    if "posible" in value or "híbrid" in value or "hibrid" in value:
        return "hybrid"
    if "presencial" in value:
        return "office"
    return ""


def _contract(contract_type):
    value = _value(contract_type).lower()
    if "autónomo" in value or "autonomo" in value or "freelance" in value or "mercantil" in value:
        return "B2B"
    if value and "otros" not in value:
        return "employment"
    return ""


def _amount(field):
    """'30.000 €' -> 30000.0; Spanish thousands use a dot."""
    digits = re.sub(r"[^\d,]", "", _value(field)).split(",")[0]
    return float(digits) if digits else None


def _period(field):
    value = _value(field).lower()
    if "año" in value or "ano" in value:
        return "year"
    if "mes" in value:
        return "month"
    if "hora" in value:
        return "hour"
    return ""


def _published(text):
    try:
        return datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None


class InfoJobsSource(JobSource):
    name = "InfoJobs"

    def __init__(self, queries=QUERIES):
        self.queries = tuple(queries)

    def ready(self):
        return bool(_credentials())

    def fetch(self, known_urls=None):
        self.errors, self.candidates, self.skipped_known = [], 0, 0
        auth = _credentials()
        if not auth:
            raise RuntimeError("INFOJOBS_CLIENT_ID / INFOJOBS_CLIENT_SECRET not set "
                               "(register an app at developer.infojobs.net)")
        jobs, seen = [], set()
        for query in self.queries:
            try:
                response = requests.get(SEARCH_URL, headers=JSON_HEADERS, auth=auth, timeout=30, params={
                    "q": query, "teleworking": list(TELEWORKING), "sinceDate": "_7_DAYS",
                    "order": "updated-desc", "maxResults": 50})
                response.raise_for_status()
                entries = response.json().get("offers") or []
            except Exception as exc:  # one query down must not hide the others
                self.errors.append(f"{query}: {type(exc).__name__}: {exc}")
                continue
            self.candidates += len(entries)
            for entry in entries:
                job = self._job(entry)
                if job and job.url not in seen:
                    seen.add(job.url)
                    jobs.append(job)
        if self.queries and len(self.errors) == len(self.queries):
            raise RuntimeError(self.errors[0])
        self.parsed = len(jobs)
        return jobs

    def _job(self, entry):
        title = clean(entry.get("title") or "")
        if not software_qa_title(title):
            return None
        mode = _work_mode(entry.get("teleworking"))
        place = ", ".join(p for p in (clean(entry.get("city") or ""), _value(entry.get("province"))) if p)
        salary_min, salary_max = _amount(entry.get("salaryMin")), _amount(entry.get("salaryMax"))
        experience = _value(entry.get("experienceMin"))
        description = "\n".join(p for p in (clean(entry.get("requirementMin") or ""),
                                             f"Experiencia mínima: {experience}" if experience else "") if p)
        return Job(
            title=title,
            company=clean((entry.get("author") or {}).get("name") or ""),
            url=(entry.get("link") or "").split("?")[0],
            source=self.name,
            description=description,
            location=with_work_mode(f"{place}, Spain" if place else "Spain", mode),
            remote=True if mode == "remote" else (False if mode == "office" else None),
            contract=_contract(entry.get("contractType")),
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency="EUR" if salary_min or salary_max else "",
            salary_period=_period(entry.get("salaryPeriod")) if salary_min or salary_max else "",
            seniority=infer_seniority(title),
            published_at=_published(entry.get("published") or entry.get("updated")),
        )
