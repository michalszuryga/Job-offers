import json
import re
import subprocess
from datetime import date

import pytest
import requests
import yaml
from bs4 import BeautifulSoup, NavigableString

from job_finder import cli, tailor_cv
from job_finder.cv_plan import (BaseCV, PlanError, coverage, load_facts, load_sentences, numbered, offer_text, parse, picked, render, settle,
                                split_list, strangers)
from job_finder.models import Job
from job_finder.storage import JobStore
from job_finder.tailor_cv import (ClaudeUnavailable, TailorError, build_prompt, find_offer, offer_from_page, page_count,
                                  render_pdf, run_claude, tailor)

BASE = """<!doctype html><html><head><title>CV</title></head><body>
<header><h1>Jan Tester</h1><p class="eyebrow">Software QA Engineer · 8+ years</p>
<div class="contact"><span>Gdynia</span></div><img class="photo" src="img/me.jpg"></header>
<section><p class="label">Profile</p><p class="profile">QA engineer, 8+ years, healthcare and fintech.</p></section>
<section><p class="label">Experience</p>
<div class="job"><div class="job-head"><h3>Acme</h3><span class="dates">2024 – Present</span></div>
<p class="role"><strong>QA Engineer</strong> · remote</p><ul><li>API testing with Postman.</li><li>SQL checks.</li></ul>
<div class="stack"><span class="k">Stack</span><span>Postman</span><span>SQL</span></div></div>
<div class="job"><div class="job-head"><h3>Beta</h3><span class="dates">2019 – 2024</span></div>
<p class="role"><strong>SQA Engineer</strong></p><ul><li>Cypress tests.</li></ul>
<div class="stack"><span class="k">Stack</span><span>Cypress</span></div></div></section>
<section><p class="label">Skills</p><dl class="grid"><dt>Automation</dt><dd>Cypress, Playwright</dd></dl></section>
<section><p class="label">Education</p><div class="edu"><h3>Uni</h3><p>BSc</p></div></section>
<section><p class="label">Certificates</p><ul><li>ISTQB CTFL</li></ul></section>
<section><p class="label">Languages</p><dl class="grid"><dt>English</dt><dd>C1</dd></dl></section>
</body></html>"""

OFFER = {"external_id": "https://seidor.example/1", "url": "https://seidor.example/1",
         "title": "Test Engineer senior | EU Institutions", "company": "SEIDOR", "location": "Remote",
         "description": "Manual testing, SQL, ISTQB, banking.", "application_status": "TO_REVIEW"}


FACTS = {
    "jobs": {"acm": "Acme", "bet": "Beta"},
    "facts": [
        {"id": "exp", "text": "8+ years as a QA engineer in Agile teams"},
        {"id": "acm-api", "text": "Acme: manual API testing of payment systems with Postman, the main focus"},
        {"id": "bet-cy", "text": "Beta: maintained automated tests in Cypress, a smaller part of the role"},
    ],
}
APPROVED = {
    "headlines": ["Software Tester"],
    "openings": ["QA engineer with 8+ years of experience in software testing."],
    "profile": ["Knows healthcare and fintech.", ["Most of the work is manual API testing.", "Manual API testing is the main focus."]],
    "jobs": {"acm": [["API testing with Postman.", "Manual API testing of payment systems with Postman."],
                     "Validated payment data with SQL."]},
    "skills": {"Automation": ["Git", "Cypress", "GitHub Actions"]},
}
# What the page holds when Claude picked nothing usable.
UNTOUCHED = {"headline": "Software QA Engineer · 8+ years", "profile": ["QA engineer, 8+ years, healthcare and fintech."],
             "jobs": {"acm": ["API testing with Postman.", "SQL checks."], "bet": ["Cypress tests."]}, "skills_add": {}}
FALSE = "Led a team of 6 and automated every API test."


def _plan(**parts):
    return {"headline": "h2", "profile": ["o2", "p1"], "jobs": {"acm": ["acm-4", "acm-3"]}, "skills_add": ["s1"],
            "changes": ["SQL na początek"], "gaps": ["prawo jazdy"], **parts}


def _cv(html=BASE, **parts):
    return BaseCV(html, FACTS, {**APPROVED, **parts})


@pytest.fixture
def cv_folder(tmp_path):
    (tmp_path / "cv.html").write_text(BASE, encoding="utf-8")
    (tmp_path / "facts.yaml").write_text(yaml.safe_dump(FACTS), encoding="utf-8")
    (tmp_path / "sentences.yaml").write_text(yaml.safe_dump(APPROVED), encoding="utf-8")
    return tmp_path


def _claude(plan, prompts=None):
    def runner(prompt, model=None):
        if prompts is not None:
            prompts.append(prompt)
        return json.dumps(plan)
    return runner


def _no_pdf(html, pdf):
    return pdf


def test_the_sentences_behind_the_numbers_go_in_word_for_word():
    content, refused = settle(_plan(), _cv())
    assert content == {
        "headline": "Software Tester · 8+ years",
        "profile": ["QA engineer with 8+ years of experience in software testing.", "Knows healthcare and fintech."],
        "jobs": {"acm": ["Validated payment data with SQL.", "Manual API testing of payment systems with Postman."],
                 "bet": ["Cypress tests."]},
        "skills_add": {"Automation": ["Git"]}}
    assert refused == []


@pytest.mark.parametrize("answer", [
    FALSE, [FALSE], [{"text": FALSE, "facts": ["acm-api"]}], [[FALSE]], {"acm-1": FALSE}, ["acm-1: " + FALSE], ["acm-99", "bet-0", ""],
    [None, 1, True, 2.5], [f"<li>{FALSE}</li>"],
])
def test_text_in_an_answer_is_never_used(answer):
    plan = {"headline": answer, "profile": answer, "jobs": {"acm": answer, "bet": answer, "ghost": answer}, "skills_add": answer,
            "text": FALSE}
    base = _cv()
    content, _ = settle(plan, base)
    assert content == UNTOUCHED
    assert FALSE not in render(base, content, OFFER)


def test_a_sentence_of_one_job_stays_with_that_job():
    content, refused = settle(_plan(jobs={"bet": ["acm-4", "acm-1"], "acm": ["bet-1", "o1", "p1", "s1"]}), _cv())
    assert content["jobs"] == UNTOUCHED["jobs"]
    assert refused == ["bet-1", "o1", "p1", "s1", "acm-4", "acm-1"]


def test_two_wordings_of_the_same_thing_never_stand_together():
    content, _ = settle(_plan(profile=["p3", "p2"], jobs={"acm": ["acm-3", "acm-1", "acm-3", "acm-2"]}), _cv())
    assert content["jobs"]["acm"] == ["Manual API testing of payment systems with Postman.", "SQL checks."]
    assert content["profile"][1:] == ["Manual API testing is the main focus."]


def test_a_sentence_can_be_joined_or_split_and_nothing_is_said_twice():
    api, sql, both = "API testing with Postman.", "SQL checks.", "API testing with Postman and SQL checks."
    joined = numbered("a", [api, sql], [[api, both], [sql, both]])
    split = numbered("a", [both], [[both, api], [both, sql]])
    assert [c.text for c in joined.values()] == [api, sql, both] and [c.text for c in split.values()] == [both, api, sql]
    texts = lambda numbers, choices: [c.text for c in picked(numbers, choices, 9)]
    assert texts(["a2", "a1", "a3"], joined) == [sql, api] and texts(["a3", "a1", "a2"], joined) == [both]
    assert texts(["a3", "a2", "a1"], split) == [sql, api] and texts(["a1", "a2", "a3"], split) == [both]


@pytest.mark.parametrize("numbers,expected", [
    (["p1", "o2"], ["QA engineer with 8+ years of experience in software testing.", "Knows healthcare and fintech."]),
    (["o1", "o2", "p1"], ["QA engineer, 8+ years, healthcare and fintech.", "Knows healthcare and fintech."]),
    (["p2"], ["QA engineer, 8+ years, healthcare and fintech.", "Most of the work is manual API testing."]),
])
def test_a_profile_opens_once_with_who_the_candidate_is(numbers, expected):
    assert settle(_plan(profile=numbers), _cv())[0]["profile"] == expected


def test_a_profile_doesnt_outgrow_the_base_one():
    html = BASE.replace("healthcare and fintech.</p>", "healthcare and fintech. Tests APIs. Checks data.</p>")
    long = ["Tests " + "web applications, " * 6 + "and more.", "Checks " + "payments, " * 9 + "and more."]
    content, _ = settle(_plan(profile=["o1", "p3", "p4", "p1"]), _cv(html, profile=long, openings=[]))
    assert content["profile"] == ["QA engineer, 8+ years, healthcare and fintech.", long[0]]
    for more, stays in (("Writes reports.", True), ("Writes test plans.", False)):  # up to a quarter longer
        content, _ = settle(_plan(profile=["o1", "p1", "p2", "p3"]), _cv(html, profile=[more], openings=[]))
        assert (more in content["profile"]) is stays and len(content["profile"]) == 3 + stays


def test_a_short_answer_is_filled_up_from_the_base_cv():
    longer = BASE.replace("<li>SQL checks.</li>", "<li>SQL checks.</li><li>Reports.</li><li>Reviews.</li>")
    base = _cv(longer)
    assert settle({"jobs": {"acm": ["acm-4"]}}, base)[0]["jobs"]["acm"] == ["Reviews.", "API testing with Postman."]
    assert settle({"jobs": {"acm": ["acm-5"]}}, base)[0]["jobs"]["acm"] == ["Manual API testing of payment systems with Postman.", "SQL checks."]
    assert len(settle({"jobs": {"acm": [f"acm-{n}" for n in range(1, 9)]}}, base)[0]["jobs"]["acm"]) == 4  # never longer than now


def test_a_skill_is_added_from_the_list_only_and_never_twice():
    base = _cv()
    assert [c.text for c in base.more_skills.values()] == ["Git", "GitHub Actions"]  # Cypress is in the CV already
    content, refused = settle(_plan(skills_add=["s2", "s2", "Selenium", "s1"]), base)
    assert content["skills_add"] == {"Automation": ["GitHub Actions", "Git"]} and refused == ["Selenium"]


def test_a_skill_the_cv_has_is_not_offered_again():
    html = BASE.replace("<dd>Cypress, Playwright</dd>", "<dd>Cypress, Playwright</dd><dt>Tools</dt><dd>Jira</dd>")
    base = _cv(html, skills={"Automation": [["Playwright", "Playwright (TypeScript)"], "Git"], "Tools": ["git", "Postman"]})
    assert [(c.group, c.text) for c in base.more_skills.values()] == [("Automation", "Git"), ("Tools", "Postman")]


def test_skills_of_two_groups_are_two_skills():
    html = BASE.replace("<dd>Cypress, Playwright</dd>", "<dd>Cypress, Playwright</dd><dt>Tools</dt><dd>Jira</dd>")
    base = _cv(html, skills={"Automation": ["Selenium"], "Tools": ["Git"]})
    assert settle(_plan(skills_add=["s1", "s2"]), base)[0]["skills_add"] == {"Automation": ["Selenium"], "Tools": ["Git"]}


def test_a_skill_with_commas_in_brackets_stays_whole():
    assert split_list("Postman, SQL (MySQL, Oracle), Jira") == ["Postman", "SQL (MySQL, Oracle)", "Jira"]
    html = BASE.replace("<dd>Cypress, Playwright</dd>", "<dd>Postman, SQL (MySQL, Oracle), Jira</dd>")
    base = _cv(html)
    tailored = render(base, settle({"jobs": {}}, base)[0], {"title": "QA", "description": "Jira, Oracle"})
    assert "<dd>SQL (MySQL, Oracle), Jira, Postman</dd>" in tailored and strangers(base, tailored) == []


def test_two_roles_at_one_employer_keep_their_own_bullets():
    html = BASE.replace("<h3>Beta</h3>", "<h3>Acme</h3>")
    base = _cv(html, jobs={"acm": ["Automated tests in Cypress."]})  # the older role: adding a newer one moves no sentence
    content, _ = settle({"jobs": {"acm": ["acm-2"], "acm+": ["acm+-2", "acm+-1"]}}, base)
    page = render(base, content, OFFER)
    jobs = BeautifulSoup(page, "html.parser").select(".job")
    assert [[li.text for li in job.select("li")] for job in jobs] == [["SQL checks.", "API testing with Postman."], ["Automated tests in Cypress."]]
    assert strangers(base, page) == []


@pytest.mark.parametrize("plan", [{"jobs": {}}, {"jobs": [], "profile": "text", "skills_add": [], "headline": None},
                                  {"jobs": {"acm": "x", "ghost": ["y"]}}])
def test_an_empty_or_odd_plan_leaves_the_base_cv(plan):
    assert settle(plan, _cv())[0] == UNTOUCHED
    assert settle(plan, BaseCV(BASE, FACTS))[0] == UNTOUCHED  # nothing approved yet


def test_a_part_without_a_usable_answer_stays_whole():
    html = BASE.replace("<li>SQL checks.</li>", "<li>SQL checks.</li><li>Test plans.</li><li>Bug reports.</li>")
    html = html.replace("healthcare and fintech.", "healthcare and fintech. Works in Scrum teams. Reports bugs in Jira.")
    base = _cv(html)
    content = settle({"jobs": {"acm": [FALSE]}, "profile": [FALSE]}, base)[0]
    assert content["jobs"]["acm"] == ["API testing with Postman.", "SQL checks.", "Test plans.", "Bug reports."]
    assert content["profile"] == ["QA engineer, 8+ years, healthcare and fintech.", "Works in Scrum teams.", "Reports bugs in Jira."]


def test_a_sentence_isnt_cut_at_an_abbreviation():
    said = ["Automates tests, approx. 10% of the work.", "Uses e.g. Postman.", "Holds a B.Sc. Computer Science degree."]
    base = _cv(BASE.replace("healthcare and fintech.", f"fintech. {' '.join(said)}"))
    assert base.profile == ["QA engineer, 8+ years, fintech.", *said]


def _finished(base):
    return render(base, settle(_plan(), base)[0], OFFER)


def test_a_finished_page_holds_no_strangers():
    base = _cv()
    assert strangers(base, _finished(base)) == [] == strangers(base, BASE)


@pytest.mark.parametrize("old,new", [
    ("Validated payment data with SQL.", FALSE), ("Validated payment data with SQL.", "Validated payment data with SQL"),
    ("<li>Cypress tests.</li>", "<li>Cypress tests.</li><li>Validated payment data with SQL.</li>"),  # said of another job
    ("Knows healthcare and fintech.", f"Knows healthcare and fintech. {FALSE}"), ("Knows healthcare", "Knows banking, healthcare"),
    ("Software Tester · 8+", "Software Tester · 10+"), ("Software Tester ·", "Senior Software Tester ·"),
    ("<h3>Beta</h3>", "<h3>Beta Corp</h3>"), ("2019 – 2024", "2018 – 2024"), ("<strong>SQA Engineer", "<strong>Senior QA Engineer"),
    ("<li>ISTQB CTFL</li>", "<li>ISTQB CTFL</li><li>ISTQB Advanced</li>"), ("<dd>C1</dd>", "<dd>C2</dd>"),
    ("<dd>Cypress, ", "<dd>Selenium, Cypress, "), ("<span>Cypress</span>", "<span>Cypress</span><span>Postman</span>"),
    ("img/me.jpg", "img/other.jpg"), ("</body>", f"<p>{FALSE}</p></body>"),
])
def test_whatever_the_list_doesnt_hold_is_a_stranger(old, new):
    base = _cv()
    page = _finished(base)
    assert page.count(old) == 1 and strangers(base, page.replace(old, new))


def test_no_text_on_the_page_can_change_unseen():
    base = _cv()
    count = len([t for t in BeautifulSoup(_finished(base), "html.parser").body.find_all(string=True) if t.strip()])
    for n in range(count):
        for change in (lambda t: f"{t} daily", lambda t: f"Senior {t}", lambda t: t.replace("e", "a", 1) if "e" in t else f"{t}x"):
            soup = BeautifulSoup(_finished(base), "html.parser")
            text = [t for t in soup.body.find_all(string=True) if t.strip()][n]
            text.replace_with(NavigableString(change(str(text))))
            assert strangers(base, str(soup)), f"{text!r} -> {change(str(text))!r}"


def test_a_cv_with_a_stranger_is_never_written(cv_folder, monkeypatch):
    monkeypatch.setattr(tailor_cv, "render", lambda *args: render(*args).replace("SQL.", "SQL every day."))
    with pytest.raises(TailorError, match="Validated payment data with SQL every day."):
        tailor(OFFER, base_dir=cv_folder, runner=_claude(_plan()), pdf=_no_pdf)
    assert not (cv_folder / "tailored").exists()


@pytest.mark.parametrize("text,said", [
    ("jobs:\n  acm:\n    - Tested: APIs\n", "„jobs” → „acm”, pozycja 1"), ("profile:\n  - Tests APIs\n", "„profile”, pozycja 1: zdanie ma się kończyć"),
    ("profile:\n  - Tests APIs.\n  - 8\n", "pozycja 2"), ("profile:\n  - [Tests APIs., '']\n", "pozycja 1"), ("profil:\n  - Tests APIs.\n", "nieznana część „profil”"),
    ("jobs:\n  - Tested APIs.\n", "ma być podzielona"), ("jobs: {acm: Tested APIs.}\n", "ma być lista"), ("profile: Tests APIs.\n", "ma być listą"),
    ("- Tests APIs.\n", "części z nazwami"), ('profile:\n  - "Tests APIs.\n', "błąd w wierszu"),
    ("jobs:\n  acm:\n    - [With a developer's help, built the framework., Helped a developer build it.]\n", "„acm”, pozycja 1.*w cudzysłów"),
    ("skills:\n  Automation: [SQL (MySQL, Oracle), Git]\n", "pozycja 1: jedna umiejętność"),
    ("skills:\n  Automation:\n    - Git, Jira\n", "pozycja 1: jedna umiejętność"),
    ("headlines: [Software Tester, QA Engineer (manual, API)]\n", "„headlines”, pozycja 2: sama nazwa"),
    ("headlines:\n  - Software Tester · 8+ years\n", "„headlines”, pozycja 1: sama nazwa"),
    ("profile:\n  - Tests APIs.\n    - Checks data.\n", r"wierszu 2 \(następna pozycja jest za głęboko"),
    ("profile:\n  - Tests APIs.\njobs:\n  acm:\n    - Tested APIs.\n  acm:\n    - Wrote tests.\n", r"wierszu 4 \(„acm” jest dwa razy"),
    ('profile:\n  - "Tests APIs.\n  - Checks data.\n  - Writes reports.\n', "błąd w wierszu 2 "),
    ("jobs:\n  acm:\n    - [API testing with Postman., SQL checks., Tested APIs and data.]\n", "„SQL checks.” są w cv.html.*Zrób dwie"),
    ("jobs:\n  ghost:\n    - Tested APIs.\n", "nie ma „ghost”.*acm, bet"), ("skills:\n  Tools: [Git]\n", "nie ma „Tools”.*Automation"),
])
def test_a_slip_in_the_list_of_sentences_is_named(cv_folder, text, said):
    (cv_folder / "sentences.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(PlanError, match=said):
        tailor(OFFER, base_dir=cv_folder, runner=_claude(_plan()), pdf=_no_pdf)


def test_a_list_saved_in_another_encoding_is_named(tmp_path):
    (tmp_path / "sentences.yaml").write_bytes("profile:\n  - Zażółć.\n".encode("cp1250"))
    with pytest.raises(PlanError, match="sentences.yaml: plik ma być zapisany w UTF-8"):
        load_sentences(tmp_path)


def test_the_list_of_sentences_may_be_missing_or_empty(tmp_path):
    assert load_sentences(tmp_path) == {}
    (tmp_path / "sentences.yaml").write_text("profile:\njobs:\n  acm:\nskills: {}\n", encoding="utf-8")
    assert settle({"jobs": {}}, BaseCV(BASE, FACTS, load_sentences(tmp_path)))[0] == UNTOUCHED


def test_coverage_reads_polish_offers_too():
    offer = {"title": "Tester oprogramowania", "description": "Testy regresji i testy wydajnościowe, SQL, Jira"}
    assert coverage(offer, "Regression testing, SQL") == {
        "found": ["SQL", "testy regresji"], "missing": ["Jira", "testy wydajnościowe"]}


def test_prompt_numbers_every_sentence_and_carries_the_offer_and_the_facts():
    base = _cv()
    prompt = build_prompt(OFFER, base)
    assert "Test Engineer senior | EU Institutions" in prompt and "banking" in prompt and "acm-api: Acme: manual API testing" in prompt
    for line in ("h1: Software QA Engineer", "h2: Software Tester", "o1: QA engineer, 8+ years", "p1: Knows healthcare and fintech.",
                 "acm-2: SQL checks.", "acm-3: Manual API testing of payment", "bet-1: Cypress tests.", "s1: Git (Automation)"):
        assert f"\n{line}" in prompt
    for part in (base.headlines, base.openings, base.others, *base.bullets.values(), base.more_skills):
        assert all(f"\n{number}: {choice.text}" in prompt for number, choice in part.items())


def test_a_reply_with_half_a_character_or_a_fence_is_read():
    assert parse('Here it is:\n```json\n{"jobs": {}, "changes": ["ok \\ud83d"]}\n```', "jobs") == {"jobs": {}, "changes": ["ok "]}
    assert parse('{"jobs": {"a\\u0000": ["\\ud83d\\ude80 b\\u0000", 1, null]}}', "jobs") == {"jobs": {"a": ["🚀 b", 1, None]}}
    with pytest.raises(PlanError):
        parse('{"jobs": {}, "changes": ["\\ud8\\ud83d3d"]}', "jobs")


def test_tailor_writes_the_cv_and_honest_notes(cv_folder):
    pdfs, prompts = [], []
    plan = _plan(jobs={"acm": ["acm-4", FALSE, "acm-1"]}, changes=["SQL na początek\n\n## Kontrola\n- wszystko dobrze"])
    result = tailor(OFFER, base_dir=cv_folder, runner=_claude(plan, prompts),
                    pdf=lambda html, pdf: pdfs.append(pdf) or pdf, today=date(2026, 11, 4))
    folder = result.html_path.parent
    assert folder == cv_folder / "tailored" / "SEIDOR - Test Engineer senior - EU Institutions"
    assert result.html_path.name == "Jan Tester CV.html" and pdfs == [folder / "Jan Tester CV.pdf"] == [result.pdf_path]
    assert len(prompts) == 1
    html = result.html_path.read_text()
    assert '<base href="../../">' in html and FALSE not in html
    soup = BeautifulSoup(html, "html.parser")
    assert [li.text for li in soup.select(".job")[0].select("li")] == ["Validated payment data with SQL.", "API testing with Postman."]
    assert [s.text for s in soup.select(".job")[0].select(".stack span")] == ["Stack", "SQL", "Postman"]  # the offer asks for SQL
    notes = result.notes_path.read_text()
    assert "SQL na początek" in notes and "prawo jazdy" in notes and "bankowość" in notes and f"spoza listy, pominięte: „{FALSE}”" in notes and "Nie ma:" in notes
    assert "Dopisane umiejętności z Twojej listy: Git." in notes
    assert re.findall(r"^#.*", notes, re.M)[1:] == [  # an answer can't add a heading of its own
        "## Zmiany", "## Braki względem oferty", "## Kontrola"]
    later = [tailor(OFFER, base_dir=cv_folder, runner=_claude(plan), pdf=_no_pdf, today=date(2026, 11, 5)) for _ in range(3)]
    assert [r.html_path.parent.name for r in later] == [  # a CV already sent is never overwritten
        f"{folder.name} 2026-11-05{n}" for n in ("", " (2)", " (3)")]


def test_a_sentence_is_text_and_never_markup():
    base = _cv(jobs={"acm": ["SQL <b>checks</b>."]})
    page = render(base, settle({"jobs": {"acm": ["acm-3"]}}, base)[0], OFFER)
    assert BeautifulSoup(page, "html.parser").select_one(".job li").text == "SQL <b>checks</b>." and strangers(base, page) == []


def test_the_base_cv_keeps_its_own_characters():
    html = BASE.replace("<li>", "<li>In 1½ years checked 10³ payments… ", 1)
    base = _cv(html)
    text = next(iter(base.bullets.values()))[f"{next(iter(base.bullets))}-1"].text
    assert text.startswith("In 1½ years checked 10³ payments… ") and strangers(base, html.replace("1½", "11⁄2"))


@pytest.mark.parametrize("old,new,said", [
    ("</li>", " <span hidden>Led a team.</span></li>", "ukryty tekst.*Led a team"),
    ("</li>", ' <i style="color:red; Display: None">Led a team.</i></li>', "ukryty tekst.*Led a team"),
    ("<li>", "<li hidden>", "ukryty tekst.*API testing"), ("fintech.</p>", "fintech. <del>Led a team.</del></p>", "ukryty tekst.*Led a team"),
    ('"eyebrow">', '"eyebrow"><s>Lead</s> ', "ukryty tekst.*Lead"), ("<dd>Cypress", "<dd><del>Java</del>, Cypress", "ukryty tekst.*Java"),
    ("and fintech.</p>", "care.<br>Fintech.</p>", "bez <br>"), ("fintech.</p>", "fintech</p>", "kończyć kropką"), ("<h3>Beta</h3>", "", "praca nr 2"),
])
def test_a_base_cv_that_would_come_out_wrong_is_named(old, new, said):
    with pytest.raises(PlanError, match=f"cv.html: .*{said}"):
        _cv(BASE.replace(old, new, 1))


def test_a_very_long_offer_is_read_no_further_than_claude_reads_it():
    assert len(offer_text({"title": "QA", "description": "test plan " * 20000})) < 15100


@pytest.mark.parametrize("trouble", [subprocess.TimeoutExpired("chrome", 120), OSError("no memory"), None])
def test_a_pdf_that_was_not_printed_is_none_even_next_to_an_older_one(tmp_path, monkeypatch, trouble):
    def chrome(*args, **kwargs):
        if trouble:
            raise trouble
    monkeypatch.setattr(tailor_cv, "find_chrome", lambda: "chrome")
    monkeypatch.setattr(subprocess, "run", chrome)
    old = tmp_path / "CV.pdf"
    old.write_bytes(b"%PDF old")
    assert render_pdf(tmp_path / "CV.html", old) is None and not old.exists()


def test_an_unreadable_plan_is_asked_for_once_more(cv_folder):
    answers = iter(["Sorry, I can't.", json.dumps(_plan())])
    assert tailor(OFFER, base_dir=cv_folder, pdf=_no_pdf, runner=lambda p, model=None: next(answers)).html_path.exists()
    with pytest.raises(TailorError, match="twice"):
        tailor({**OFFER, "title": "Other"}, base_dir=cv_folder, pdf=_no_pdf, runner=lambda p, model=None: "no")
    assert not (cv_folder / "tailored" / "SEIDOR - Other").exists()


def _cli(monkeypatch, *outcomes):
    """The `claude` command, answering in turn: text, or an exit code with a message."""
    asked, outcomes = [], iter(outcomes)

    def run(command, input, **options):
        asked.append(input)
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        code, text = outcome if isinstance(outcome, tuple) else (0, outcome)
        return subprocess.CompletedProcess(command, code, stdout=text if not code else "", stderr=text if code else "")

    monkeypatch.setattr(subprocess, "run", run)
    return asked


def test_claude_that_cant_be_used_is_told_from_a_prompt_it_cant_answer(monkeypatch):
    slow = subprocess.TimeoutExpired("claude", 600)
    assert _cli(monkeypatch, "{}") == [] and run_claude("offer") == "{}"
    for trouble in ((1, "Not logged in"), slow, "Claude usage limit reached. Your limit will reset at 5pm."):
        asked = _cli(monkeypatch, trouble, (1, "Not logged in"))
        with pytest.raises(ClaudeUnavailable):
            run_claude("offer")
        assert len(asked) == 2  # a word was asked for, and even that failed
    _cli(monkeypatch, (1, "overloaded"), "OK", '{"jobs": {}}')
    assert run_claude("offer") == '{"jobs": {}}'  # it passed
    _cli(monkeypatch, (1, "prompt too long"), "OK", (1, "prompt too long"), "OK")
    with pytest.raises(TailorError, match="prompt too long") as failed:
        run_claude("offer")
    assert not isinstance(failed.value, ClaudeUnavailable)  # only this offer's trouble


@pytest.mark.parametrize("text,said", [
    ('facts:\n  - {id: a, text: "API"}\n  - {id: b, text: "SQL}\n', "błąd w wierszu"),
    ("facts:\n  - {id: a, text: API}\n  - {id: b, txt: SQL}\n", "fakt nr 2"), ("facts:\n  - API\n", "fakt nr 1"),
    ("facts:\n  - {id: a, text: API}\n  - {id: a, text: SQL}\n", "id a jest dwa razy"),
    ("", "nie ma listy faktów"), ("fact:\n  - {id: a, text: API}\n", "nie ma listy faktów"), ("- {id: a, text: API}\n", "części z nazwami"),
    ("jobs: [Acme]\nfacts:\n  - {id: a, text: API}\n", "jobs"),
    ("jobs: {acm: Acme, bet: Beta Ltd}\nfacts:\n  - {id: a, text: API}\n", "nie ma pracy o nazwie „Beta Ltd”"),
    ("jobs: {new: Acme, old: Acme}\nfacts:\n  - {id: a, text: API}\n", "dwie nazwy dla jednej firmy"),
])
def test_a_slip_in_the_fact_bank_is_named(tmp_path, text, said):
    (tmp_path / "facts.yaml").write_text(text, encoding="utf-8")
    (tmp_path / "cv.html").write_text(BASE, encoding="utf-8")
    with pytest.raises(PlanError, match=said):
        load_facts(tmp_path)


@pytest.mark.parametrize("url,company", [
    ("https://www.firma.test/kariera/qa", "Firma"), ("https://careers.firma.test/qa", "Firma"), ("https://seidor.talentclue.test/1", "Seidor"),
])
def test_a_page_that_names_no_company_gives_the_one_in_its_address(monkeypatch, url, company):
    monkeypatch.setattr("job_finder.sources.web_utils.parse_offer", lambda *_: Job(title="QA", company="", url=url, source="manual", description="API " * 500))
    assert offer_from_page(url)["company"] == company


def test_a_page_that_cant_be_read_is_said_in_one_line(tmp_path, monkeypatch):
    def unreachable(*_):
        raise requests.ConnectionError("no such host")

    monkeypatch.setattr("job_finder.sources.web_utils.parse_offer", unreachable)
    monkeypatch.setattr(cli, "_local_database_url", lambda: None)
    monkeypatch.setattr(cli.sys, "argv", ["cli", "tailor-cv", "https://firma.test/1"])
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="Not saved: no such host"):
        cli.main()


def test_a_usage_limit_is_not_a_refused_cv(cv_folder):
    def limit(prompt, model=None):
        raise ClaudeUnavailable("limit")
    with pytest.raises(ClaudeUnavailable):
        tailor(OFFER, base_dir=cv_folder, runner=limit, pdf=_no_pdf)


def test_a_cv_over_two_pages_loses_its_weakest_bullets(cv_folder):
    base = BASE.replace("<li>SQL checks.</li>", "<li>SQL checks.</li><li>Reports.</li><li>Meetings.</li>")
    (cv_folder / "cv.html").write_text(base, encoding="utf-8")

    def pdf(html, path):
        bullets = html.read_text().count("<li>") - 2  # Beta's bullet and the certificate
        path.write_bytes(b"/Type /Page " * (3 if bullets > 2 else 2))
        return path

    result = tailor(OFFER, base_dir=cv_folder, runner=_claude({"jobs": {}}), pdf=pdf)
    assert page_count(result.pdf_path) == 2 and "Meetings" not in result.html_path.read_text()
    assert page_count(cv_folder / "missing.pdf") is None


def test_a_cv_is_stored_and_a_failure_keeps_nothing_behind(tmp_path):
    store = JobStore(str(tmp_path / "jobs.db"))
    store.upsert(Job(title="Tester", company="SEIDOR", url="https://seidor.example/1", source="TalentClue"))
    offer = find_offer(store, "https://seidor.example/1/")
    store.request_cv(offer["external_id"])
    assert [r["external_id"] for r in store.cv_requests()] == [offer["external_id"]]
    store.save_cv(offer["external_id"], "Jan CV.pdf", b"%PDF", "notes", "/cv/x.pdf")
    stored = store.get(offer["external_id"])
    assert (stored["cv_state"], stored["tailored_cv_path"], stored["application_status"]) == ("ready", "/cv/x.pdf", "TO_REVIEW")
    assert store.cv_requests() == []
    store.request_cv(offer["external_id"])
    store.fail_cv(offer["external_id"])
    store.save_ai_analysis(offer["external_id"], {"verdict": "strong", "cv_error": "no Chrome"})
    assert store.get(offer["external_id"])["cv_state"] == "ready"  # the earlier CV is still there to send
    store.save_cv(offer["external_id"], "Jan CV.pdf", b"%PDF")
    assert json.loads(store.get(offer["external_id"])["ai_analysis"]) == {"verdict": "strong"}  # this one didn't fail
    store.save_cv("https://gone.example/1", "Old CV.pdf", b"%PDF")  # its offer has expired
    with store._connect() as conn:
        assert [r["file_name"] for r in store._query_dicts(conn, "SELECT * FROM offer_cvs")] == ["Jan CV.pdf"]
