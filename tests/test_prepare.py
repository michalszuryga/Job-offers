import json

import pytest

from job_finder.blockers import find_blockers
from job_finder.models import Job
from job_finder.notify import build_summary
from job_finder.prepare import MEDIUM, STRONG, WEAK, build_email, judge, parse_reply, prepare, run
from job_finder.storage import JobStore
from job_finder.tailor_cv import ClaudeUnavailable, TailorResult

FACTS = {"candidate": {}, "facts": [{"id": "api", "text": "API testing"}, {"id": "sql", "text": "SQL"}]}


@pytest.mark.parametrize("text,label", [
    ("Fluent German (B2+ or higher) and English", "wymagany niemiecki"),
    ("Znajomość języka francuskiego – B1+", "wymagany francuski"),
    ("Knowledge of German is an advantage. Fluent English.", None),
    ("Access to language learning (English, German, Polish) via an app", None),
    ("in accordance with the Russian Labor Code", None),
    ("Praca hybrydowa w wymiarze 2 dni w tygodniu z biura w Lublinie", "dni w biurze"),
    ("Hybrid, 3 days per week from the client's office in Kraków", "dni w biurze"),
    ("wizyty w biurze we Wrocławiu, maksymalnie 1 raz w miesiącu", None),
    ("okazjonalne wizyty w biurze (max 2 razy w msc)", None),
    ("Tryb pracy: zdalnie z terytorium Polski / hybrydowo (do ustalenia)", None),
    ("Our partner is looking for a QA Lead based in Turkey. This is", "kraj spoza Polski"),
    ("Candidates must be based in Poland", None),
    ("Our partner is looking for a QA Lead based in Turkey. Applicants must reside in one of the eligible "
     "countries: Armenia, Croatia, Poland, Serbia or Turkey.", None),
    ("Must be based in Europe. Bachelor's degree", None),
])
def test_blockers_in_the_description(text, label):
    found = [what for what, _ in find_blockers({"title": "QA Engineer", "description": text})]
    assert found == ([label] if label else [])


def test_low_rate_is_flagged_only_when_comparable_to_b2b():
    rate = {"title": "QA", "salary_max": 85, "salary_currency": "PLN", "salary_period": "hour"}
    assert find_blockers(rate) == [("stawka do ok. 85 zł/h", "")]
    assert find_blockers({**rate, "salary_max": 120}) == []
    monthly = {"title": "QA", "salary_max": 14000, "salary_currency": "PLN", "salary_period": "month"}
    assert find_blockers({**monthly, "contract": "Umowa o pracę"}) == []
    assert find_blockers({**monthly, "contract": "B2B"})


def test_summary_email_shows_the_warning_and_escapes_it():
    row = {"title": "QA", "company": "A", "url": "https://x.pl/1", "score": 50,
           "description": "Fluent German <b>required</b> at C1"}
    _, text, html = build_summary([row], None)
    assert "⛔ wymagany niemiecki" in text and "⛔ wymagany niemiecki" in html
    assert "<b>required" not in html


def test_offers_with_a_warning_come_last_and_never_lead_the_subject():
    def row(n, score, description=""):
        return {"title": f"QA{n}", "company": "A", "url": f"https://x.pl/{n}", "score": score, "description": description}
    blocked, good = row(1, 90, "Fluent German at C1"), row(2, 40)
    subject, text, _ = build_summary([blocked, good], None)
    assert "40 pkt QA2" in subject and text.index("QA2") < text.index("QA1")
    assert "90 pkt QA1" in build_summary([blocked], None)[0]  # nothing better to name


def _req(covered, facts=("api",), core=True):
    return {"text": f"r-{covered}", "core": core, "covered": covered, "facts": list(facts)}


@pytest.mark.parametrize("requirements,blocker,verdict", [
    ([_req("yes")] * 3, "", STRONG),
    ([_req("yes")] * 2, "", MEDIUM),  # says too little
    ([_req("yes"), _req("no", ())], "", MEDIUM),
    ([_req("no", ()), _req("no", ()), _req("yes")], "", WEAK),
    ([_req("yes"), _req("yes")], "wymagany niemiecki", WEAK),
    ([_req("yes", ("made-up",)), _req("yes", ())], "", WEAK),  # a fact that isn't in the bank covers nothing
    ([], "", MEDIUM),  # the offer lists none
])
def test_verdict_is_counted_from_known_facts(requirements, blocker, verdict):
    assert judge({"requirements": requirements, "blocker": blocker}, FACTS)["verdict"] == verdict


def test_a_junior_role_is_never_strong():
    assert judge({"requirements": [_req("yes")] * 3}, FACTS, title="Junior QA Tester")["verdict"] == MEDIUM


def test_parse_reply_takes_the_json_out_of_a_fence():
    assert parse_reply('```json\n{"requirements": []}\n```') == {"requirements": []}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("SMTP_USER", raising=False)
    (tmp_path / "facts.yaml").write_text(json.dumps(FACTS))
    store = JobStore(str(tmp_path / "jobs.db"))
    for n, (title, text) in enumerate([("QA one", "API testing"), ("QA two", "SQL"), ("QA with German", "API")]):
        store.upsert(Job(title=title, company=f"C{n}", url=f"https://x.pl/{n}", source="s", description=text, score=90 - n))
    return store, tmp_path


def _cv(offer, base_dir=None, model=None):
    pdf = base_dir / f"{offer['title']}.pdf"
    pdf.write_bytes(b"%PDF")
    return TailorResult(pdf, pdf, pdf, "")


def test_prepare_judges_each_offer_once_and_builds_a_cv_for_strong_ones(setup):
    store, folder = setup
    asked = []

    def claude(prompt, model=None):
        asked.append(prompt)
        good = "Title: QA one" in prompt
        return json.dumps({"requirements": [_req("yes") if good else _req("no", ())] * 3, "project": "bank", "message": "Hi"})

    results = list(prepare(store, base_dir=folder, runner=claude, make_cv=_cv, log=lambda m: None))
    assert [a["verdict"] for _, a, _ in results] == [STRONG, WEAK, WEAK]
    assert len(asked) == 2  # a required language needs no question
    assert list(prepare(store, base_dir=folder, runner=claude, make_cv=_cv, log=lambda m: None)) == []
    subject, text, html, attachments = build_email(results, "https://app.example/")
    assert "1 mocna oferta" in subject and [p.name for p in attachments] == ["QA one.pdf"]
    assert "QA two" not in text and "mark=applied" in html


def test_finished_offers_survive_a_usage_limit(setup):
    store, folder = setup
    calls = []

    def claude(prompt, model=None):
        calls.append(prompt)
        if len(calls) > 1:
            raise ClaudeUnavailable("limit")
        return json.dumps({"requirements": [_req("yes")] * 3})

    printed = []
    with pytest.raises(SystemExit):
        run(store, base_dir=folder, runner=claude, make_cv=_cv, log=printed.append)
    assert any("1 mocna oferta" in line for line in printed)
    assert len(store.offers_to_analyze(2, 10)) == 2


def test_same_project_by_another_agency_gets_no_cv(setup):
    store, folder = setup
    store.save_ai_analysis("https://x.pl/0", {"project": "energy, Wrocław"})
    with store._connect() as conn:
        store._exec(conn, "UPDATE jobs SET application_status='APPLIED', applied_at=CURRENT_TIMESTAMP WHERE external_id=?",
                    ("https://x.pl/0",))
    reply = json.dumps({"requirements": [_req("yes")] * 3, "same_as": "P1"})
    offer, analysis, cv = next(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=lambda m: None))
    assert analysis["same_as"] == "QA one — C0" and cv is None
