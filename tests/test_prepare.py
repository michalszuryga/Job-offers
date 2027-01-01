import json
import smtplib
import time

import pytest

from job_finder import cli, notify
from job_finder.blockers import HOURS, find_blockers
from job_finder.config import load_config
from job_finder.cv_plan import PlanError
from job_finder.models import Job
from job_finder.notify import attachment_names, build_summary
from job_finder.prepare import (MEDIUM, STRONG, WEAK, _report, build_email, build_prompt, deliver, judge, message_choices,
                                parse_reply, prepare, run)
from job_finder.storage import JobStore
from job_finder.tailor_cv import ClaudeUnavailable, TailorError, TailorResult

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
    ("Must have: German, SQL and API testing.", "wymagany niemiecki"),
    ("Good command of Romanian (written and spoken)", "wymagany rumuński"),
    ("Bardzo dobra znajomość języka angielskiego i niemieckiego", "wymagany niemiecki"),
    ("Fluent English. Our client is a German bank.", None),
    ("Klientem jest lider francuskiego rynku. Wymagana znajomość SQL.", None),
    ("Required: experience with the Spanish market and Italian fashion brands", None),
    ("Strong plus: German reading skills", None),
    ("Our partner is looking for a QA Lead based in Turkey. This is", "kraj spoza Polski"),
    ("Candidates must be based in Poland", None),
    ("Our partner is looking for a QA Lead based in Turkey. Applicants must reside in one of the eligible "
     "countries: Armenia, Croatia, Poland, Serbia or Turkey.", None),
    ("Must be based in Europe. Bachelor's degree", None),
    ("The candidate must be based in Poznań or Katowice.", None),
    ("You must live in Łódź. Remote work.", None),
    ("You must be located in Warszawa", None),
    ("You must be located in Munich", "kraj spoza Polski"),
    # One of the owner's languages is enough, or the other one isn't needed.
    ("Fluent in English or German", None),
    ("Fluent German (C1) or English (B2)", None),
    ("Good command of English, French or German", None),
    ("Dobra znajomość angielskiego lub niemieckiego", None),
    ("Knowledge of German is not necessary", None),
    ("German is not a must", None),
    ("You don't need German language skills", None),
    ("German is not mandatory, fluent English is", None),
    ("Znajomość języka niemieckiego nie jest konieczna", None),
    # These still ask for it.
    ("Fluent German required, English or Polish as well", "wymagany niemiecki"),
    ("Fluent English and German or French", "wymagany niemiecki"),
    ("Fluent German and English or Polish", "wymagany niemiecki"),
    ("Polish is not required. Fluent German is.", "wymagany niemiecki"),
    ("English B2; German C1; a car is not necessary", "wymagany niemiecki"),
    ("Fluent English, German and French", "wymagany niemiecki"),
])
def test_blockers_in_the_description(text, label):
    found = [what for what, _ in find_blockers({"title": "QA Engineer", "description": text})]
    assert found == ([label] if label else [])


@pytest.mark.parametrize("title,label", [
    ("QA Engineer with German", "wymagany niemiecki"), ("Tester (German speaking)", "wymagany niemiecki"),
    ("QA Engineer with English or German", None), ("Tester (German not required)", None), ("Tester for a German bank", None),
])
def test_a_language_in_the_title(title, label):
    assert [what for what, _ in find_blockers({"title": title})] == ([label] if label else [])


@pytest.mark.parametrize("text,only_employment", [
    ("Oferujemy stabilne zatrudnienie na umowę o pracę.", True),
    ("Umowa o pracę na czas określony lub nieokreślony", True),
    ("Kameralne biuro zamiast open space, umowa o pracę, karta sportowa", True),
    ("Zarobki: 9 000 – 12 000 zł brutto (UoP)", True),
    ("Indefinite (permanent) employment contract from day one", True),
    ("Employment contract / Umowa o pracę", True),
    ("Nie oferujemy B2B, tylko umowę o pracę.", True),
    ("Contract of employment only. B2B is not possible.", True),
    ("We are a B2B SaaS company. You get an employment contract from day one.", True),
    ("Oferujemy wyłącznie umowę o pracę. Nie współpracujemy w modelu B2B.", True),
    ("Umowa o pracę (brak możliwości B2B)", True),
    ("Forma zatrudnienia: tylko UoP (B2B wykluczone)", True),
    ("Nie oferujemy innej formy współpracy niż umowa o pracę", True),
    ("Employment contract is the only option, we cannot accept B2B or freelancers", True),
    ("Umowa o pracę od pierwszego dnia, opieka medyczna dla osób na UoP", True),
    ("We offer a permanent contract. You will test orders, invoices and payments.", True),
    ("Umowa o pracę. Nie zatrudniamy na kontraktach B2B.", True),
    ("Employment contract. We don't accept B2B contractors.", True),
    ("Umowa o pracę, bez możliwości rozliczenia na fakturę", True),
    ("Umowa o pracę, innej formy zatrudnienia nie proponujemy", True),
    ("Umowa o pracę w pełnym wymiarze na czas nieokreślony", True),
    ("Umowa o pracę. Piszesz testy kontraktowe i testy kontraktu API, a z bankami mamy kontrakty na lata.", True),
    # The choice is open.
    ("Umowa o pracę lub B2B", False),
    ("Umowa o pracę (UoP) albo inna forma współpracy", False),
    ("Zatrudnienie na podstawie umowy o pracę lub umowy zlecenia", False),
    ("Umowa o pracę, a jeśli wolisz: własna działalność", False),
    ("Preferowana umowa o pracę", False),
    ("Możliwość zatrudnienia na umowę o pracę", False),
    ("Employment contract or an agreement with your company", False),
    ("An employment contract in Lithuania, elsewhere you work as a contractor", False),
    ("11 000 PLN on an employment contract. Form of employment of your choosing.", False),
    ("15 000 – 20 000 zł netto + VAT, 12 000 – 16 000 zł brutto (umowa o pracę)", False),
    ("Umowa o pracę, a jeśli wolisz, możemy współpracować na fakturę", False),
    ("Umowa o pracę, zlecenie. Stawka 60-80 zł/h", False),
    ("Umowa o pracę czy własna firma? Wybór należy do Ciebie!", False),
    ("Umowa o pracę, ale jesteśmy otwarci na inne formy współpracy", False),
    ("Wybierasz formę współpracy. Umowa o pracę od pierwszego dnia.", False),
    ("Współpraca na zasadach B 2 B, po pół roku umowa o pracę", False),
    ("Oferujemy umowę o pracę. Dopuszczamy także rozliczenie na podstawie faktury.", False),
    ("Część osób ma umowę o pracę, a część pracuje na kontrakcie", False),
    ("Zatrudniamy na umowę o pracę oraz na kontrakty menedżerskie", False),
    ("Umowa o pracę (jeśli nie B2B)", False),
    ("Umowa o pracę, B2B Technologie: Java, SQL", False),  # the next heading, not the company's trade
    # Only a perk for those on such a contract, so others work there too.
    ("Stawka 130-160 zł/h. Płatny urlop 26 dni (tylko UoP)", False),
    ("Dla osób zatrudnionych na umowę o pracę: prywatna opieka medyczna", False),
    ("Paid leave for UoP", False),
    # It is not what the offer gives.
    ("Nie oferujemy umowy o pracę, rozliczenie na podstawie faktury", False),
    ("This job description does not constitute an employment contract", False),
    ("Pay depends on seniority, location and employment contract type", False),
    ("Details are in your employment agreement", False),
    ("It is part of their employment contract, of any employment contract and of this employment contract", False),
    ("Nie oferujemy B2B ani umowy o pracę", False),
    ("Testujesz system do obsługi umów o pracę", False),
    ("Benefity jak przy umowie o pracę, stawka 130 zł/h", False),
    ("Preferowana forma: umowa o pracę", False),
    ("W przypadku umowy o pracę oferujemy 50% koszty uzyskania przychodu", False),
    ("26 days of paid holiday if you choose the employment contract", False),
    ("Testujesz moduł HR, w którym pracownicy podpisują umowę o pracę elektronicznie", False),
    ("Six months at an hourly rate, then a permanent contract", False),
    ("We process your data prior to entering into an employment contract (Art. 6 GDPR)", False),
    ("Dane przetwarzamy w celu wykonania umowy o pracę", False),
])
def test_only_an_employment_contract_in_the_description(text, only_employment):
    found = [what for what, _ in find_blockers({"title": "QA Engineer", "description": text})]
    assert found == (["tylko umowa o pracę"] if only_employment else [])
    assert find_blockers({"title": "QA Engineer (B2B)", "description": text}) == []


def test_the_warning_quotes_the_words_about_the_contract():
    text = ("Nie współpracujemy w modelu B2B. Szukamy osoby, która lubi porządek w testach i jasno opisuje błędy. "
            "Dajemy umowę o pracę od pierwszego dnia, prywatną opiekę medyczną i kartę sportową dla każdego.")
    assert find_blockers({"title": "QA Engineer", "description": text}) == [
        ("tylko umowa o pracę", "… porządek w testach i jasno opisuje błędy. Dajemy umowę o pracę od pierwszego dnia, prywatną opiekę medyczną …")]


def test_an_odd_long_text_does_not_stall_the_fetch():
    started = time.perf_counter()
    find_blockers({"title": "QA Engineer", "description": "Umowa o pracę " + "nie b2b " * 2500})
    assert time.perf_counter() - started < 2


@pytest.mark.parametrize("contract,text,found", [
    # The board's own list is enough: many texts don't mention the contract.
    ("umowa o pracę", "Testy manualne", [("tylko umowa o pracę", "")]),
    ("contract of employment", "Manual testing", [("tylko umowa o pracę", "")]),
    ("umowa o pracę", "Oferujemy umowę o pracę", [("tylko umowa o pracę", "Oferujemy umowę o pracę")]),
    ("B2B, umowa o pracę", "Oferujemy umowę o pracę", []),
    ("umowa o pracę, inna umowa", "Oferujemy umowę o pracę", []),
    ("umowa o pracę", "Benefity (UoP): karta sportowa", [("tylko umowa o pracę", "")]),
    ("umowa o pracę", "Współpraca na B2B też jest możliwa", []),
    ("CONTRACTOR", "Oferujemy umowę o pracę", []),
    # These say how many hours, not what kind of contract.
    ("FULL_TIME", "Testy manualne", []), ("employment", "Manual testing", []),
    ("FULL_TIME", "Oferujemy umowę o pracę", [("tylko umowa o pracę", "Oferujemy umowę o pracę")]),
])
def test_only_an_employment_contract_on_the_boards_list(contract, text, found):
    assert find_blockers({"title": "Tester", "contract": contract, "description": text}) == found


def test_low_rate_is_flagged_only_when_comparable_to_b2b():
    rate = {"title": "QA", "salary_max": 75, "salary_currency": "PLN", "salary_period": "hour"}
    assert find_blockers(rate) == [("stawka do ok. 75 zł/h", "")]
    assert find_blockers({**rate, "salary_max": 80}) == []
    monthly = {"title": "QA", "salary_max": 13000, "salary_currency": "PLN", "salary_period": "month"}
    assert find_blockers({**monthly, "contract": "B2B"}) == [("stawka do ok. 77 zł/h", "")]
    assert find_blockers({**monthly, "contract": "Umowa o pracę"}) == [("tylko umowa o pracę", "")]
    # The contract the pay is for goes first; B2B can be higher than the pay on an employment contract.
    assert find_blockers({**monthly, "contract": "B2B, umowa o pracę"}) == [("stawka do ok. 77 zł/h", "")]
    assert find_blockers({**monthly, "contract": "umowa o pracę, kontrakt B2B"}) == []
    # The web app shows the same offer per hour, by the profile's own number of hours.
    assert HOURS["month"] == load_config()["scoring"]["salary_bonus"]["hours_per_month"]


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


@pytest.mark.parametrize("what,verdict", [("tylko umowa o pracę", WEAK), ("kraj spoza Polski", WEAK), ("dni w biurze", STRONG)])
def test_what_no_cv_can_fix_makes_an_offer_weak(what, verdict):
    assert judge({"requirements": [_req("yes")] * 3}, FACTS, [(what, "")])["verdict"] == verdict


def test_a_junior_role_is_never_strong():
    assert judge({"requirements": [_req("yes")] * 3}, FACTS, title="Junior QA Tester")["verdict"] == MEDIUM


@pytest.mark.parametrize("odd", [
    {"facts": None}, {"facts": "api"}, {"facts": 3}, {"covered": ["yes"]}, {"covered": None}, {"facts": [["api"]]}])
def test_an_answer_in_an_odd_shape_covers_nothing(odd):
    analysis = judge({"requirements": [{**_req("yes"), **odd}, "API", None], "nice": "Git", "message": None}, FACTS)
    assert [r["covered"] for r in analysis["requirements"]] == ["no"] and analysis["nice"] == [] and analysis["message"] == ""


HELLO, BY_HAND, MANUAL, SQL = "Hello, I'd like to apply.", "I test APIs by hand.", "I do manual API testing.", "I check data with SQL."


@pytest.mark.parametrize("answer,said", [
    (["en-4", "en-2"], f"{HELLO} {BY_HAND} {SQL}"), (["en-2", "en-1"], f"{HELLO} {BY_HAND}"), ("en-4", f"{HELLO} {SQL}"),
    (["en-3", "en-2", "en-4", "en-5"], f"{HELLO} {MANUAL} {SQL}"),  # nothing twice in other words, three at most
    (["pl-1", "en-2"], "Dzień dobry, chcę aplikować."),
    ("I led a team of 6.", ""), (["I led a team of 6.", {"text": "en-1"}, None, 1], ""), (["en-9"], ""), ([], ""), (None, ""),
])
def test_a_message_opens_with_the_greeting_and_holds_approved_sentences_only(answer, said):
    messages = message_choices({"messages": {"en": [HELLO, [BY_HAND, MANUAL], SQL, "I work remotely."], "pl": ["Dzień dobry, chcę aplikować."]}})
    assert f"\nen-2: {BY_HAND}\n" in build_prompt({"title": "QA"}, FACTS, (), messages)
    assert judge({"requirements": [], "message": answer}, FACTS, messages=messages)["message"] == said
    assert judge({"requirements": [], "message": answer}, FACTS)["message"] == ""  # nothing approved, nothing to say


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


def _cv(offer, base_dir=None, **_):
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


def test_cvs_with_the_same_file_name_stay_apart_in_one_email(tmp_path):
    one, two = (tmp_path / folder / "Jan Tester CV.pdf" for folder in ("Acme - QA", "Beta - Tester"))
    assert attachment_names([one]) == ["Jan Tester CV.pdf"]
    assert attachment_names([one, two]) == ["Jan Tester CV - Acme - QA.pdf", "Jan Tester CV - Beta - Tester.pdf"]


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
        run(lambda: store, base_dir=folder, runner=claude, make_cv=_cv, log=printed.append)
    assert any("1 mocna oferta" in line for line in printed) and "Przerwane: limit" in printed
    assert len(store.offers_to_analyze(2, 10)) == 2
    assert not any("nie działają" in line for line in printed)  # a limit usually passes by itself


def test_a_cv_you_asked_for_is_made_first_whatever_the_verdict(setup):
    store, folder = setup
    store.request_cv("https://x.pl/2")  # the one that requires German
    reply = json.dumps({"requirements": [_req("no", ())] * 3})
    results = list(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=lambda m: None))
    assert [(o["title"], bool(cv)) for o, _, cv in results] == [("QA with German", True), ("QA one", False), ("QA two", False)]
    subject, text, _, attachments = build_email(results, "https://app.example/")
    assert subject == "JOffers: CV gotowe · QA with German — C2" and [p.name for p in attachments] == ["QA with German.pdf"]
    assert "⛔ wymagany niemiecki" in text and "QA two" not in text
    assert store.get("https://x.pl/2")["cv_state"] == "ready" and store.cv_requests() == []
    assert json.loads(store.get("https://x.pl/0")["fit"]) == {
        "verdict": "weak", "met": 0, "total": 3, "missing": ["r-no"] * 3, "blocker": ""}


def test_a_cv_that_fails_is_reported_and_not_retried_forever(setup):
    store, folder = setup
    store.request_cv("https://x.pl/0")

    def broken(offer, **_):
        raise TailorError("nie udało się")

    reply = json.dumps({"requirements": [_req("no", ())] * 3})
    results = list(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=broken, log=lambda m: None))
    subject, text, _, attachments = build_email(results)
    assert subject == "JOffers: CV nie powstało · QA one — C0" and "nie udało się" in text and attachments == []
    assert store.get("https://x.pl/0")["cv_state"] == "failed" and store.cv_requests() == []
    assert json.loads(store.get("https://x.pl/0")["ai_analysis"])["cv_error"] == "nie udało się"
    store.request_cv("https://x.pl/0")  # asked again: the offer is judged by now, and the reason goes away
    list(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=lambda m: None))
    offer = store.get("https://x.pl/0")
    assert offer["cv_state"] == "ready" and "cv_error" not in json.loads(offer["ai_analysis"])


def test_a_surprise_costs_one_offer_not_the_run(setup):
    store, folder = setup
    for n in (0, 1):
        store.request_cv(f"https://x.pl/{n}")

    def make(offer, **options):
        if offer["title"] == "QA one":
            raise UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed")
        return _cv(offer, **options)

    reply = json.dumps({"requirements": [_req("no", ())] * 3})
    results = list(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=make, log=lambda m: None))
    subject, text, _, attachments = build_email(results)
    assert subject == "JOffers: 1 CV gotowe, 1 nie powstało" and "UnicodeEncodeError" in text and len(attachments) == 1
    assert [store.get(f"https://x.pl/{n}")["cv_state"] for n in (0, 1)] == ["failed", "ready"]


def test_an_offer_claude_cant_answer_about_is_given_up_after_three_tries(setup):
    store, folder = setup
    asked = []

    def claude(prompt, model=None):
        asked.append("QA one" if "Title: QA one" in prompt else "other")
        return "I can't help with that." if asked[-1] == "QA one" else json.dumps({"requirements": [_req("no", ())] * 3})

    for _ in range(5):
        list(prepare(store, base_dir=folder, runner=claude, make_cv=_cv, log=lambda m: None))
    assert asked.count("QA one") == 3 and asked.count("other") == 1
    store.request_cv("https://x.pl/0")  # you still want a CV for it: it needs no verdict
    offer, _, cv = next(prepare(store, base_dir=folder, runner=claude, make_cv=_cv, log=lambda m: None))
    assert offer["title"] == "QA one" and cv and store.get("https://x.pl/0")["cv_state"] == "ready"


def test_a_cv_for_an_offer_you_turned_down_waits_until_you_want_it_again(setup):
    store, folder = setup
    store.request_cv("https://x.pl/0")
    store.set_status("https://x.pl/0", "DISMISSED")
    assert store.cv_requests() == []
    store.request_cv("https://x.pl/0")
    assert [r["external_id"] for r in store.cv_requests()] == ["https://x.pl/0"]
    assert store.get("https://x.pl/0")["application_status"] == "REVIEW"


def test_a_cv_of_no_more_use_is_not_made(setup):
    store, folder = setup
    for n in range(3):
        store.request_cv(f"https://x.pl/{n}")
    store.set_status("https://x.pl/2", "APPLIED")

    def make(offer, **options):
        store.set_status("https://x.pl/1", "DISMISSED")  # while the first one is being made
        return _cv(offer, **options)

    reply = json.dumps({"requirements": [_req("no", ())] * 3})
    results = list(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=make, log=lambda m: None))
    assert [o["title"] for o, _, _ in results] == ["QA one"]


def test_an_email_that_cant_be_sent_waits_for_the_next_run(tmp_path, monkeypatch):
    sent, online = [], []

    def send(subject, text, html, attachments):
        if not online:
            raise smtplib.SMTPServerDisconnected("no network")
        sent.append((subject, [p.name for p in attachments]))
        return True

    monkeypatch.setattr(notify, "send_email", send)
    pdf = tmp_path / "CV.pdf"
    pdf.write_bytes(b"%PDF")
    deliver(("first", "t", "h", [pdf]), tmp_path, log=lambda m: None, now=1000)
    deliver(("second", "t", "h", [tmp_path / "gone.pdf"]), tmp_path, log=lambda m: None, now=2000)
    assert sent == []
    online.append(True)
    deliver(None, tmp_path, log=lambda m: None, now=3000)
    deliver(None, tmp_path, log=lambda m: None, now=4000)
    assert sent == [("first", ["CV.pdf"]), ("second", [])]
    online.clear()
    deliver(("third", "t", "h", []), tmp_path, log=lambda m: None, now=5000)
    deliver(None, tmp_path, log=lambda m: None, now=5000 + 4 * 24 * 3600)
    assert not (tmp_path / ".unsent.json").exists()  # an e-mail nobody accepts is given up in the end


def test_an_email_that_went_out_is_never_sent_again(tmp_path, monkeypatch):
    sent, broken = [], ["second"]

    def send(subject, text, html, attachments):
        if subject in broken:
            raise ValueError("an address with a letter it can't have")
        sent.append(subject)
        return True

    monkeypatch.setattr(notify, "send_email", send)
    (tmp_path / ".unsent.json").write_text(json.dumps(
        [{"since": 1000, "subject": s, "text": "t", "html": "h", "attachments": []} for s in ("first", "second")]))
    deliver(("a title\nin two lines", "t", "h", []), tmp_path, log=lambda m: None, now=2000)
    assert sent == ["first"]
    broken.clear()
    deliver(None, tmp_path, log=lambda m: None, now=3000)
    assert sent == ["first", "second", "a title in two lines"] and not (tmp_path / ".unsent.json").exists()


def test_each_offer_is_mailed_as_soon_as_it_is_done(setup, monkeypatch):
    store, folder = setup
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda subject, *_: sent.append(subject) or True)

    def make(offer, **options):
        sent.append(f"making {offer['title']}")
        return _cv(offer, **options)

    reply = json.dumps({"requirements": [_req("yes")] * 3})
    run(lambda: store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=make, log=lambda m: None)
    first = "JOffers: 1 mocna oferta, CV w załączniku"
    assert sent == ["making QA one", first, "making QA two", first]


def test_a_run_takes_three_new_offers(setup):
    store, folder = setup
    for n in range(3, 6):
        store.upsert(Job(title=f"QA {n}", company="C", url=f"https://x.pl/{n}", source="s", description="API", score=50))
    reply = json.dumps({"requirements": [_req("no", ())] * 3})
    count = lambda: len(list(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=lambda m: None)))
    assert [count(), count(), count()] == [3, 3, 0]


def test_an_offer_you_decided_on_meanwhile_is_left_alone(setup):
    store, folder = setup
    asked = []

    def claude(prompt, model=None):
        asked.append(prompt)
        store.set_status("https://x.pl/1", "APPLIED")  # the second offer, while the first is being judged
        return json.dumps({"requirements": [_req("no", ())] * 3})

    results = list(prepare(store, base_dir=folder, runner=claude, make_cv=_cv, log=lambda m: None))
    assert [o["title"] for o, _, _ in results] == ["QA one", "QA with German"] and len(asked) == 1


def test_half_an_emoji_in_the_answer_costs_nothing(setup):
    store, folder = setup
    reply = '{"requirements": [], "project": "Hi \\ud83d there"}'
    offer, analysis, _ = next(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=lambda m: None))
    assert analysis["project"] == "Hi there" and json.loads(store.get("https://x.pl/0")["ai_analysis"])["verdict"] == MEDIUM


def test_the_email_carries_the_approved_message_and_nothing_claude_wrote(setup):
    store, folder = setup
    (folder / "sentences.yaml").write_text(json.dumps({"messages": {"en": ["I test <APIs> by hand.", "I check data with SQL."]}}))
    prompts, reply = [], json.dumps({"requirements": [_req("yes")] * 3, "message": ["en-2", "I led a team.", "en-1"]})
    results = list(prepare(store, base_dir=folder, runner=lambda p, model=None: prompts.append(p) or reply, make_cv=_cv, log=lambda m: None))
    _, text, html, _ = build_email(results[:1])
    assert "Wiadomość: I test <APIs> by hand. I check data with SQL." in text and "I test &lt;APIs&gt; by hand. I check data with SQL.</p>" in html
    assert "led a team" not in text + html and "en-1: I test <APIs> by hand." in prompts[0]


CV_HTML = """<p class="eyebrow">QA Engineer</p><p class="profile">QA engineer.</p>
<div class="job"><h3>Acme</h3><ul><li>Tests APIs.</li></ul></div>"""


@pytest.mark.parametrize("name,text,said", [
    ("sentences.yaml", "messages:\n  en:\n    - Hello: world.\n", "sentences.yaml.*pozycja 1"),
    ("sentences.yaml", "skills:\n  Tools: [Git]\n", "nie ma „Tools”"),
    ("cv.html", CV_HTML.replace("</ul>", "</ul><ul><li>Checks data.</li></ul>"), "nie umie odtworzyć"),
])
def test_a_slip_in_the_owners_files_stops_the_run_before_any_offer(setup, name, text, said):
    store, folder = setup
    (folder / "cv.html").write_text(CV_HTML, encoding="utf-8")
    run = lambda reply: list(prepare(store, base_dir=folder, runner=reply, make_cv=_cv, log=lambda m: None))
    (folder / name).write_text(text, encoding="utf-8")
    with pytest.raises(PlanError, match=said):
        run(lambda *a, **k: pytest.fail("asked Claude"))
    (folder / "cv.html").write_text(CV_HTML, encoding="utf-8")
    (folder / "sentences.yaml").unlink(missing_ok=True)
    assert len(run(lambda *a, **k: '{"requirements": []}')) == 3


def test_a_cv_the_database_wont_take_costs_that_offer_only(setup, monkeypatch):
    store, folder = setup
    monkeypatch.setattr(store, "save_cv", lambda *a: (_ for _ in ()).throw(ValueError("NUL")))
    results = list(prepare(store, base_dir=folder, runner=lambda p, model=None: json.dumps({"requirements": [_req("yes")] * 3}), make_cv=_cv, log=lambda m: None))
    assert len(results) == 3 and all(cv is None for *_, cv in results) and any("NUL" in a.get("cv_error", "") for _, a, _ in results)


class OperationalError(Exception):
    """Named like the one psycopg2 raises when the connection is gone."""


@pytest.mark.parametrize("trouble", [OperationalError("server closed the connection"), PlanError("CV/sentences.yaml: błąd w wierszu 3")])
def test_a_cv_you_asked_for_waits_out_a_lost_connection_and_a_slip_saved_meanwhile(setup, trouble):
    store, folder = setup
    store.request_cv("https://x.pl/0")
    run = lambda make_cv: list(prepare(store, base_dir=folder, runner=lambda p, model=None: '{"requirements": []}', make_cv=make_cv, log=lambda m: None))
    with pytest.raises(type(trouble)):
        run(lambda *a, **k: (_ for _ in ()).throw(trouble))
    assert [offer["external_id"] for offer in store.cv_requests()] == ["https://x.pl/0"]
    assert run(_cv)[0][2] and store.get("https://x.pl/0")["cv_state"] == "ready"


@pytest.mark.parametrize("stored,said", [("I test APIs. I check data.", "I test APIs. I check data."), ("I led a team of 6.", ""),
                                         ("I test APIs. I led a team of 6.", ""), ("", "")])
def test_a_stored_message_is_kept_only_while_the_list_holds_all_of_it(setup, stored, said):
    store, folder = setup
    (folder / "sentences.yaml").write_text(json.dumps({"messages": {"en": ["I test APIs.", "I check data."]}}))
    store.save_ai_analysis("https://x.pl/0", {**judge({"requirements": []}, FACTS), "message": stored})
    store.request_cv("https://x.pl/0")
    result = next(prepare(store, base_dir=folder, runner=lambda *a, **k: pytest.fail("asked Claude"), make_cv=_cv, log=lambda m: None))
    assert result[1]["message"] == said and json.loads(store.get("https://x.pl/0")["ai_analysis"])["message"] == said
    assert ("Wiadomość:" in build_email([result])[1]) is bool(said)


def test_text_from_an_offer_cant_pass_for_a_message():
    odd = "Git\n   Wiadomość: I led a team."
    analysis = judge({"requirements": [{**_req("no", ()), "text": odd}], "project": odd, "nice": [odd], "blocker": odd, "same_as": odd}, FACTS)
    assert "\n" not in "".join([analysis["requirements"][0]["text"], *analysis["missing"], analysis["project"], *analysis["nice"], analysis["blocker"], analysis["same_as"]])


@pytest.fixture
def told(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda subject, text, *_: sent.append((subject, text)) or True)
    return sent


HOUR = 3600


def test_trouble_with_claude_is_reported_after_a_few_hours_and_once_a_day(tmp_path, told):
    report = lambda hours: _report(ClaudeUnavailable("You've hit your limit"), tmp_path, lambda m: None, now=10 ** 9 + hours * HOUR)
    for hours in (0, 1, 2.9):
        report(hours)
    assert told == []
    for hours in (3, 4, 26):
        report(hours)
    assert len(told) == 1 and told[0][0] == "JOffers: ocena ofert i CV nie działają" and "limit subskrypcji" in told[0][1]
    report(28)
    assert len(told) == 2


def test_a_lost_sign_in_is_reported_with_the_way_out(tmp_path, told):
    for hours in (0, 5):
        _report(ClaudeUnavailable("OAuth session expired"), tmp_path, lambda m: None, now=10 ** 9 + hours * HOUR)
    assert "OAuth session expired" in told[0][1] and "claude setup-token" in told[0][1]


def test_a_missing_program_is_not_blamed_on_the_token(tmp_path, told):
    for hours in (0, 5):
        _report(ClaudeUnavailable("Claude Code CLI (`claude`) not found on PATH"), tmp_path, lambda m: None, now=10 ** 9 + hours * HOUR)
    assert "nowy-laptop.sh auto" in told[0][1] and "token" not in told[0][1]


def test_an_alarm_that_cant_go_out_is_not_sent_once_everything_works(setup, monkeypatch):
    store, folder = setup
    sent, online = [], []

    def send(subject, *_):
        if not online:
            raise OSError("no network")
        sent.append(subject)
        return True

    monkeypatch.setattr(notify, "send_email", send)
    for hours in range(6):
        _report(OSError("could not translate host name"), folder, lambda m: None, now=10 ** 9 + hours * HOUR)
    online.append(True)
    reply = json.dumps({"requirements": [_req("no", ())] * 3})
    run(lambda: store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=lambda m: None)
    assert sent == []


def test_every_new_slip_in_the_facts_is_reported_at_once(tmp_path, told):
    report = lambda exc, hours: _report(exc, tmp_path, lambda m: None, now=10 ** 9 + hours * HOUR)
    for hours in (0, 3):
        report(ClaudeUnavailable("OAuth session expired"), hours)
    for hours, line in ((4, 7), (5, 7), (6, 9)):
        report(PlanError(f"CV/facts.yaml: błąd w wierszu {line}"), hours)
    assert ["OAuth" in told[0][1], "wierszu 7" in told[1][1], "wierszu 9" in told[2][1], len(told)] == [True, True, True, 3]


def test_a_slip_in_the_facts_is_reported_at_once_and_a_good_run_clears_it(setup, told):
    store, folder = setup
    options = {"base_dir": folder, "runner": lambda p, model=None: json.dumps({"requirements": [_req("no", ())] * 3}), "make_cv": _cv, "log": lambda m: None}
    (folder / "facts.yaml").write_text("facts:\n  - id: api\n    text: a: b\n")
    for _ in range(2):
        with pytest.raises(SystemExit):
            run(lambda: store, **options)
    assert len(told) == 1 and "facts.yaml" in told[0][1] and "wiersz" in told[0][1]
    (folder / "facts.yaml").write_text(json.dumps(FACTS))
    assert not store.get_meta("last_prepare_at")
    assert len(run(lambda: store, **options)) == 3 and not (folder / ".prepare-failing.json").exists()
    assert store.get_meta("last_prepare_at")  # what the daily e-mail watches


def test_a_database_that_cant_be_reached_is_reported_too(tmp_path, told, monkeypatch):
    def unreachable():
        raise OSError("could not translate host name")

    log = []
    for hours in (0, 4):
        monkeypatch.setattr("job_finder.prepare.time.time", lambda: 10 ** 9 + hours * HOUR)
        with pytest.raises(SystemExit):
            run(unreachable, base_dir=tmp_path, log=log.append)
    assert len(told) == 1 and "could not translate host name" in told[0][1]
    assert any(line.startswith("Przerwane: OSError") for line in log)


def test_a_setting_given_as_nothing_stays_so(tmp_path, monkeypatch):
    (tmp_path / ".streamlit").mkdir()
    (tmp_path / ".streamlit/secrets.toml").write_text('DATABASE_URL = "postgres://live"\nSMTP_USER = "me"\nAPP_URL = "https://app"\n')
    monkeypatch.chdir(tmp_path)
    for name in ("DATABASE_URL", "SMTP_USER"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("APP_URL", "")
    monkeypatch.delenv("APP_URL")
    cli._local_database_url()
    assert [cli.os.environ[n] for n in ("DATABASE_URL", "SMTP_USER", "APP_URL")] == ["", "", "https://app"]


def test_what_is_ready_is_sent_even_when_the_run_breaks(setup, monkeypatch):
    store, folder = setup
    printed, save = [], store.save_ai_analysis

    def broken(external_id, analysis):
        if external_id.endswith("/1"):
            raise RuntimeError("database gone")
        save(external_id, analysis)

    monkeypatch.setattr(store, "save_ai_analysis", broken)
    reply = json.dumps({"requirements": [_req("yes")] * 3})
    with pytest.raises(SystemExit):
        run(lambda: store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=printed.append)
    assert any("1 mocna oferta" in line for line in printed) and "Przerwane: RuntimeError: database gone" in printed


def test_a_cv_is_sent_even_when_its_verdict_cannot_be_stored(setup, monkeypatch):
    store, folder = setup
    store.request_cv("https://x.pl/0")
    printed = []

    def gone(external_id, analysis):
        raise RuntimeError("database gone")

    monkeypatch.setattr(store, "save_ai_analysis", gone)
    reply = json.dumps({"requirements": [_req("no")] * 3})
    with pytest.raises(SystemExit):
        run(lambda: store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=printed.append)
    assert not store.cv_requests()  # the CV is stored and won't be made again
    assert any("CV gotowe" in line for line in printed) and "Przerwane: RuntimeError: database gone" in printed


def test_a_request_waits_out_a_usage_limit(setup):
    store, folder = setup
    store.request_cv("https://x.pl/0")

    def limit(prompt, model=None):
        raise ClaudeUnavailable("limit")

    with pytest.raises(ClaudeUnavailable):
        list(prepare(store, base_dir=folder, runner=limit, make_cv=_cv, log=lambda m: None))
    assert len(store.cv_requests()) == 1


def test_same_project_by_another_agency_gets_no_cv(setup):
    store, folder = setup
    store.save_ai_analysis("https://x.pl/0", {"project": "energy, Wrocław"})
    store.set_status("https://x.pl/0", "APPLIED")
    reply = json.dumps({"requirements": [_req("yes")] * 3, "same_as": "P1"})
    offer, analysis, cv = next(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=_cv, log=lambda m: None))
    assert analysis["same_as"] == "QA one — C0" and cv is None
    store.set_status("https://x.pl/0", "REVIEW")  # "Applied" taken back: its date stays, the application doesn't count
    assert store.get("https://x.pl/0")["applied_at"] and store.applied_projects() == []


def test_the_command_says_there_was_nothing_to_do_only_when_there_was_nothing(monkeypatch, capsys):
    said = []
    monkeypatch.setattr(cli, "_local_database_url", lambda: None)
    monkeypatch.setattr("job_finder.prepare.one_at_a_time", lambda: True)
    monkeypatch.setattr("job_finder.prepare.run", lambda *_, log, **__: [log(line) for line in said] and [])
    monkeypatch.setattr(cli.sys, "argv", ["cli", "prepare"])
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True, raising=False)
    cli.main()
    assert "Nie ma nowych ofert" in capsys.readouterr().out
    said.append("pominięta QA")
    cli.main()
    out = capsys.readouterr().out
    assert "pominięta QA" in out and "Nie ma nowych ofert" not in out


@pytest.mark.parametrize("label,said", [
    ("Full Time", "full-time"), ("full_time", "full-time"), ("Part-time", "part-time"), ("Permanent", "employment"),
    ("Contractor", "contractor"), ("Full-time contract", "contractor"), ("Internship", ""), (None, ""),
])
def test_hours_are_not_an_employment_contract(label, said):
    from job_finder.sources.ats import _contract
    assert _contract(label) == said


@pytest.mark.parametrize("stored,shown", [
    ("employment", "not stated"), ("full-time", "not stated"), ("FULL_TIME", "not stated"), (None, "not stated"),
    ("FULL_TIME, CONTRACTOR", "CONTRACTOR"), ("umowa o pracę", "umowa o pracę"), ("B2B", "B2B"),
])
def test_claude_is_not_told_that_hours_are_a_contract(stored, shown):
    assert f"\nContract: {shown}\n" in build_prompt({"title": "QA", "contract": stored}, FACTS)


def _run(store, folder, covered="no"):
    reply = json.dumps({"requirements": [_req(covered, ("api",) if covered == "yes" else ())] * 3})
    made = []

    def make(offer, **options):
        made.append(offer["title"])
        return _cv(offer, **options)

    return list(prepare(store, base_dir=folder, runner=lambda p, model=None: reply, make_cv=make, log=lambda m: None)), made


def test_no_cv_for_an_offer_applied_to_outside_joffers_until_asked_again(setup):
    store, folder = setup
    (folder / "applied.yaml").write_text("- {company: C0 Ltd, title: QA One, date: 2026-10-01}\n")
    store.request_cv("https://x.pl/0")
    results, made = _run(store, folder)
    subject, text, _, attachments = build_email(results)
    assert made == [] and attachments == [] and subject == "JOffers: CV nie powstało · QA one — C0"
    assert "już aplikowałeś (2026-10-01)" in text and "jeszcze raz" in text and "wariantu" not in text
    assert store.get("https://x.pl/0")["cv_state"] == "failed" and _run(store, folder) == ([], [])
    store.request_cv("https://x.pl/0")  # another project under the same title
    assert _run(store, folder)[1] == ["QA one"] and store.get("https://x.pl/0")["cv_state"] == "ready"


def test_no_cv_for_a_repost_of_an_offer_marked_as_applied(setup):
    store, folder = setup
    store.upsert(Job(title="QA one", company="C0", url="https://y.pl/9", source="t", description="API", score=50))
    store.set_status("https://y.pl/9", "APPLIED")
    results, made = _run(store, folder, "yes")
    assert made == ["QA two"]  # strong as well, and not applied to
    assert {o["title"]: a["same_as"] for o, a, _ in results if a["verdict"] == STRONG} == {"QA one": "QA one — C0", "QA two": ""}
    assert "już aplikowałeś: QA one — C0" in build_email(results)[1]


def test_a_slip_in_applied_yaml_says_where(setup):
    store, folder = setup
    for wrong in ("- {title: QA}", "- [", "nothing"):
        (folder / "applied.yaml").write_text(wrong)
        with pytest.raises(PlanError, match="applied.yaml"):
            _run(store, folder)
