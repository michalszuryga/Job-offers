"""What a tailored CV may say.

Claude picks, it never writes. It sees the sentences the owner has approved, each under a number, and
answers with numbers; the code puts those sentences into a copy of cv.html word for word. They come from
the base CV and from <cv dir>/sentences.yaml, the owner's own list. Text in an answer is never used, so
a made-up claim has no way in. Employers, dates, roles, education, certificates and the layout don't
pass through the model at all.

strangers() is the last look, whatever the rest of the code did: it reads the finished page and names
everything on it that is neither in the base CV nor on the list."""

import json
import re
import unicodedata
from dataclasses import dataclass

import yaml
from bs4 import BeautifulSoup

# What offers ask for, by the name shown in the notes: how much of an offer the CV covers, and which
# tools and skills come first in its lists.
TERMS = {
    "Selenium": r"selenium", "Playwright": r"playwright", "Cypress": r"cypress", "Appium": r"appium",
    "WebdriverIO": r"webdriver\s?io", "Robot Framework": r"robot\s+framework",
    "biblioteki testowe (JUnit, pytest…)": r"junit|testng|pytest|nunit|\bjest\b|mocha",
    "inne narzędzia automatyzacji": r"rest[\s-]?assured|puppeteer|selenide|ranorex|katalon|karate|test\s?complete|espresso|xcuitest|tosca|\buft\b|tricentis",
    "BDD / Cucumber": r"cucumber|gherkin|specflow|\bbdd\b", "Postman": r"postman", "SoapUI": r"soap\s?ui|ready\s?api",
    "SOAP": r"\bsoap\b", "REST": r"\brest(?:ful)?\b(?!\s+of\b|[\s-]*assured)", "GraphQL": r"graphql", "Swagger": r"swagger|openapi",
    "JMeter": r"jmeter|gatling|\bk6\b|loadrunner", "SQL": r"\b(?:ms\s?|pl/)?sql\b", "Oracle": r"\boracle\b",
    "PostgreSQL": r"postgres\w*", "NoSQL": r"nosql|mongo\s?db|dynamodb|cassandra", "Kafka": r"kafka",
    "kolejki (RabbitMQ…)": r"rabbit\s?mq|active\s?mq", "Jira": r"\bjira\b", "Xray": r"\bx-?ray\b",
    "TestRail": r"test\s?rail", "Zephyr": r"zephyr", "Confluence": r"confluence",
    "Azure DevOps": r"azure\s+(?:devops|boards|test\s+plans)", "Git": r"\bgit\b", "GitHub": r"github",
    "GitLab": r"gitlab", "CI/CD": r"\bci\s?/\s?cd\b|\bci\b|continuous\s+(?:integration|delivery|deployment)",
    "Jenkins": r"jenkins", "Docker": r"docker", "Kubernetes": r"kubernetes|\bk8s\b",
    "AWS": r"\baws\b|amazon\s+web", "Azure": r"\bazure\b(?!\s+(?:devops|boards|test))", "GCP": r"\bgcp\b|google\s+cloud",
    "Grafana": r"grafana", "Kibana / Elastic": r"kibana|elastic\w*|\belk\b", "Splunk": r"splunk",
    "inny monitoring": r"datadog|new\s?relic|\bsentry\b|dynatrace", "Java": r"\bjava\b", "JavaScript": r"javascript",
    "TypeScript": r"typescript", "Python": r"\bpython\b", "C# / .NET": r"c#|\.net\b", "PHP": r"\bphp\b",
    "inne języki programowania": r"\bkotlin\b|\bswift\b|\bgroovy\b|\bruby\b|\bgolang\b|\bscala\b",
    "Bash": r"\bbash\b|shell\s+script\w*|powershell", "testy wydajnościowe": r"\bperformance\b|(?:load|stress)\s+test\w*|wydajno\w+",
    "testy bezpieczeństwa": r"\bsecurity\b|penetration|pentest\w*|owasp|testy?\s+bezpiecze\w+",
    "testy mobilne": r"\bmobile\b|android|\bios\b|mobiln\w+", "dostępność (WCAG)": r"accessib\w+|wcag|\ba11y\b|dostępności\s+cyfrow\w+",
    "użyteczność": r"\busability\b|użyteczno\w+", "testy regresji": r"regress\w+|regresj\w+|regresyjn\w+",
    "testy eksploracyjne": r"explorator\w+|eksplorac\w+", "testy integracyjne":
    r"integration\w*|integrac\w+|\bbetween\s+(?:[\w-]+\s+){0,3}?systems\b|\b(?:other|external|third[\s-]party)\s+(?:systems|services)\b",
    "testy end-to-end": r"\be2e\b|end[\s-]to[\s-]end", "testy akceptacyjne (UAT)": r"\buat\b|acceptance\s+test\w*|akceptacyjn\w+",
    "smoke testy": r"\bsmoke\b|\bsanity\b", "testy jednostkowe": r"\bunit\s+test\w*|jednostkow\w+",
    "testy API": r"\bapis?\b", "testy UI": r"\bg?ui\b|\bfront[\s-]?end\b", "testy manualne": r"\bmanual\w*", "automatyzacja": r"automat\w+",
    "plany testów": r"test\s+plan\w*|plan\w*\s+test[óo]w", "przypadki / scenariusze testowe":
    r"test\s+(?:case|scenario)s?\b|test\s+plans\s+(?:and|&)\s+scenarios|(?:przypadk\w+|scenariusz\w*)\s+testow\w+",
    "strategia testów": r"test(?:ing)?\s+strateg\w+|strategi\w+\s+test\w+", "dane testowe": r"test\s+data\b|dan\w+\s+testow\w+",
    "testy oparte na ryzyku": r"risk[\s-]based|analiz\w+\s+ryzyka", "analiza przyczyn": r"root[\s-]cause",
    "mikroserwisy": r"micro-?\s?services?|mikro-?(?:serwis|usług)\w+", "web services": r"web\s?services?",
    "ETL / hurtownie danych": r"\betl\b|data\s+(?:warehouse|migration)\w*|hurtown\w+",
    "logi": r"\blogs\b|\blog\s+(?:analysis|files?|entries)\b|\blog[óo]w\b|\blogi\b",
    "narzędzia AI": r"copilot|claude|chatgpt|\bllms?\b|\bai\b", "machine learning": r"machine\s+learning",
    "Agile / Scrum": r"\bagile\b|\bscrum\b|zwinn\w+", "Kanban": r"kanban", "ISTQB": r"istqb",
    "ochrona zdrowia": r"health\w*|\bmedical\b|medycz\w+|clinical|hospital", "HL7": r"\bhl7\b", "FHIR": r"\bfhir\b",
    "DICOM": r"dicom", "płatności": r"\bpayments?\b|płatno\w+", "fintech": r"fin-?tech", "bankowość": r"\bbank(?:ing|s|ow\w+)?\b",
    "ubezpieczenia": r"insuranc\w+|ubezpiecz\w+", "e-commerce": r"e-?commerce", "telekomunikacja": r"telecom\w*|telekom\w*",
    "automotive": r"automotive", "embedded / sprzęt": r"\bembedded\b|firmware|\bhardware\b", "SAP": r"\bsap\b",
    "Salesforce": r"salesforce", "ERP / CRM": r"\berp\b|\bcrm\b",
    "sektor publiczny": r"public[\s-](?:sector|administration)|government\w*|administracj\w+\s+publiczn\w+",
}
_TERMS = {name: re.compile(pattern, re.I) for name, pattern in TERMS.items()}

# The parts of sentences.yaml; "jobs", "skills" and "messages" hold a list per job, group and language.
LISTS = ("headlines", "openings", "profile")
NAMED_LISTS = ("jobs", "skills", "messages")


class PlanError(ValueError):
    pass


class _Strict(yaml.SafeLoader):
    """YAML takes two slips without a word: of a name given twice it keeps the last list, and a list item
    indented too far becomes the end of the text above it."""

    def construct_mapping(self, node, deep=False):
        names = [key.value for key, _ in node.value if isinstance(key, yaml.ScalarNode)]
        for key, _ in node.value:
            if names.count(key.value) > 1:
                raise yaml.constructor.ConstructorError(problem=f"„{key.value}” jest dwa razy", problem_mark=key.start_mark)
        return super().construct_mapping(node, deep)

    def construct_scalar(self, node):
        start, end = node.start_mark, node.end_mark
        if not getattr(node, "style", None) and re.search(r"\n\s*- ", start.buffer[start.pointer:end.pointer]):
            raise yaml.constructor.ConstructorError(problem="następna pozycja jest za głęboko wcięta", problem_mark=start)
        return super().construct_scalar(node)


def _read_yaml(path):
    """A file the owner edits by hand: a slip in it is named, before any offer is touched."""
    try:
        text = path.read_text(encoding="utf-8")
        data = yaml.load(text, _Strict) or {}
    except UnicodeDecodeError as exc:
        raise PlanError(f"CV/{path.name}: plik ma być zapisany w UTF-8") from exc
    except yaml.YAMLError as exc:
        mark, opened = getattr(exc, "problem_mark", None), getattr(exc, "context_mark", None)
        if mark and opened and mark.line > text.rstrip().count("\n"):
            mark = opened  # never closed: noticed at the end of the file only
        why = exc.problem if isinstance(exc, yaml.constructor.ConstructorError) else "cudzysłów, dwukropek albo wcięcie"
        raise PlanError(f"CV/{path.name}: błąd w wierszu {mark.line + 1 if mark else '?'} ({why})") from exc
    if not isinstance(data, dict):
        raise PlanError(f"CV/{path.name}: plik ma mieć części z nazwami, np. „jobs:”")
    return data


def load_facts(base_dir):
    facts = _read_yaml(base_dir / "facts.yaml")
    if not isinstance(facts.get("facts"), list) or not facts["facts"]:
        raise PlanError("CV/facts.yaml: nie ma listy faktów (wiersz „facts:”)")
    jobs, known = facts.get("jobs") or {}, set()
    if not isinstance(jobs, dict):
        raise PlanError("CV/facts.yaml: część „jobs:” ma mieć wiersze w postaci skrót: Nazwa z CV")
    if jobs:
        soup = BeautifulSoup((base_dir / "cv.html").read_text(encoding="utf-8"), "html.parser")
        shown = {_clean(heading.text).lower() for heading in soup.select(".job h3")}
        for name in jobs.values():
            if _clean(name).lower() not in shown:
                raise PlanError(f"CV/facts.yaml: w cv.html nie ma pracy o nazwie „{name}” (część „jobs:”)")
        if len({_clean(name).lower() for name in jobs.values()}) < len(jobs):
            raise PlanError("CV/facts.yaml, „jobs:”: dwie nazwy dla jednej firmy. Zostaw jedną; nowsza rola w tej firmie to ta nazwa z „+”")
    for n, fact in enumerate(facts["facts"], 1):
        if not isinstance(fact, dict) or not fact.get("id") or not fact.get("text"):
            raise PlanError(f"CV/facts.yaml: fakt nr {n} nie ma id albo text: {str(fact)[:80]}")
        if fact["id"] in known:
            raise PlanError(f"CV/facts.yaml: id {fact['id']} jest dwa razy")
        known.add(fact["id"])
    return facts


def load_sentences(base_dir):
    """sentences.yaml, what the owner has approved beside the base CV's own sentences: {part: [item]} or
    {part: {name: [item]}}. An item is one text, or a list of texts that say the same thing."""
    path = base_dir / "sentences.yaml"
    if not path.exists():
        return {}
    approved = _read_yaml(path)
    for part, value in approved.items():
        if part not in LISTS + NAMED_LISTS:
            raise PlanError(f"CV/sentences.yaml: nieznana część „{part}”")
        named = part in NAMED_LISTS
        if value and not isinstance(value, dict if named else list):
            raise PlanError(f"CV/sentences.yaml: część „{part}” ma być {'podzielona na nazwane listy' if named else 'listą'}")
        lists = (value or {}) if named else {part: value or []}
        for name, items in lists.items():
            where = f"CV/sentences.yaml, „{part}”" + (f" → „{name}”" if named else "")
            if not isinstance(items or [], list):
                raise PlanError(f"{where}: ma być lista")
            for n, item in enumerate(items or [], 1):
                for text in item if isinstance(item, list) else [item]:
                    if not isinstance(text, str) or not _clean(text):
                        raise PlanError(f"{where}, pozycja {n}: to nie jest zwykły tekst; weź go w cudzysłów")
                    if part == "headlines" and ("·" in text or text.count("(") != text.count(")")):
                        raise PlanError(f"{where}, pozycja {n}: sama nazwa stanowiska, bez „·” i lat; z przecinkiem w [a, b] weź ją w cudzysłów")
                    if part == "skills" and (len(split_list(text)) != 1 or text.count("(") != text.count(")") or text.strip()[-1] == ","):
                        raise PlanError(f"{where}, pozycja {n}: jedna umiejętność, bez przecinka; z nawiasem weź ją w cudzysłów")
                    # Also what is left of a sentence cut in two by a comma in [a, b].
                    if part not in ("headlines", "skills") and _clean(text)[-1] not in ".!?":
                        raise PlanError(f"{where}, pozycja {n}: zdanie ma się kończyć kropką; zdania z przecinkiem w [a, b] weź w cudzysłów")
    return approved


def _clean(text):
    """One line, without invisible characters."""
    text = "".join(c for c in unicodedata.normalize("NFC", str(text or "")) if unicodedata.category(c) != "Cf")
    return re.sub(r"\s+", " ", text).strip()


def sentences(text):
    shortened = "".join(rf"(?<!\b{re.escape(word)})" for word in ("e.g.", "i.e.", "approx.", "incl.", "vs.", "B.Sc.", "M.Sc."))
    return [s for s in re.split(rf"(?<=[.!?]){shortened}\s+(?=[A-Z\d])", _clean(text)) if s]


def split_list(text):
    """A comma-separated list; "SQL (MySQL, Oracle)" is one entry."""
    return [e for e in map(_clean, re.split(r",(?![^()]*\))", text)) if e]


def _skill_terms(soup):
    """The <dt> of the Skills list only: Languages uses the same grid."""
    for label in soup.select("p.label"):
        if _clean(label.text).lower() == "skills":
            return label.parent.select("dt")
    return []


_HIDDEN = "[hidden], del, s, template, [style*='display:none' i], [style*='display: none' i], [style*='visibility' i]"


@dataclass(frozen=True)
class Choice:
    text: str
    says: frozenset  # what it tells; a CV takes no two sentences that share anything here
    group: str = ""  # a skill's group


def numbered(prefix, own, items=(), group=""):
    """{number: Choice}: the base CV's own texts first, then the approved ones. A list inside the list holds
    texts that say the same thing; a text may stand in several, e.g. a base one said again in two halves."""
    says = {text: set() for text in own}
    for n, item in enumerate(items or []):
        both = [text for text in own if isinstance(item, list) and text in map(_clean, item)]
        if len(both) > 1:  # one of them would leave the CV for good
            raise PlanError(f"CV/sentences.yaml: „{both[0]}” i „{both[1]}” są w cv.html, więc nie mogą stać na jednej liście. Zrób dwie, po jednym w każdej")
        for text in item if isinstance(item, list) else [item]:
            says.setdefault(_clean(text), set()).add((group, n))
    return {f"{prefix}{n}": Choice(text, frozenset(said or [text]), group) for n, (text, said) in enumerate(says.items(), 1)}


def picked(numbers, choices, most, refused=None):
    """The choices behind the numbers of an answer, in its order. Whatever isn't a number from the list
    is dropped: text that Claude wrote is never used."""
    taken, told = [], set()
    for number in numbers if isinstance(numbers, list) else [numbers] if numbers else []:
        choice = choices.get(number.strip()) if isinstance(number, str) else None
        if choice is None and refused is not None:
            refused.append(_clean(number)[:200])
        if choice and len(taken) < most and not told & choice.says:
            taken.append(choice)
            told |= choice.says
    return taken


class BaseCV:
    """cv.html read into the parts a plan may rearrange, with all that may stand in each of them."""

    def __init__(self, html, facts, approved=None):
        self.html, self.facts, approved = html, facts, approved or {}
        soup = BeautifulSoup(html, "html.parser")
        for part in soup.select(".eyebrow, .profile, .job li, .job .stack, dl dd"):
            if part.css.match(_HIDDEN) or part.select_one(_HIDDEN):  # its text would come out on the finished page
                raise PlanError(f"CV/cv.html: ukryty tekst w „{_clean(part.text)[:60]}…”. Usuń go albo weź w komentarz <!-- -->")
            if part.name != "li" and part.select_one("br, p, div"):
                raise PlanError(f"CV/cv.html: „{_clean(part.text)[:60]}…” ma być bez <br>, <p> i <div>, bo słowa się skleją")
        self.headline = _clean(getattr(soup.select_one(".eyebrow"), "text", ""))
        self.years = self.headline.partition("·")[2].strip()
        self.profile = sentences(getattr(soup.select_one(".profile"), "text", ""))
        if self.profile and self.profile[-1][-1] not in ".!?":
            raise PlanError("CV/cv.html: ostatnie zdanie profilu ma się kończyć kropką")
        # facts.yaml "jobs" gives each heading of the CV a short name: {acme: Acme}.
        prefixes = {_clean(heading).lower(): key for key, heading in (facts.get("jobs") or {}).items()}
        self.jobs, headings = {}, [_clean(getattr(job.h3, "text", "")) for job in soup.select(".job")]
        for n, (job, heading) in enumerate(zip(soup.select(".job"), headings), 1):
            if not heading:
                raise PlanError(f"CV/cv.html: praca nr {n} nie ma nazwy firmy (<h3>)")
            # The newest role comes first. Of two at one employer the older keeps the plain name, and its sentences.
            key = prefixes.get(heading.lower(), heading) + "+" * [h.lower() for h in headings[n:]].count(heading.lower())
            self.jobs[key] = {
                "heading": heading, "dates": _clean(getattr(job.select_one(".dates"), "text", "")),
                "role": _clean(getattr(job.select_one(".role"), "text", "")),
                "bullets": [_clean(li.text) for li in job.select("ul li")],
                "stack": [_clean(s.text) for s in job.select(".stack span:not(.k)")],
            }
        self.skills = {_clean(dt.text): split_list(dt.find_next("dd").text) for dt in _skill_terms(soup)}
        for part, known in (("jobs", self.jobs), ("skills", self.skills)):
            for name in approved.get(part) or {}:
                if name not in known:
                    raise PlanError(f"CV/sentences.yaml: w cv.html nie ma „{name}” (część „{part}:”). Są: {', '.join(known)}")
        self.headlines = numbered("h", [self.headline.partition("·")[0].strip()], approved.get("headlines"))
        self.openings = numbered("o", self.profile[:1], approved.get("openings"))
        self.others = numbered("p", self.profile[1:], approved.get("profile"))
        self.bullets = {key: numbered(f"{key}-", job["bullets"], (approved.get("jobs") or {}).get(key))
                        for key, job in self.jobs.items()}
        self.more_skills, listed = {}, {entry.lower() for entries in self.skills.values() for entry in entries}
        for group, entries in (approved.get("skills") or {}).items():
            fresh = [e for e in entries or [] if not {_clean(w).lower() for w in (e if isinstance(e, list) else [e])} & listed]
            for choice in numbered("", [], fresh, group).values():
                self.more_skills[f"s{len(self.more_skills) + 1}"] = choice
                listed.add(choice.text.lower())

    def full_headline(self, role):
        return role + (f" · {self.years}" if self.years else "")

    def outline(self):
        """Every sentence and skill to pick from, under its number, as the prompt shows them."""
        shown = lambda choices: "\n".join(f"{number}: {choice.text}" for number, choice in choices.items()) or "(none)"
        parts = [f"--- headline ---\n{shown(self.headlines)}", f"--- profile, first sentence ---\n{shown(self.openings)}",
                 f"--- profile, the others ---\n{shown(self.others)}"]
        parts += [f"--- job {key}: {job['role']}, {job['heading']}, {job['dates']} (now {len(job['bullets'])} bullets) ---\n"
                  f"{shown(self.bullets[key])}" for key, job in self.jobs.items()]
        skills = "\n".join(f"{number}: {choice.text} ({choice.group})" for number, choice in self.more_skills.items())
        return "\n\n".join([*parts, f"--- skills the CV doesn't list yet ---\n{skills or '(none)'}"])


def _storable(value):
    """Without NUL and halves of characters: JSON allows both, a file or Postgres doesn't."""
    if isinstance(value, str):
        return value.encode("utf-16", "surrogatepass").decode("utf-16", "ignore").replace("\0", "")
    if isinstance(value, list):
        return [_storable(v) for v in value]
    return {_storable(k): _storable(v) for k, v in value.items()} if isinstance(value, dict) else value


def parse(reply, required):
    """The JSON object in Claude's answer, which may sit in a code fence or behind a sentence."""
    match = re.search(r"\{.*\}", reply or "", re.S)
    try:
        data = _storable(json.loads(match.group(0))) if match else None
    except json.JSONDecodeError as exc:
        raise PlanError(f"not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get(required), (list, dict)):
        raise PlanError(f'no "{required}" in the answer')
    return data


def _filled(taken, choices, own, least):
    """At least `least` choices: the base CV's own fill the gap, in their order."""
    for choice in choices.values():
        if len(taken) < least and choice.text in own and not any(choice.says & other.says for other in taken):
            taken = [*taken, choice]
    return taken


def settle(plan, base):
    """(content, refused): the sentences behind the plan's numbers, and whatever wasn't a number from the list.
    Where the plan has none, the base CV's stay as they are."""
    refused, jobs = [], plan.get("jobs") if isinstance(plan.get("jobs"), dict) else {}
    headline = picked(plan.get("headline"), base.headlines, 1, refused) or list(base.headlines.values())[:1]

    # Who the candidate is comes first and is said once, wherever the answer put it.
    numbers = plan.get("profile") if isinstance(plan.get("profile"), list) else []
    first = [n for n in numbers if isinstance(n, str) and n.strip() in base.openings]
    opening = picked(first, base.openings, 1) or list(base.openings.values())[:1]
    others = picked([n for n in numbers if n not in first], base.others, 3, refused)
    least = min(1, len(base.profile) - 1) if first or others else len(base.profile) - 1
    profile = [c.text for c in opening + _filled(others, base.others, base.profile, least)]
    while len(profile) > 2 and len(" ".join(profile)) > 1.25 * len(" ".join(base.profile)):
        profile.pop()

    bullets = {}
    for key, job in base.jobs.items():
        choices, now = base.bullets[key], len(job["bullets"])
        chosen = picked(jobs.get(key), choices, now, refused)
        bullets[key] = [c.text for c in _filled(chosen, choices, job["bullets"], min(2, now) if chosen else now)]

    skills = {}
    for choice in picked(plan.get("skills_add"), base.more_skills, 6, refused):
        skills.setdefault(choice.group, []).append(choice.text)
    return {"headline": base.full_headline(headline[0].text), "profile": profile, "jobs": bullets, "skills_add": skills}, refused


def offer_text(offer):
    """As much of the offer as Claude reads: the patterns below are slow on a page ten times that long."""
    return f"{offer.get('title') or ''}\n{(offer.get('description') or '')[:15000]}"


def _asked_for(entry, wanted):
    if re.search(rf"(?<!\w){re.escape(entry)}(?!\w)", wanted, re.I):
        return True
    return any(p.search(entry) and p.search(wanted) for p in _TERMS.values())


def _by_relevance(entries, wanted):
    return sorted(entries, key=lambda entry: not _asked_for(entry, wanted))


def render(base, content, offer):
    """cv.html with the content in place; tools and skills the offer names come first in each list."""
    soup, wanted = BeautifulSoup(base.html, "html.parser"), offer_text(offer)
    if soup.select_one(".eyebrow"):
        soup.select_one(".eyebrow").string = content["headline"]
    if soup.select_one(".profile"):
        soup.select_one(".profile").string = " ".join(content["profile"])
    for key, job in zip(base.jobs, soup.select(".job")):
        items = {_clean(li.text): li for li in job.select("ul li")}
        if items:
            bullets = job.ul
            bullets.clear()
            for text in content["jobs"][key]:
                item = items.get(text)
                if item is None:
                    item = soup.new_tag("li")
                    item.string = text
                bullets.append("\n      ")
                bullets.append(item)
            bullets.append("\n    ")
        stack = job.select_one(".stack")
        if stack:
            tools = {_clean(s.text): s.extract() for s in stack.select("span:not(.k)")}
            for name in _by_relevance(tools, wanted):
                stack.append(tools[name])
    for dt in _skill_terms(soup):
        group = _clean(dt.text)
        entries = base.skills[group] + content["skills_add"].get(group, [])
        dt.find_next("dd").string = ", ".join(_by_relevance(entries, wanted))
    return str(soup)


def not_from(text, allowed):
    """What is left of `text` once the allowed sentences are taken off its front, one after another."""
    text = _clean(text)
    while text:
        known = next((s for s in sorted(allowed, key=len, reverse=True) if text == s or text.startswith(f"{s} ")), None)
        if known is None:
            return text
        text = text[len(known):].strip()
    return ""


def strangers(base, html):
    """What on the finished page is neither in the base CV nor on the owner's list (empty = fine)."""
    old, new, found = BeautifulSoup(base.html, "html.parser"), BeautifulSoup(html, "html.parser"), []
    texts = lambda choices: {choice.text for choice in choices.values()}
    if new.select_one(".eyebrow") and _clean(new.select_one(".eyebrow").text) not in map(base.full_headline, texts(base.headlines)):
        found.append(_clean(new.select_one(".eyebrow").text))
    if new.select_one(".profile"):
        found.append(not_from(new.select_one(".profile").text, texts(base.openings) | texts(base.others)))
    for (key, job), element in zip(base.jobs.items(), new.select(".job")):
        found += [text for text in (_clean(li.text) for li in element.select("li")) if text not in texts(base.bullets[key])]
        found += [text for text in (_clean(s.text) for s in element.select(".stack span:not(.k)")) if text not in job["stack"]]
    for dt in _skill_terms(new):
        group = _clean(dt.text)
        allowed = {*base.skills.get(group, []), *(c.text for c in base.more_skills.values() if c.group == group)}
        found += [entry for entry in split_list(dt.find_next("dd").text) if entry not in allowed]
    # The rest of the page has to be the base CV's, to the letter.
    for soup in (old, new):
        for part in [soup.select_one(".eyebrow"), soup.select_one(".profile"), *(job.ul for job in soup.select(".job")),
                     *(dt.find_next("dd") for dt in _skill_terms(soup))]:
            if part:
                part.clear()
        for tool in soup.select(".job .stack span:not(.k)"):
            tool.extract()
    if _clean(old) != _clean(new):
        found.append("coś poza nagłówkiem, profilem, punktami i umiejętnościami")
    return [text for text in found if text]


def check_base(base_dir, facts, approved):
    """A slip in cv.html or in a name on the list, said once and at the start, not with every CV."""
    path = base_dir / "cv.html"
    if path.exists():
        base = BaseCV(path.read_text(encoding="utf-8"), facts, approved)
        odd = strangers(base, render(base, settle({}, base)[0], {}))
        if odd:
            raise PlanError(f"CV/cv.html: tego układu program nie umie odtworzyć: {'; '.join(odd)[:300]}")


def coverage(offer, text):
    """{"found": [...], "missing": [...]}: what the offer names, and whether `text` names it too."""
    wanted = [name for name, pattern in _TERMS.items() if pattern.search(offer_text(offer))]
    return {"found": [n for n in wanted if _TERMS[n].search(text)],
            "missing": [n for n in wanted if not _TERMS[n].search(text)]}


def weakest_dropped(content, base):
    """The same content one bullet shorter (the oldest job's last one), or None when each job is at its minimum."""
    for key in reversed(list(content["jobs"])):
        if len(content["jobs"][key]) > 2:
            return {**content, "jobs": {**content["jobs"], key: content["jobs"][key][:-1]}}
    return None
