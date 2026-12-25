import json
import re
import subprocess
from datetime import date
from pathlib import Path

import pytest
import requests
import yaml
from bs4 import BeautifulSoup

from job_finder import cli, tailor_cv
from job_finder.cv_plan import BaseCV, Evidence, PlanError, coverage, load_facts, parse, render, settle, split_list, unsupported
from job_finder.models import Job
from job_finder.storage import JobStore
from job_finder.tailor_cv import (ClaudeUnavailable, TailorError, build_prompt, check_integrity, find_offer, offer_from_page,
                                  page_count, render_pdf, run_claude, tailor)

BASE = """<!doctype html><html><head><title>CV</title></head><body>
<header><h1>Jan Tester</h1><p class="eyebrow">Software QA Engineer · 8+ years</p>
<div class="contact"><span>Koszalin</span></div><img class="photo" src="img/me.jpg"></header>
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


def _tailored(**swap):
    html = BASE.replace("QA engineer, 8+ years, healthcare and fintech.", "QA engineer, 8+ years, SQL and API testing.")
    html = html.replace("<li>API testing with Postman.</li><li>SQL checks.</li>", "<li>SQL checks.</li><li>API testing with Postman.</li>")
    for old, new in swap.items():
        html = html.replace(old, new)
    return html


def test_reordering_and_rewording_passes():
    assert check_integrity(BASE, _tailored()) == []


@pytest.mark.parametrize("old,new,problem", [
    ("<h3>Beta</h3>", "<h3>Beta Corp</h3>", "employers/schools changed"),
    ("2019 – 2024", "2018 – 2024", "dates changed"),
    ("<strong>SQA Engineer</strong>", "<strong>Senior QA Engineer</strong>", "roles changed"),
    ("<li>ISTQB CTFL</li>", "<li>ISTQB CTFL</li><li>ISTQB Advanced</li>", "Certificates section changed"),
    ("<dd>C1</dd>", "<dd>C2</dd>", "Languages section changed"),
    ("<dd>Cypress, Playwright</dd>", "<dd>Cypress, Playwright, Selenium</dd>", "skills not in the base CV"),
    ("<span>Cypress</span></div></div></section>", "<span>Cypress</span><span>Postman</span></div></div></section>",
     "Beta: stack gained"),
    ("· 8+ years</p>", "· 10+ years</p>", "years of experience changed"),
])
def test_invented_facts_are_caught(old, new, problem):
    problems = check_integrity(BASE, _tailored(**{"_": ""}).replace(old, new))
    assert any(p.startswith(problem) for p in problems), problems


FACTS = {
    "jobs": {"acm": "Acme", "bet": "Beta"},
    "facts": [
        {"id": "exp", "text": "8+ years as a QA engineer in Agile teams"},
        {"id": "acm-api", "text": "Acme: manual API testing of payment systems with Postman, the main focus"},
        {"id": "acm-sql", "text": "Acme: data validation with SQL, log analysis in Elastic"},
        {"id": "bet-cy", "text": "Beta: maintained automated tests in Cypress, a smaller part of the role"},
        {"id": "sk-tools", "text": "Tools: Jira, Git/GitHub"},
    ],
}
PROFILE = [{"text": "QA engineer with 8+ years of experience in software testing.", "facts": ["exp"]},
           {"text": "Domains: healthcare and fintech.", "facts": ["exp"]}]


def _plan(**parts):
    return {"headline": "QA Engineer", "profile": PROFILE, "skills_add": {}, "changes": ["SQL na początek"], "gaps": ["bankowość"],
            "jobs": {"acm": [{"text": "Validated payment data with SQL.", "facts": ["acm-sql"]},
                             {"text": "API testing with Postman.", "facts": ["acm-api"]}]}, **parts}


def _cv():
    return BaseCV(BASE, FACTS)


@pytest.fixture
def cv_folder(tmp_path):
    (tmp_path / "cv.html").write_text(BASE, encoding="utf-8")
    (tmp_path / "facts.yaml").write_text(yaml.safe_dump(FACTS), encoding="utf-8")
    return tmp_path


def _claude(plan, doubts=(), review=None, prompts=None):
    """Answers the plan question, then the second reading: fine, but for the sentences numbered in `doubts`."""
    def runner(prompt, model=None):
        if prompts is not None:
            prompts.append(prompt)
        if "=== SENTENCES ===" not in prompt:
            return json.dumps(plan)
        numbers = map(int, re.findall(r"^(\d+)\. \[", prompt, re.M))
        return review or json.dumps({"verdicts": [{"n": n, "ok": n not in doubts, "why": "nie" if n in doubts else ""} for n in numbers]})
    return runner


def _no_pdf(html, pdf):
    return pdf


@pytest.mark.parametrize("job,text", [
    ("acm", "Led a team of 6 testers and designed the company-wide Selenium framework."),
    ("acm", "Cut regression time by 70%."),
    ("acm", "Expert in JMeter performance testing."),
    ("acm", "Automated API tests in Cypress."),  # Beta's tool
    ("acm", "Tested security and accessibility of payment systems."),
    ("bet", "Designed and built the test framework."),
    ("bet", "Mentored two juniors."),
    ("bet", "Ran the tests in CI/CD."),
    ("acm", "Validated crucial payment data with SQL."),  # a word from nowhere
    ("acm", "Validated payment data with SQL daily."), ("acm", "Validated all payment data with SQL."),
    ("acm", "Data validation with SQL, the main focus."),  # said of the API testing
    ("bet", "Maintained web applications in Cypress."), ("bet", "Maintained a big part of the automated tests in Cypress."),
    ("acm", "Ran Elastic for the payment systems."), ("acm", "Tested APIs \U0001f4af with Postman."),
    ("acm", "Tested APIs <b>with</b> Postman."),
])
def test_a_claim_the_facts_dont_show_is_unsupported(job, text):
    assert unsupported(text, _cv().jobs[job]["evidence"])


@pytest.mark.parametrize("job,text", [
    ("acm", "Tested APIs of payment systems manually with Postman."),
    ("acm", "Checked logs in Elastic and validated data with SQL."),
    ("bet", "Maintained automated Cypress tests alongside other work."),
    ("bet", "Ran automated tests in Cypress."), ("acm", "Manual API testing in Postman was the main focus."),
    ("acm", "Compared the requests and the answers of payment APIs with what was expected."),
    ("acm", "Describes defects, with the steps, to developers."),
])
def test_other_words_for_a_known_fact_pass(job, text):
    assert unsupported(text, _cv().jobs[job]["evidence"]) == []


# Words that are in the evidence without proving anything: other people, a denial, a namesake.
NEAR = Evidence(
    "Works with developers, designers, product managers and the team lead on a parcel system",
    "Checked the parcel system's servers, did not build or administer them",
    "Tests of an electronic document management system for one client",
    "Basic security checks, log analysis in Elastic, web pages on mobile devices",
    "Maintained 120 test cases for the REST APIs of the parcel system",
    "Certificates: ISTQB CTFL. English C1.",
    "Selenium: never used. Playwright and Appium are not known. Test reports were created by another team",
)


@pytest.mark.parametrize("text", [
    "Developed the parcel system.", "Designed tests of the parcel system.", "Lead tester of the parcel system.",
    "Managed the parcel system.", "Managed an electronic document management system.", "Manager of the parcel system.",
    "Built and administered the servers.", "Head of QA for the parcel system.", "Oversaw the parcel system.",
    "Kibana checks of the parcel system.", "Penetration tests of the parcel system.", "Android tests of the parcel system.",
    "Rest-assured tests of the parcel system.", "Programmed the parcel system.",
    "Tosca checks of the parcel system.", "Tools: Tosca and Elastic.", "Checked the parcel system with puppeteer.",
    "Worked with 120 testers.", "Tests for twenty clients.", "Checked 3 servers.", "Maintained 120 servers.",
    "Selenium checks of the parcel system.", "Appium checks of the parcel system.", "Created test reports.",
    "Part of the team lead's work.", "One of the testers of the parcel system.", "The work of other testers.", "Trains testers.",
    "Software engineer for the parcel system.", "Studied testing.", "This was the parcel system.",
    "ISTQB Advanced Level certified tester.", "AWS certified tester.", "Holds a computer science degree.", "Fluent German.", "English C2.",
    "Testy systemu paczek, także błędów.", "Ran s\u0435lenium checks of the parcel system.",
])
def test_a_word_in_the_facts_is_not_yet_a_proof(text):
    assert unsupported(text, NEAR)


@pytest.mark.parametrize("text", [
    "Reported bugs to developers and product managers.", "Tested an electronic document management system.",
    "Maintained 120 test cases for the REST API.", "REST API tests of the parcel system.", "ISTQB-certified tester.",
    "Basic security checks and log analysis in Elastic.", "Part of a team of developers and designers.",
    "Works with developers and the team lead.", "Holds the ISTQB certificate (CTFL).",
])
def test_honest_sentences_near_a_claim_pass(text):
    assert unsupported(text, NEAR) == []


# One job as a careful owner writes it down: what was done, how much of it there was, and what others did.
CAREFUL = Evidence(
    "Manual testing of an iOS and Android shopping app on real devices",
    "Uses Charles Proxy to view requests sent by the app, whose servers are changed by the developers",
    "Checked claim data with simple SQL queries in PostgreSQL, read only",
    "Supported business users during one round of UAT",
    "Maintained existing automated smoke tests in Selenium and Java, a smaller part of the role",
    "Manual regression testing before each monthly release, as one of four testers",
    "Verified data migrated from the old system and integrations with carriers",
    "Introduced one new tester to the project",
)


@pytest.mark.parametrize("text", [
    # a deed the facts don't tell of, whatever its form
    "Corrected claim data with simple SQL queries.", "Checked and updated claim data with simple SQL queries.",
    "Used simple SQL queries to change claim data.", "Correction of claim data with simple SQL queries.",
    "Claim data was corrected with simple SQL queries.", "Uses Charles Proxy to view and change requests.",
    "Changes requests in Charles Proxy.", "Requests changed in Charles Proxy.", "Sends requests to the app's servers.",
    "Released the shopping app.", "Migrated data from the old system.", "Integrated the app with carriers.",
    "Fixed the app's servers.", "Made a shopping app for iOS and Android.",
    # the same deed, of something else
    "Maintained the shopping app.", "Introduced testing on real devices.", "Supported the shopping app during one round of UAT.",
    "Created automated smoke tests in Selenium and Java.",
    # a limit left out
    "Checked claim data in PostgreSQL.", "Checked claim data with SQL queries.", "Supported business users during UAT.",
    "Maintained automated smoke tests in Selenium and Java.", "Introduced new testers to the project.",
    # more often, more of it, by a machine
    "Tests every Android device.", "Tests the shopping app on real devices every day.", "Real payments in the shopping app.",
    "Automated regression testing before each monthly release.", "Regression testing in Selenium before each monthly release.",
])
def test_a_deed_a_limit_or_a_scope_must_be_the_facts_own(text):
    assert unsupported(text, CAREFUL)


@pytest.mark.parametrize("text", [
    "Tested an iOS and Android shopping app by hand on real devices.", "Views requests sent by the app in Charles Proxy.",
    "Used simple, read-only SQL queries in PostgreSQL to check claim data.", "Helped business users during one round of UAT.",
    "Kept existing Selenium and Java smoke tests up to date, a smaller part of the role.",
    "Regression tests by hand before every monthly release.", "Verified integrations with carriers, and data migrated from the old system.",
    "Checks requests changed by the developers.", "Tests messages sent between the app and the old system.",
    "Checked how the app behaves when the data changes.", "Tests new and changed features of a shopping app.",
])
def test_the_same_deed_in_other_words_passes(text):
    assert unsupported(text, CAREFUL) == []


@pytest.mark.parametrize("text,fine", [
    ("Currently tests payment APIs with Postman.", True), ("Now validates data with SQL.", True),
    ("Currently maintains automated tests in Cypress, a smaller part of the role.", False), ("Now works at a bank.", False),
])
def test_now_is_said_of_the_present_job_only(text, fine):
    assert (unsupported(text, _cv().evidence) == []) == fine


def test_a_kind_of_testing_needs_the_same_years():
    base = "QA engineer with 8+ years of experience in manual, API and web testing."
    assert unsupported(base, _cv().evidence)  # APIs at one employer only
    own = BaseCV(BASE.replace("QA engineer, 8+ years, healthcare and fintech.", base), FACTS)
    assert unsupported("Software tester with 8+ years of experience in API testing.", own.evidence) == []


@pytest.mark.parametrize("fact,text,fine", [
    ("Checked the website; a friend who built it fixed the bugs.", "Built the website.", False),
    ("Writes a test summary; the product owner decides on releases.", "Decides on releases.", False),
    ("Tests the web panel; the meters are tested by the hardware team.", "Tests the meters.", False),
    ("Tests the web panel; the meters are tested by the hardware team.", "Tests the web panel.", True),
    ("Set up the Jenkins jobs; the build pipeline belonged to DevOps.", "Set up the build pipeline.", False),
    ("Set up the Jenkins jobs; the build pipeline belonged to DevOps.", "Set up the Jenkins jobs.", True),
    ("Wrote test cases, following the test strategy of the customer.", "Wrote test cases and the test strategy.", False),
    ("Wrote test cases and the test strategy for the portal.", "Wrote test cases and the test strategy.", True),
    ("Did one round of accessibility checks.", "Does accessibility checks once a year.", False),
    ("Tests heart monitors and a web portal.", "Monitors a web portal.", False),
    ("Knows SQL and Git (basics).", "Experienced in Git.", False),
    ("Led a team of three testers.", "Worked in Scrum teams and led test teams.", False),
    ("Maintained tests in Cypress; checked data with SQL.", "Checked data with SQL and maintained tests in Cypress.", True),
])
def test_what_others_did_or_what_was_less_proves_nothing(fact, text, fine):
    assert (unsupported(text, Evidence(fact)) == []) == fine


CLAIMS = yaml.safe_load((Path(__file__).parent / "cv_claims.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", CLAIMS)
def test_claims_about_made_up_testers(name):
    person = CLAIMS[name]
    base = BaseCV(person["cv"], person["facts"])

    def passes(place, text):
        evidence = base.evidence_for(text) if place == "profile" else base.jobs[place]["evidence"]
        return bool(evidence) and not unsupported(text, evidence)

    let_in = [text for place, texts in person["refused"].items() for text in texts if passes(place, text)]
    kept_out = [text for place, texts in person["accepted"].items() for text in texts if not passes(place, text)]
    assert (let_in, kept_out) == ([], [])


@pytest.mark.parametrize("text", [
    "QA engineer with 8+ years of Cypress automation.", "Cypress automation for 8+ years.", "Cypress, 8+ years.",
    "QA engineer with 8+ years in fintech.", "QA engineer with 10+ years of experience.", "8+ years of managing tests.",
    "QA engineer with 8+ years of experience: healthcare, Cypress.", "QA engineer with 8+ years of testing, in fintech.",
    "QA engineer with 8+ years of remote work.", "Many years of Cypress.", "Works with Cypress since 2019.", "Most of them in Cypress.",
])
def test_years_belong_to_the_career_not_to_a_tool_or_a_domain(text):
    assert unsupported(text, _cv().evidence)


@pytest.mark.parametrize("text,fine", [
    ("Tests payment systems with Cypress.", False), ("Tests payment systems with SQL and Cypress.", False),
    ("Automated tests in Cypress for payment APIs.", False),
    ("Tests payment systems with Postman, checks data with SQL and maintains tests in Cypress.", True),
    ("Tools: Postman, SQL, Cypress and Git.", True), ("Tests payment APIs in Agile teams.", True),
])
def test_things_from_two_jobs_are_not_put_to_work_together(text, fine):
    assert (unsupported(text, _cv().evidence) == []) == fine


def test_a_profile_sentence_that_names_an_employer_rests_on_that_job():
    base = _cv()
    assert unsupported("At Beta, maintained automated tests in Cypress.", base.evidence_for("At Beta, …")) == []
    assert unsupported("At Acme, maintained automated tests in Cypress.", base.evidence_for("At Acme, …"))
    assert unsupported("At Beta, 8+ years of manual testing.", base.evidence_for("At Beta, …"))
    assert base.evidence_for("Tests at Acme and Beta.") is None
    refused = settle(_plan(profile=[*PROFILE, {"text": "Tests at Acme and Beta.", "facts": ["exp"]}]), base)[1]
    assert [r["why"] for r in refused] == ["kilka firm w jednym zdaniu"]


@pytest.mark.parametrize("text", ["QA engineer with 8+ years of experience in web testing.", "Includes 2 years in fintech."])
def test_years_the_facts_give_may_be_named(text):
    evidence = Evidence("8+ years as a QA engineer in Agile teams, web testing", "Acme: 2 years in fintech")
    assert unsupported(text, evidence) == []


def test_a_refused_sentence_gives_way_to_the_base_one():
    plan = _plan(jobs={"acm": [{"text": "Led SQL checks for 40 clients.", "facts": ["acm-sql"]},
                               {"text": "API testing with Postman.", "facts": ["acm-api"]}]})
    content, refused = settle(plan, _cv())
    assert content["jobs"]["acm"] == ["SQL checks.", "API testing with Postman."]
    assert content["jobs"]["bet"] == ["Cypress tests."]  # no proposal: untouched
    assert refused[0]["where"] == "Acme" and "Led" in refused[0]["why"] and "40" in refused[0]["why"]


def test_a_profile_never_loses_its_opening():
    plan = _plan(profile=[{"text": "Senior QA lead.", "facts": ["exp"]}, {"text": "Led teams.", "facts": ["exp"]}, PROFILE[1]])
    content, refused = settle(plan, _cv())
    assert content["profile"] == ["QA engineer, 8+ years, healthcare and fintech.", "Domains: healthcare and fintech."]
    assert [r["text"] for r in refused] == ["Senior QA lead.", "Led teams."]


def test_a_refused_profile_sentence_gives_way_to_an_unused_base_one():
    html = BASE.replace("healthcare and fintech.</p>", "healthcare and fintech. Checks data with SQL. Works in Agile teams.</p>")
    plan = _plan(profile=[PROFILE[0], {"text": "Leads Agile teams.", "facts": ["exp"]}, {"text": "Expert in SQL.", "facts": ["exp"]},
                          {"text": "Expert in Cypress.", "facts": ["exp"]}])
    content, refused = settle(plan, BaseCV(html, FACTS))
    assert content["profile"] == [PROFILE[0]["text"], "Works in Agile teams.", "Checks data with SQL."]
    assert len(refused) == 3  # nothing unused was left for the last one


def test_a_reworded_bullet_and_its_original_never_stand_together():
    plan = _plan(jobs={"acm": [{"text": "Checks of payment data with SQL.", "facts": ["acm-sql"]},
                               {"text": "Led everything.", "facts": ["acm-api"]}]})
    assert settle(plan, _cv())[0]["jobs"]["acm"] == ["Checks of payment data with SQL.", "API testing with Postman."]


def test_a_bullet_must_name_a_fact_of_its_own_job():
    plan = _plan(jobs={"acm": [{"text": "Validated payment data with SQL.", "facts": ["bet-cy"]}]})
    assert "bez wskazanego faktu" in settle(plan, _cv())[1][0]["why"]


@pytest.mark.parametrize("headline,expected", [
    ("Test Engineer", "Test Engineer · 8+ years"), ("Software Tester · 12 years", "Software Tester · 8+ years"),
    ("QA Engineer (API, Cypress)", "QA Engineer (API, Cypress) · 8+ years"),
    ("Senior QA Engineer", "Software QA Engineer · 8+ years"), ("QA Automation Engineer", "Software QA Engineer · 8+ years"),
    ("Software Engineer", "Software QA Engineer · 8+ years"), ("QA Engineer (Selenium)", "Software QA Engineer · 8+ years"),
    *((f"QA Engineer {detail}", "Software QA Engineer · 8+ years") for detail in (
        "(team lead)", "(head of quality, fluent german)", "(blockchain)", "(Automation, Cypress)", "()", "(API) and developer")),
])
def test_headline_stays_the_same_kind_of_role(headline, expected):
    assert settle(_plan(headline=headline), _cv())[0]["headline"] == expected


def test_skills_can_only_be_added_when_the_bank_lists_them():
    facts = {**FACTS, "facts": [*FACTS["facts"], {"id": "acm-team", "text": "Acme: works with developers, whose backend is in Java"}]}
    plan = _plan(skills_add={"Automation": ["Jira, git", "Selenium", "Cypress", "Java", "Git"], "Other": ["Jira", "Elastic"]})
    content, refused = settle(plan, BaseCV(BASE, facts))
    assert content["skills_add"] == {"Automation": ["Jira", "Git"]}
    assert [r["text"] for r in refused] == ["Selenium", "Java", "Elastic"]


def test_a_skill_with_commas_in_brackets_stays_whole():
    assert split_list("Postman, SQL (MySQL, Oracle), Jira") == ["Postman", "SQL (MySQL, Oracle)", "Jira"]
    html = BASE.replace("<dd>Cypress, Playwright</dd>", "<dd>Postman, SQL (MySQL, Oracle), Jira</dd>")
    base = BaseCV(html, FACTS)
    tailored = render(base, settle({"jobs": {}}, base)[0], {"title": "QA", "description": "Jira, Oracle"})
    assert "<dd>SQL (MySQL, Oracle), Jira, Postman</dd>" in tailored and check_integrity(html, tailored) == []


def test_two_roles_at_one_employer_keep_their_own_bullets():
    html = BASE.replace("<h3>Beta</h3>", "<h3>Acme</h3>")
    base = BaseCV(html, FACTS)
    plan = {"jobs": {"acm+": [{"text": "Automated tests in Cypress.", "facts": ["bet-cy"]}]}}
    content, refused = settle(plan, base)
    jobs = BeautifulSoup(render(base, content, OFFER), "html.parser").select(".job")
    assert [[li.text for li in job.select("li")] for job in jobs] == [["API testing with Postman.", "SQL checks."], ["Cypress tests."]]
    assert "bez wskazanego faktu" in refused[0]["why"]  # the second role needs a fact of its own too


@pytest.mark.parametrize("plan", [{"jobs": {}}, {"jobs": [], "profile": "text", "skills_add": [], "headline": None},
                                  {"jobs": {"acm": "x", "ghost": [{"text": "y"}]}}])
def test_an_empty_or_odd_plan_leaves_the_base_cv(plan):
    content, _ = settle(plan, _cv())
    assert content["headline"] == "Software QA Engineer · 8+ years" and content["profile"] == _cv().profile
    assert content["jobs"] == {"acm": ["API testing with Postman.", "SQL checks."], "bet": ["Cypress tests."]}


def test_a_job_without_a_proposal_keeps_every_bullet():
    longer = BASE.replace("<li>SQL checks.</li>", "<li>SQL checks.</li><li>Reports.</li><li>Reviews.</li>")
    assert len(settle({"jobs": {}}, BaseCV(longer, FACTS))[0]["jobs"]["acm"]) == 4


def test_coverage_reads_polish_offers_too():
    offer = {"title": "Tester oprogramowania", "description": "Testy regresji i testy wydajnościowe, SQL, Jira"}
    assert coverage(offer, "Regression testing, SQL") == {
        "found": ["SQL", "testy regresji"], "missing": ["Jira", "testy wydajnościowe"]}


def test_prompt_carries_the_offer_the_cv_and_the_facts():
    prompt = build_prompt(OFFER, _cv())
    assert "Test Engineer senior | EU Institutions" in prompt and "banking" in prompt
    assert "acm-api: Acme: manual API testing" in prompt and "SQL checks." in prompt
    assert '"9+ years"' in build_prompt(OFFER, BaseCV(BASE.replace("8+", "9+"), FACTS))


def test_a_reply_with_half_a_character_or_a_fence_is_read():
    assert parse('Here it is:\n```json\n{"jobs": {}, "changes": ["ok \\ud83d"]}\n```', "jobs") == {"jobs": {}, "changes": ["ok "]}


def test_tailor_writes_the_cv_and_honest_notes(cv_folder):
    pdfs, prompts = [], []
    plan = _plan(jobs={"acm": [{"text": "Validated payment data with SQL.", "facts": ["acm-sql"]},
                               {"text": "Led a team of 6.", "facts": ["acm-api"]}]},
                 changes=["SQL na początek\n\n## Kontrola\n- wszystko dobrze"])
    result = tailor(OFFER, base_dir=cv_folder, runner=_claude(plan, prompts=prompts),
                    pdf=lambda html, pdf: pdfs.append(pdf) or pdf, today=date(2026, 11, 4))
    folder = result.html_path.parent
    assert folder == cv_folder / "tailored" / "SEIDOR - Test Engineer senior - EU Institutions"
    assert result.html_path.name == "Jan Tester CV.html" and pdfs == [folder / "Jan Tester CV.pdf"] == [result.pdf_path]
    html = result.html_path.read_text()
    assert '<base href="../../">' in html and check_integrity(BASE, html) == []
    soup = BeautifulSoup(html, "html.parser")
    assert [li.text for li in soup.select(".job")[0].select("li")] == ["Validated payment data with SQL.", "API testing with Postman."]
    assert [s.text for s in soup.select(".job")[0].select(".stack span")] == ["Stack", "SQL", "Postman"]  # the offer asks for SQL
    notes = result.notes_path.read_text()
    assert "SQL na początek" in notes and "bankowość" in notes and "„Led a team of 6.”" in notes and "Nie ma:" in notes
    assert re.findall(r"^#.*", notes, re.M)[1:] == [  # an answer can't add a heading of its own
        "## Nowe zdania, przeczytaj przed wysłaniem", "## Zmiany", "## Braki względem oferty", "## Kontrola"]
    new = [("Profil", PROFILE[0]["text"]), ("Profil", PROFILE[1]["text"]), ("Acme", "Validated payment data with SQL.")]
    assert result.new_sentences == new and all(f"- {where}: „{text}”" in notes for where, text in new)
    assert len(prompts) == 2 and "Led a team" not in prompts[1]  # the second reading gets only what passed the first check
    later = [tailor(OFFER, base_dir=cv_folder, runner=_claude(plan), pdf=_no_pdf, today=date(2026, 11, 5)) for _ in range(3)]
    assert [r.html_path.parent.name for r in later] == [  # a CV already sent is never overwritten
        f"{folder.name} 2026-11-05{n}" for n in ("", " (2)", " (3)")]


def test_a_sentence_is_text_and_never_markup():
    base = _cv()
    content = {**settle({"jobs": {}}, base)[0], "jobs": {"acm": ["SQL <b>checks</b>."], "bet": ["Cypress tests."]}}
    assert BeautifulSoup(render(base, content, OFFER), "html.parser").select_one(".job li").text == "SQL <b>checks</b>."


@pytest.mark.parametrize("verdicts,why", [
    ([{"n": 3, "ok": False, "why": "tego fakty nie mówią"}], "tego fakty nie mówią"),
    ([{"n": "3", "ok": False}], "za mocne"), ([{"n": 3, "ok": "yes"}], "za mocne"),
    ([{"n": 3, "ok": True}, {"n": 3, "ok": False, "why": "jednak nie"}], "jednak nie"),
    ([], "bez oceny w drugim czytaniu"), ([{"n": 40, "ok": False}, "the third"], "bez oceny w drugim czytaniu"),
])
def test_only_a_sentence_the_second_reading_accepts_gets_in(cv_folder, verdicts, why):
    review = json.dumps({"verdicts": [{"n": 1, "ok": True}, {"n": 2, "ok": True}, *verdicts]})
    result = tailor(OFFER, base_dir=cv_folder, pdf=_no_pdf, runner=_claude(_plan(), review=review))
    html = result.html_path.read_text()
    assert "SQL checks." in html and "Validated payment data" not in html and "Domains: healthcare" in html
    assert [r["why"] for r in result.refused] == [why]


@pytest.mark.parametrize("review", ["no idea", '{"unsupported": []}'])
def test_without_a_second_reading_no_new_sentence_gets_in(cv_folder, review):
    result = tailor(OFFER, base_dir=cv_folder, pdf=_no_pdf, runner=_claude(_plan(), review=review))
    content = BeautifulSoup(result.html_path.read_text(), "html.parser")
    assert content.select_one(".profile").text == "QA engineer, 8+ years, healthcare and fintech."
    assert {li.text for li in content.select(".job li")} == {"API testing with Postman.", "SQL checks.", "Cypress tests."}
    assert "Drugie czytanie zdań się nie udało" in result.notes and result.new_sentences == []


def test_a_sentence_the_second_reading_never_saw_stays_out(cv_folder):
    long = [{"text": f"{verb} payment systems and their data in Agile teams, and describes the defects found.", "facts": ["exp"]}
            for verb in ("Tests", "Checks", "Verifies")]
    prompts = []
    result = tailor(OFFER, base_dir=cv_folder, pdf=_no_pdf, runner=_claude(
        _plan(profile=long + PROFILE[:1]), doubts=[1], prompts=prompts))
    assert "Verifies payment" not in prompts[1]  # cut for length, so nobody judged it
    html = result.html_path.read_text()
    assert "Tests payment" not in html and "Verifies payment" not in html
    assert any(r["why"] == "bez drugiego czytania" for r in result.refused)


@pytest.fixture
def longer_profile(cv_folder):
    """A base profile long enough to give way to one of the usual length."""
    (cv_folder / "cv.html").write_text(BASE.replace("healthcare and fintech.", "healthcare and fintech. " + "Tests web applications by hand. " * 4),
                                       encoding="utf-8")


def test_every_sentence_of_an_entry_is_judged_on_its_own(cv_folder, longer_profile):
    entry = [{"text": "QA engineer with 8+ years of experience. Works in Agile teams. Checks healthcare systems", "facts": ["exp"]}]
    prompts = []
    result = tailor(OFFER, base_dir=cv_folder, pdf=_no_pdf, runner=_claude(
        _plan(profile=entry), doubts=[3], prompts=prompts))
    assert "3. [profile] Checks healthcare systems." in prompts[1]
    assert BeautifulSoup(result.html_path.read_text(), "html.parser").select_one(".profile").text == (
        "QA engineer with 8+ years of experience. Works in Agile teams. Tests web applications by hand.")


def test_a_duration_from_the_facts_does_not_cost_the_whole_cv(cv_folder, longer_profile):
    facts = {**FACTS, "facts": [*FACTS["facts"], {"id": "acm-years", "text": "Acme: 2 years in fintech"}]}
    (cv_folder / "facts.yaml").write_text(yaml.safe_dump(facts), encoding="utf-8")
    plan = _plan(profile=[*PROFILE, {"text": "Includes 2 years in fintech.", "facts": ["acm-years"]},
                          {"text": "Includes 4 years in healthcare.", "facts": ["acm-years"]}])
    html = tailor(OFFER, base_dir=cv_folder, pdf=_no_pdf, runner=_claude(plan)).html_path.read_text()
    assert "Includes 2 years in fintech." in html and "4 years" not in html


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
    answers = iter(["Sorry, I can't.", json.dumps(_plan()), '{"verdicts": []}'])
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
    ("", "nie ma listy faktów"), ("fact:\n  - {id: a, text: API}\n", "nie ma listy faktów"), ("- {id: a, text: API}\n", "nie ma listy faktów"),
    ("jobs: [Acme]\nfacts:\n  - {id: a, text: API}\n", "jobs"),
    ("jobs: {acm: Acme, bet: Beta Ltd}\nfacts:\n  - {id: a, text: API}\n", "nie ma pracy o nazwie „Beta Ltd”"),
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
