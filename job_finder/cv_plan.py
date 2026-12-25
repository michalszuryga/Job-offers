"""What a tailored CV may say.

Claude answers with a small JSON plan: sentences, and the ids of the facts behind each one. The
rest is code. Every sentence is checked against the fact bank (<cv dir>/facts.yaml) and the base
CV, a refused one gives way to the base CV's own wording, and the accepted ones are written into
a copy of cv.html. Employers, dates, roles, education, certificates and the layout never pass
through the model, so it can't change them.

Each word of a new sentence comes from that evidence or from a short list of plain ones. That is not
enough: "changed requests in Postman" has only true words when a fact says "viewed requests". So a
clause of the sentence is compared with one clause of the facts at a time:
- a deed other than plain testing, and a word that raises a claim (built, main, every, automated, a
  number of years), must be said there of the same thing;
- what a fact says somebody else did proves nothing;
- what makes a fact smaller (once, helped, read only) must not go missing;
- things that no job had together must not be put together, and "now" is for the present job only.

The check rather refuses an honest sentence than lets a doubtful one through: the base CV's own
wording is always there to take its place. What code can't see is left to the second reading
(tailor_cv.py) and to the owner, who gets the list of every new sentence."""

import json
import re
import unicodedata
from dataclasses import dataclass

import yaml
from bs4 import BeautifulSoup

# What offers ask for, by the name shown in the notes. A sentence may use one of these only when
# the facts it can draw on do; the same list measures how much of an offer the CV covers.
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
# Groups whose words all mean the same. In the others each word is a product or a kind of work of
# its own: a fact about Elastic doesn't show Kibana.
_ONE_THING = {"REST", "PostgreSQL", "AWS", "GCP", "Kubernetes", "testy API", "testy manualne", "testy regresji", "testy eksploracyjne",
              "testy integracyjne", "testy end-to-end", "testy akceptacyjne (UAT)", "plany testów", "przypadki / scenariusze testowe",
              "automatyzacja", "sektor publiczny", "logi"}
# What belongs to the person, not to one job.
_PERSONAL = {"Agile / Scrum", "Kanban", "ISTQB"}
# What a product is about, so said of a whole job rather than of one task in it.
_DOMAINS = {"ochrona zdrowia", "płatności", "fintech", "bankowość", "ubezpieczenia", "e-commerce", "telekomunikacja", "automotive",
            "sektor publiczny"}
# Where work is written down, which says nothing of how it was done.
_TRACKERS = {"Jira", "Xray", "TestRail", "Zephyr", "Confluence", "Azure DevOps"}
_KINDS = {name for name in TERMS if name.startswith("testy ") and name not in ("testy manualne", "testy oparte na ryzyku")} | {
    "smoke testy", "dostępność (WCAG)", "użyteczność"}
# A tool of automation, or the word itself. What was automated is a claim of its own.
_AUTOMATION = {"automatyzacja", "Selenium", "Playwright", "Cypress", "Appium", "WebdriverIO", "Robot Framework",
               "biblioteki testowe (JUnit, pytest…)", "inne narzędzia automatyzacji", "BDD / Cucumber"}

# Words that raise what a sentence claims. Allowed only where the facts say them of the same thing.
_STRENGTH = re.compile(
    r"\b(?:led|lead(?:s|ing|er|ership)?|headed|manag\w+|own(?:ed|ing|ership)|design\w*|architect\w*|built|build(?:s|ing)?"
    r"|develop(?:ed|ing|s)?|creat\w+|maintain\w*|establish\w*|introduc\w+|implement\w*|mentor\w*|coach\w*|train(?:ed|ing|s)?"
    r"|expert\w*|advanced|extensive\w*|deep\w*|strong\w*|solid|proven|senior|principal|speciali[sz]\w+|specialist|profound"
    r"|in-depth|comprehensive\w*|sole(?:ly)?|independent\w*|single-handed\w*|reduc\w+|increas\w+|improv\w+|saved|saving"
    r"|cut(?:ting)?|accelerat\w+|optimi[sz]\w+|streamlin\w+|spearhead\w*|transform\w*|certified|scratch|responsible"
    r"|responsibilit\w+|accountable|support\w*|monitor\w*|success\w*|significant\w*|award\w*|coordinat\w+|supervis\w+|administ\w+|configur\w+|deploy\w*"
    r"|head|overs(?:aw|ee\w*|ight)|direct(?:ed|ing|ors?)|in\s+charge|answer\w*\s+for|hir(?:ed|ing)|recruit\w*|owners?|own|chief|master\w*|developer|engineered|programm\w+|cod(?:e|ed|ing)"
    r"|main(?:ly)?|focus\w*|ran|run(?:s|ning)?|wrote|writ(?:es?|ing|ten)|most(?:ly)?|primar\w+|larg\w+|full(?:y)?|entire\w*|whole|every|all|only|alone|weekly|always|regular(?:ly)?|frequent\w*|often|many|several"
    r"|set(?:s|ting)?\s+up|go[\s-]to(?=\s+\w)|number\s+one|perform(?:s|ed|ing)?|execut\w+|conduct\w*|help(?:s|ed|ing)?|assist\w*|real|live"
    r"|fluent\w*|native|bilingual|proficien\w+|skilled|highly|excellent|outstanding|exceptional|passionate|seasoned|veteran|rigorous\w*)\b", re.I)
# The ones that say how much of the work it was.
_SCOPE = re.compile(r"main(?:ly)?|focus\w*|most(?:ly)?|primar\w+|full(?:y)?|entire\w*|whole|every|all|only|weekly|always|regular(?:ly)?|frequent\w*|often|many|several", re.I)
# The ones that say what the thing itself is like.
_HOW = re.compile(r"real|live|larg\w+|full", re.I)
# Other people, and things that share a stem with a claim: "worked with developers", "document
# management", "heart monitors". They prove nothing about the candidate.
_MENTION = re.compile(
    r"\b(?:claude\s+code|fully\s+remote(?:ly)?|head\s+office|(?:the|our)\s+build\s+\w+|(?!(?:and|or|also|then|now|currently|who|that)\b)\w+\s+monitors|\w+\s+management|management\s+\w+|development(?:\s+teams?)?|\w+\s+administration|developers?|designers?|managers?|architects?"
    r"|administrators?|leaders?|trainers?|experts|specialists|(?:product|process)\s+owners?|(?:team|tech|test|qa|project)\s+leads?)\b", re.I)
_PEOPLE = re.compile(r"\b(?:developers|designers|managers|architects|administrators|leaders|trainers|experts|specialists|(?:product|process)\s+owners"
                     r"|(?:team|tech|test|qa|project)\s+leads|development\s+teams?)\b", re.I)
# What a tester does whatever the facts say. Any other deed is compared with them like a strong word.
_TESTING = set("""analyse capture check collaborate combine compare confirm cooperate cover describe detect discover discuss enter examine
explore find follow go identify include inspect investigate list locate look match note notice observe query read record repeat report
reproduce retest see test trace track try use used uses using validate verify view watch work""".split())
# General verbs, harmless in "messages sent between systems", a deed in "sends messages" and "to change requests".
_ACTS = set("""add answer arrange call change collect correct define deliver document exchange explain fix form gather give hand
handle hold integrate keep make migrate modify move order organise place plan prepare prioritise process produce promote put release
remove resolve respond send set show start stop structure take turn update""".split())
_PAST = {"made": "make", "gave": "give", "kept": "keep", "held": "hold", "took": "take", "sent": "send", "went": "go", "put": "put",
         "set": "set", "goes": "go", "taught": "teach", "met": "meet", "told": "tell", "found": "find", "saw": "see", "agreed": "agree"}
# Words in -ed that say what a thing is like.
_QUALITIES = set("""automated advanced based certified detailed distributed expected experienced limited needed related repeated
required skilled unexpected varied""".split())
# In their base form these are things more often than deeds.
_THINGS_TOO = {"answer", "call", "document", "form", "order", "place", "plan", "process", "release", "structure"}
# After these a verb says what the candidate did.
_OPENS = {"", "and", "or", "then", "also", "i", "but"}
_NO_OBJECT = set("""a after and are as at before between but by during for from in into is made of on or so that the through to until was were
when where which while with""".split()) - {"a", "the"}
# "Ran regression tests", "wrote test cases" is testing; "ran Kafka", "wrote tests in Java" is something else.
_ROUTINE = re.compile(r"\b(?:ran|run(?:s|ning)?|perform(?:s|ed|ing)?|execut(?:es?|ed|ing)|conduct(?:s|ed|ing)?)\s+(?:[\w-]+,?\s+){0,6}?"
                      r"(?:tests?|testing|checks?|cases|queries|suites?|scenarios|scripts?)\b"
                      r"|\b(?:wrote|writ(?:es?|ing|ten)|prepar(?:es?|ed|ing))\s+(?:(?!automat)[\w-]+,?\s+){0,4}?(?:cases|queries|scenarios|checklists|reports?|steps|down)\b"
                      r"|\bdocument(?:s|ed|ing)?\s+(?:[\w-]+,?\s+){0,3}?(?:defects|bugs|issues|problems|failures|findings|results|steps|tests)\b"
                      r"|\b(?:tests?|checks?|suites?)\s+(?:that\s+)?(?:ran|run|running)\b|\b(?:failed|test|last|previous)\s+runs?\b", re.I)
# In "wrote test cases and the test strategy" only the first half is routine.
_ROUTINE_AND = re.compile(rf"({_ROUTINE.pattern})\s*,?\s*(?:and|or)\s+(?=(?:the|an?)\s)", re.I)
# One deed in other words.
_SAME = {"creat": "create wrote write written build built develop add implement prepare produce make", "lead": "led lead headed",
         "run": "run ran execute perform conduct", "chang": "change update correct modify fix maintain keep",
         "main": "main most primary focus", "support": "support help assist"}
# What makes a fact smaller than it sounds, by kind: how much of it there was, whose work it was, how deep it
# went. A sentence about something the facts only mention like that has to say so too. These limit what comes
# after them ("simple queries"), or everything around them:
_ALL_OF_IT = re.compile(r"one-off|once|occasional\w*|sometimes|rare\w*|partly|(?:small\w*|minor)\s+part\b|read[\s-]only", re.I)
_ONE_TIME = re.compile(r"\b(?:during|in|on|at|over)\s+(?:only\s+|just\s+|an?\s+)?(?:one|single|few|some)$", re.I)
_LIMITS = (r"one-off|once(?!\s+(?:an?|every|per)\b)|one(?!\s+of\b)|single|few|some|occasional(?:ly)?|sometimes|rare(?:ly)?|small(?:er)?|minor|partly"
           r"|tr(?:y|ies|ied|ying)|on\s+the\s+side",
           r"support\w*|help(?:s|ed|ing)?|assist\w*|(?:took|takes?|taking)\s+part|participat\w+",
           r"simple|basics?|basic\s+level|read[\s-]only|beginner")
_LIMITS = [re.compile(rf"\b(?:{words})\b", re.I) for words in _LIMITS]
_NOW = re.compile(r"\b(?:currently|now|nowadays|today|presently|at\s+(?:present|the\s+moment))\b", re.I)
# Words that are harmless in this company only: the people next to a tester, and their fixes.
_HARMLESS = re.compile(r"\bdevelopment\s+teams?\b|\bdevelopers\b|\b(?:after|of|for|verif\w+|check\w*|retest\w*|confirm\w*)\s+"
                       r"(?:(?:each|every|the|a|new|bug|defect)\s+)*fix(?:es|ed\s+(?:bugs|defects|issues))?\b", re.I)
# Where one statement ends and the next begins, the links of a list, and what ties two things together.
_SPLIT = re.compile(r"[;:–—]|\b(?:alongside|besides|next\s+to|while|but)\b", re.I)
_LINK = re.compile(r"(,\s*(?:(?:and|or)\s+)?|\b(?:and|or)\s+)", re.I)
_TIE = re.compile(r"\b(?:with|using|in|via|through|by|on|for|of|from|to|between|across|within|at)\b", re.I)
_PRONOUN = re.compile(r"\b(?:them|they|it|its|their|these|those)\b", re.I)
# What a fact denies proves nothing either: "did not build or administer them", "Selenium: never used".
_DENIED = re.compile(
    r"(?:[^.;:()]*[:–—]\s*(?=(?:not|never|no|none)\b)|[^.;:,()]*\b(?:is|are|was|were|does|do|did|has|have)\s+(?=(?:not|never)\b))?"
    r"\b(?:not|never|no|without|none)\b(?:(?!\bbut\b)[^.;:)])*", re.I)
# Nor does what somebody else did: "built by the developers", "the pipeline belonged to DevOps", "a friend
# who built the site", "the product owner decides".
_SOMEBODY = (r"(?:(?:(?:the|an?|another|other|our|their)\s+)?(?:[\w-]+\s+){0,2}?"
             r"(?:developers?|devops|clients?|customers?|vendors?|friends?|managers?|analysts?|architects?|designers?|owners?|office|departments?)"
             r"|(?:another|other|an?\s+(?:senior|junior|former))\s+(?:[\w-]+\s+)?(?:testers?|engineers?|colleagues?|leads?|teams?)"
             r"|(?:the\s+)?others|(?:an?\s+)?colleagues?|the\s+(?!(?:qa|test|testing|scrum|agile|whole|same)\b)[\w-]+\s+teams?)")
_BY_THEM = re.compile(rf"[^.;,()]*\b(?:by\s+(?:{_SOMEBODY}|(?:(?:the|an?|our)\s+(?:\w+\s+){{0,2}}?)?(?:teams?|engineers?|testers?|leads?))"
                      rf"|(?:belong\w*\s+to|c[oa]mes?\s+from)\s+{_SOMEBODY})\b[^.;,()]*", re.I)
_THEY = re.compile(rf"(?<!\bas )\b{_SOMEBODY}\s+(?:(?:who|that|which)\s+)?(?:(?:had|has|have)\s+)?(?P<did>[\w'’-]+)", re.I)
# Other people are worked with or reported to. Anything else about them is a claim of rank: "ran a
# team", "one of the leads", "the work of other testers".
_GROUP = set("""team teams testers engineers developers designers managers analysts architects administrators leads leaders experts
specialists owners trainers colleagues juniors interns people others members department departments group groups staff""".split())
_AMONG = set("in within with to for from by across alongside between of".split())
# What such a group may be like. After any other strong word it is what the claim is about: "in QA led a team".
_LIKE = set("all every full large larger lead own principal senior several skilled strong support whole".split())
_NUMBER_WORDS = set("""two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen
eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety dozen dozens hundred hundreds thousand thousands
million millions decade decades half halved double doubled doubling triple tripled twice percent couple""".split())
# The only certificate a sentence may name is the testers' own, by its name; a degree has its section.
_ISTQB = re.compile(r"(?:\bholds?\s+(?:an?|the)\s+)?\bistqb(?:\W+(?:certified|tester|foundation|level|ctfl|certificate|certification)\b)*|\bcertified\s+tester\b", re.I)
_CERTIFICATE = re.compile(
    r"\b(?:certif\w+|degrees?|diplomas?|bachelor\w*|graduat\w+|stud(?:y|ied|ies)|universit\w+|polytechnic|computer\s+science)\b"
    r"|\bistqb[\s-]+(?!certif|tester\b|foundation|level|ctfl|and\b|or\b|in\b|who\b|with\b)\w", re.I)
_TITLE = re.compile(r"(?:[\w-]+\s+){0,3}?(?:engineer|analyst|specialist|tester|developer|programmer|consultant|architect|manager|coordinator)\b", re.I)

# The offer's role name may replace the headline only when it is the same kind of role: no
# seniority, no automation or development title the owner never held.
_ROLE = re.compile(
    r"^(?=.*\b(?:QA|SQA|Test|Testing|Tester|Quality Assurance)\b)"
    r"(?:(?:Manual|Software|Application|Web|API|QA|SQA|Test|Testing|Quality Assurance)\s+){0,3}(?:Engineer|Analyst|Specialist|Tester)$", re.I)

# Words any tester's CV may use, whatever the facts say.
_PLAIN = set("""a able about across after alongside also among an and any app application applications apps are as at background based be been before between both
bug bugs but by case cases check checked checking checks clear clearly comfortable company covered covering data day details different
during engineer engineers environment environments experience experienced familiar feature features
finding flows for from functionality further had has have his how i in including into is issue issues it its
know knowledge knows like my new not of on one or other others our out part personal plus practical
product products project projects qa quality release releases report reported
reporting reports results s same since so software step steps such system systems team teams test tested
tester testers testing tests than that the their them then these they this those through to together under up use used user
users uses using verified verifies verify verifying was well were what when where whether which while who why
with within work worked working works year years you your""".split())
# More words that promise nothing, in any form ("compare" covers compared). No features, tools, domains or people here.
_NEUTRAL = """actual add additional again already analyse analysis answer appear behave behaviour behavior behind call came capture
cause certain change collaborate combine common compare comparison condition confirm consistent contain content
cooperate correct cover current date defect describe description detail detect did difference discover discuss do
document documentation does domain done down edge empty end enter error examine example exchange exist expect
explore failure fail field find follow form found function gap general give go gone
hand handle happen hold identify include incorrect information input inspect
instead invalid investigate item keep kind list locate look make match message method minor miss moment move
necessary need negative next normal note notice number object observe occur old once original outcome output page pass path
place point positive possible previous problem produce proper query
question range reach read reason receive record reference relate relevant remain repeat repeated reproduce request respond response retest
return right role sample scenario screen see send separate sequence show shown side similar simple situation small source
specific specification start state status stop structure summary take task text thing time tool topic toward trace track try turn type typical unexpected until update usual valid validate value variant
version view visible wait watch way went word wrong""".split()
# What a whole career in testing can be described with. Next to a number of years anything else (a tool, a domain, a
# kind of testing) needs a fact, or the base CV's own sentence, that gives it the same number.
_CAREER_WORDS = set("""a an and as at commercial engineer experience for in includes including of on overall professional project projects qa quality assurance
scrum agile software sqa team teams test tester testing tests the to total with work working works""".split())
_FILLER = set("a an and any as at by each every for from in into of on or over per than the to who with".split())


class PlanError(ValueError):
    pass


def load_facts(base_dir):
    """facts.yaml, which the owner edits by hand: a slip in it is named, before any offer is touched."""
    try:
        facts = yaml.safe_load((base_dir / "facts.yaml").read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        raise PlanError(f"CV/facts.yaml: błąd w wierszu {mark.line + 1 if mark else '?'} (cudzysłów, dwukropek albo wcięcie)") from exc
    if not isinstance(facts, dict) or not isinstance(facts.get("facts"), list) or not facts["facts"]:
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
    for n, fact in enumerate(facts["facts"], 1):
        if not isinstance(fact, dict) or not fact.get("id") or not fact.get("text"):
            raise PlanError(f"CV/facts.yaml: fakt nr {n} nie ma id albo text: {str(fact)[:80]}")
        if fact["id"] in known:
            raise PlanError(f"CV/facts.yaml: id {fact['id']} jest dwa razy")
        known.add(fact["id"])
    return facts


def _clean(text):
    """One line, without the invisible characters that would hide a word from the check."""
    text = "".join(c for c in unicodedata.normalize("NFKC", str(text or "")) if unicodedata.category(c) != "Cf")
    return re.sub(r"\s+", " ", text).strip()


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\d])", _clean(text)) if s]


def split_list(text):
    """A comma-separated list; "SQL (MySQL, Oracle)" is one entry."""
    return [e for e in map(_clean, re.split(r",(?![^()]*\))", text)) if e]


def _words(text):
    """[(word, whether a comma, a bracket or a full stop follows)], split at slashes and hyphens too."""
    found = re.finditer(r"([^\W_][\w+#%.,]*)(\s*[;:()])?", re.sub(r"[/\-–—’']", " ", text))
    return [(m[1].rstrip(".,"), m[1][-1] in ".," or bool(m[2])) for m in found if m[1].rstrip(".,")]


def _tokens(text):
    """Words as they stand: "CI/CD" -> CI, CD."""
    return [word for word, _ in _words(text)]


def _stem(word):
    """A rough root: tests, tested, testing, tester -> test."""
    word = _PAST.get(word.lower(), word.lower()).replace("yse", "yze").replace("ysi", "yzi")
    if word.startswith("production"):  # not a form of "product"
        return word
    if word in ("tester", "testers"):  # a person, not a form of "test"
        return "tester"
    if word.endswith("ly") and len(word) > 5:
        word = word[:-2]
    for suffix in ("ations", "ation", "ating", "ated", "ates", "ate", "ions", "ion", "ing", "ies", "ied", "ed", "ers",
                   "er", "es", "s", "e", "y"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            word = word[:-len(suffix)]
            return _stem(word[:-1] if len(word) > 3 and re.search(r"([bdgmnprt])\1$", word) else word)
    return word


_NEUTRAL, _TESTING, _ACTS, _THINGS_TOO = ({_stem(word) for word in words} for words in (_NEUTRAL, _TESTING, _ACTS, _THINGS_TOO))
_SAME = {_stem(word): root for root, words in _SAME.items() for word in words.split()}


def _even(text):
    """The same thing in the same words: how often, and what looking after something is."""
    for said, plainly in ((r"\beach\b(?!\s+(?:in|of|at|on|with|for)\b)", "every"), (r"\b(?:daily|everyday|day[\s-](?:to|by)[\s-]day)\b", "every day"),
                          (r"\bke(?:pt|eps?|eping)\s+([^,.;]+?)\s+(?:up[\s-]to[\s-]date|running)\b", r"maintained \1"),
                          (r"\blook(?:ed|s|ing)?\s+after\b", "maintained"), (r",?\s*\bas\s+well\s+as\b", " and")):
        text = re.sub(said, plainly, text, flags=re.I)
    return text


def _past(word):
    return word in _PAST or word in ("built", "chose", "did", "led", "ran", "read", "wrote") or word.endswith("ed") and word not in _QUALITIES


def _own(text):
    """(the text without what somebody else did, those parts)"""
    theirs, at = [m[0] for m in _BY_THEM.finditer(text)], 0
    text = _BY_THEM.sub(" ", text)
    while m := _THEY.search(text, at):
        did, at = m["did"].lower(), m.start() + 1
        if _past(did) or did.endswith("s") and (_STRENGTH.fullmatch(did) or _stem(did) in _TESTING | _ACTS | {"choo", "decid"}):
            end = m.end() + re.search(r"[.;:,()]|$", text[m.end():]).start()
            theirs.append(text[m.start():end])
            text = f"{text[:m.start()]} {text[end:]}"
    return text, theirs


class Evidence:
    """The texts a sentence may draw on; `lists` holds the bare names of tools, which say nothing of what was
    done with them. A claim is compared with one clause of the texts at a time."""

    def __init__(self, *texts, lists=()):
        self.texts, self.lists = [t for t in texts if t], [t for t in lists if t]
        self.text = " \n ".join(self.texts + self.lists)
        own = [_own(_even(t)) for t in self.texts]
        said = [s for text, _ in own for s in sentences(_DENIED.sub(" ", text))]
        self.parts = said + self.lists
        self.shown = " \n ".join(self.parts)
        tokens = _tokens(self.shown)
        self.words, self.stems = {t.lower().rstrip("s") for t in tokens}, {_stem(t) for t in tokens}
        if self.has("sql"):
            self.stems.add(_stem("database"))
        self.clauses = [_read(clause, fact=True) for part in self.parts for clause in _clauses(part)]
        self.counts = [(*count[:3], {_stem(w) for w in _tokens(part)}) for part in self.parts for count in _counts(part)]
        self.spans = [span for part in self.parts for span in _spans(part, narrow=True)]
        self.automated = set().union(*map(_automated, self.parts))
        self.together = [_named(part) for part in said]
        self.limited = _limited([clause for part in said for clause in _clauses(part)])
        # What was tested, but only by others.
        self.theirs = {w for _, parts in own for part in parts if _tested(part) for w in _about(part)} - {
            w for part in said for clause in _clauses(part) for w in _tested(clause)}
        # Only for the whole CV: the things of each job, general fact and profile sentence; the words of every job.
        self.places, self.always = [], set()
        self.now = []  # the evidence of each present job

    def has(self, word):
        return word.lower().rstrip("s") in self.words


def _about(text):
    """The telling words of a text: not the plain ones, nor the ones that only raise it."""
    return {_stem(w) for w in _tokens(_NOW.sub(" ", _STRENGTH.sub(" ", text))) if w.lower() not in _PLAIN and not _is_number(w)} - _NEUTRAL


def _named(text):
    return {name for name, pattern in _TERMS.items() if pattern.search(text)}


def _found(pattern, text):
    return {re.sub(r"[\W_]+", "", m.group(0).lower()).rstrip("s") for m in pattern.finditer(text)}


def unproven(text, evidence):
    """The TERMS that `text` names and `evidence`, a text too, doesn't."""
    names = []
    for name, pattern in _TERMS.items():
        used, known = _found(pattern, text), _found(pattern, evidence)
        if (used and not known) if name in _ONE_THING else used - known:
            names.append(name)
    return names


def _is_number(word):
    return word.lower() in _NUMBER_WORDS or bool(re.fullmatch(r"\d[\d.,]*[%+]?", word))


def _counts(text):
    """[(number, what it counts, the telling word before it, the words in between)]: 120, "case" and "test" in
    "120 test cases of the API", "team" in "a team of seven"."""
    words, found = _words(text), []
    for n, (word, ends) in enumerate(words):
        if not _is_number(word):
            continue
        counted, m = "", n
        while not words[m][1] and m < n + 4 and m + 1 < len(words) and words[m + 1][0].lower() not in _FILLER:
            m += 1
            counted = words[m][0].lower().rstrip("s")
        kind = {_stem(w) for w, _ in words[n + 1:m]} - _SMALL - _NEUTRAL
        m = n - 1
        while m > 0 and words[m][0].lower() in _FILLER and not words[m][1]:
            m -= 1
        before = words[m][0].lower() if m >= 0 and not words[m][1] else ""
        found.append((word.lower(), counted, "" if before in _FILLER else before, kind))
    return found


def _unknown(text, evidence):
    """Words neither plain nor in the facts, names the facts don't have, numbers of something else."""
    found = [number for number, counted, before, kind in _counts(_SPAN.sub(" ", text)) if not any(
        number == known and (counted and counted == what or before and before == after) and kind <= words
        for known, what, after, words in evidence.counts)]
    for sentence in sentences(_HARMLESS.sub(" ", _ISTQB.sub(" ", text) if evidence.has("istqb") else text)):
        for n, token in enumerate(_tokens(sentence)):
            name = any(c.isdigit() or c.isupper() for c in token[1:]) or n and token[0].isupper()
            # The strong words are compared with the facts by _overstated.
            if not _is_number(token) and not evidence.has(token) and (name or not (
                    token.lower() in _PLAIN or _STRENGTH.fullmatch(token) or _stem(token) in _NEUTRAL or _stem(token) in evidence.stems)):
                found.append(token)
    return found


@dataclass
class Clause:
    marks: list  # [(a strong word or a deed, its root, the words of its object, the last word of each part of the
    #               object, the TERMS said next to it)]
    about: set   # the telling words
    words: set   # all words
    names: set   # the TERMS


_OBJECT_ENDS = (r"\b(?:in|for|with|of|on|at|by|to|from|using|alongside|as|while|that|which|who|during|before|after|so|through"
                r"|into|against|between|until|when|where|how|following|according|per|based\s+on)\b")
_SMALL = {_stem(w) for w in "a an the and also be had has have it its my new our part job role that their them they this what work".split()}
# "Created, updated and ran [the tests]"; "prepared test data [and verified imports]".
_VERBS = re.compile(r"^(?:\s*(?:,\s*(?:(?:and|or)\b)?|(?:and|or)\b)\s*(?:then\s+|also\s+)?(?!(?:%s)\b)(?:\w+(?:ed|es|s|ing)|%s)\b)+"
                    % ("|".join(_QUALITIES), "|".join(_PAST)), re.I)
_NEW_VERB = re.compile(r"\s*(?:then\s+|also\s+|to\s+)?(?:(?:verif|analy[sz]|compar|investigat|reproduc|validat|us)(?:y|e|ies|es|ied|ed|ying|ing)"
                       r"|(?:check|test|report|retest|work|follow|collect|prioriti[sz])ed|read|works|follows)\b", re.I)


def _object(word, rest, fact=False):
    """What a strong word is about, "Developed [web applications] in JavaScript": the words of it, and the last
    word of each of its parts. In a fact all of its list counts, in a new sentence the first entry."""
    rest = _VERBS.sub(" ", _STRENGTH.sub(" ", re.split(r"[;:()–—]", rest)[0]))
    rest = re.sub(r"^\W*(?:(?:(?:the|all|our|some)\s+)?work\s+)?(?:for|of|on|with|in)\b", " ", rest, flags=re.I)
    phrase = next(filter(_tokens, re.split(_OBJECT_ENDS if fact else f",|{_OBJECT_ENDS}", rest, flags=re.I)), "")
    parts = re.split(r",|\b(?:and|or)\b", phrase, flags=re.I)
    parts = parts[:next((n for n, part in enumerate(parts) if n and _NEW_VERB.match(part)), None)]
    parts = [part for part in ([t for t in _tokens(part) if _stem(t) not in _SMALL] for part in parts) if part]
    parts = parts[:1 if _SCOPE.fullmatch(word) else None]
    # In "Selenium and Java tests" all of it is about the tests.
    heads = [part[-1] for part in parts]
    heads = [head for head in heads[:-1] if _named(heads[-1]) or not _named(head)] + heads[-1:]
    about = {_stem(w) for part in parts for w in part}
    if phrase and not fact and not _SCOPE.fullmatch(word):  # "wrote the test strategy for the portal" says something of the portal too
        after = re.match(rf"(?:\s*(?:for|of)\b(?:(?!{_OBJECT_ENDS}).)+)*", rest[rest.find(phrase) + len(phrase):], re.I)[0]
        for part in re.split(r",|\b(?:and|or|for|of)\b", after, flags=re.I):
            about |= {_stem(w) for w in [t for t in _tokens(part) if _stem(t) not in _SMALL][-1:]}
    place = re.search(r"\bto\b(.+)", rest, re.I) if _stem(word) == "add" and not fact else None
    if place:  # "added tests to the pipeline" says something of the pipeline too
        about |= {_stem(w) for w in _tokens(re.split(rf",|\b(?:and|or)\b|{_OBJECT_ENDS}", place[1], flags=re.I)[0])[-1:]} - _SMALL
    return about, set(map(_stem, heads))


def _deeds(text, fact=False):
    """[(verb, its root, where it ends)]: what a clause says somebody did, besides plain testing. "Sent messages",
    "messages sent in Postman", "to send messages", "sending of messages"; but in "tests messages sent between
    systems" the sending is no deed of the candidate."""
    found, before, earlier, described, infinitive = [], "", "", False, False
    for m in re.finditer(r"[^\W_][\w'’-]*|[^\w\s]", text):
        word, follows = m[0].lower(), re.match(r"\s+([\w-]+)", text[m.end():])
        if not word[0].isalnum():
            before = earlier = ")" * (word == ")")
            continue
        root, opens = _stem(word), before in _OPENS and earlier not in ("new", "existing", "old")
        follows = follows[1].lower() if follows else ""
        has_object = bool(follows) and follows not in _NO_OBJECT and not follows.endswith("ed")
        past = (word in _PAST or word.endswith("ed") and word not in _QUALITIES) and (
            opens or not described and follows not in ("between", "by", "from"))
        asked = before in ("to", "i", "can")
        base = has_object and (asked or opens and root not in _THINGS_TOO and (infinitive or not before))
        if fact:
            deed = past or (opens or before == "to") and (word.endswith(("ing", "s")) or root in _ACTS)
        else:
            deed = root not in _TESTING and (past or opens and follows == "of" and word.endswith(("tion", "sion", "ment")) or root in _ACTS and (
                word.endswith("ing") and (opens or before in _NO_OBJECT) or base or opens and has_object and re.search(r"[^s]s$", word)))
        if deed and not _STRENGTH.fullmatch(word):
            found.append((m[0], root, m.end()))
        infinitive |= asked
        described |= bool(deed or root in _TESTING or word in _NO_OBJECT - {"are", "is", "was", "were", "and", "or"} or _STRENGTH.fullmatch(word))
        before, earlier = word, before
    return found


def _begins_deed(part):
    """Whether a verb begins here: "writes tests", "[then] checked the data"; not "tests of the portal", "monitoring checks"."""
    m = re.match(r"\W*(?:(?:then|also|currently|now|who|i|to)\s+)*([\w'’-]+)(?:\s+([\w-]+))?", part.lower())
    if not m or _past(m[1]):
        return bool(m)
    return bool(m[2] and m[2] not in _NO_OBJECT and (_stem(m[1]) in _TESTING | _ACTS or _STRENGTH.fullmatch(m[1])) and (
        re.search(r"[^s]s$", m[1]) or m[1].endswith("ing") and not re.match(r"(?:test|check|case|report|plan)", m[2])))


def _read(clause, fact=False):
    told = _MENTION.sub(" ", clause) if fact else clause
    marks = []
    for m in _STRENGTH.finditer(told):
        # "a short training, …" is a thing; "Trained, coached and led…" goes on to its object.
        a_thing = re.search(r"\b(?:an?|the)\s+(?:[\w-]+\s+)?$", told[:m.start()], re.I) and re.match(r"\s*(?:[,.;:)]|and\b|or\b|$)", told[m.end():])
        marks.append((m[0], _stem(m[0]), m.end(), *(({}, {}) if a_thing else _object(m[0], told[m.end():], fact))))
    marks += [(word, root, end, *_object(word, told[end:], fact)) for word, root, end in _deeds(told, fact)]
    # "Maintained tests in Cypress [and checked data with SQL]"
    starts = [0, *(m.end() for m in re.finditer(r",|\b(?:and|then)\b", told) if m[0] == "," or _begins_deed(told[m.end():]))]

    def near(word, end):
        names = _named(told[max(s for s in starts if s <= end - len(word)):min((s for s in starts if s > end), default=len(told))])
        return names or (_named(clause) if _SCOPE.fullmatch(word) else set())

    return Clause([(word, _SAME.get(root, root), set(about), set(ends), near(word, end)) for word, root, end, about, ends in marks],
                  _about(clause), {_stem(t) for t in _tokens(clause)}, _named(clause))


_LEANS = re.compile(r"\s*(?:(?:and|or)\s+)?(?:(?:of|for|in|on|with|to|by|from|at|before|after|during|using|including)\b|(?:\w+ed|run|written|built|made|kept)"
                    r"\s+(?:together|mostly|mainly|in|on|with|by|from|for|to|at|as|after|before|during|every|through|using)\b)", re.I)


def _clauses(text):
    clauses = []
    for statement in _SPLIT.split(text):
        first, *others = re.split(r",(?![^()]*\))", statement)
        clauses.append(first)
        for clause in others:
            # "…, the main focus" and "…, run in Jenkins" are said of what comes before them, "Created, ran and…"
            # of what follows.
            if not _about(clause) or _goes_on(clause) or _LEANS.match(clause) or not (
                    _about(clauses[-1]) or any(map(_is_number, _tokens(clauses[-1])))):
                clauses[-1] += f",{clause}"
            else:
                clauses.append(clause)
    return clauses


def _overstated(text, evidence):
    """Strong words that no fact says of the same thing."""
    # "document management" is a claim only where the facts don't call it that; the candidate's own
    # part in "worked with the product owner" is only the working with.
    others = rf"(?:(?:the|an?|one|two|three|another|other)\s+)?{_MENTION.pattern}"
    others = re.compile(rf"\b(?:with|to|from|for)\s+{others}(?:(?:\s*,)?\s+(?:and\s+)?{others})*", re.I)
    known = lambda m: " it " if m[0].lower() in evidence.shown.lower() else m[0]
    claims = _ROUTINE_AND.sub(lambda m: f"{m[1].split()[0]} ", _ISTQB.sub(" ", text) if evidence.has("istqb") else text)
    claims = _ROUTINE.sub(lambda m: re.sub(r"\b(?:ran|run\w*|perform\w*|execut\w*|conduct\w*|wrote|writ\w+|prepar\w+|document\w*)\b", " ", m[0], flags=re.I),
                          claims)
    claims = re.sub(r"\bcoordinat\w+\s+(?=with\b)", " ", re.sub(r",?\s*\bincluding\b", " and", claims, flags=re.I), flags=re.I)
    claims = _PEOPLE.sub(" it ", others.sub(lambda m: _MENTION.sub(known, m[0]), claims))
    claims = _MENTION.sub(lambda m: m[0] if re.fullmatch(
        r"(?:developer|designer|manager|architect|administrator|leader|trainer|(?:product|process)\s+owner|\w+\s+lead)", m[0], re.I)
        else known(m), claims)
    # In one job "every release" holds for its mobile application too.
    loose = _DOMAINS | _PERSONAL | (set() if evidence.places else {"testy mobilne"})
    return [mark[0] for clause in map(_read, _clauses(claims)) for mark in clause.marks
            if not any(_shown(mark, clause, fact, loose) for fact in evidence.clauses)]


def _shown(mark, clause, fact, loose):
    """Whether a clause of the facts says this strong word, or this deed, of the same thing."""
    word, root, about, ends, names = mark
    objects = [other[2] for other in fact.marks if other[1] == root]
    if not objects or not about <= fact.words or any(objects) and not ends <= set().union(*objects):
        return False
    if _STRENGTH.fullmatch(word) and not _HOW.fullmatch(word) and names - fact.names - loose:
        return False
    return bool(clause.about & fact.about) if clause.about and fact.about else bool(about) or not clause.about


def _tested(clause):
    """What a clause says was tested: "tests the meters", "payments were checked"."""
    found = set()
    for m in re.finditer(r"[\w-]+", clause):
        if _stem(m[0]) in ("test", "check", "verif", "validat"):
            found |= _object(m[0], clause[m.end():], fact=True)[1] | {_stem(w) for w in _tokens(clause[:m.start()])[-1:]}
    return found - _SMALL


def _limited(clauses):
    """[(things, the kind of limit, what there was one of)], without the things that the facts mention in another
    place with no limit."""
    limits, plainly = [], set()
    for clause in clauses:
        things, held = _things(clause), set()
        for kind in _LIMITS:
            for m in kind.finditer(clause):
                within = clause if _ALL_OF_IT.match(clause, m.start()) or _ONE_TIME.search(clause[:m.end()]) else clause[m.start():]
                if clause[:m.start()].rstrip().endswith("("):  # "Git (basics)"
                    within = re.split(r"[,;(]", clause[:m.start()].rstrip()[:-1])[-1]
                single = re.match(r"(?:one|single)\s+((?:(?!(?:of|in|for|with|to|on|during|before|after|by)\b)[\w-]+\s*){1,4})", within, re.I)
                limits.append((_things(kind.sub(" ", within)) & things, kind, _tokens(single[1])[-1] if single else None))
                held |= _things(within)
        plainly |= things - held
    if plainly & _AUTOMATION:  # "Cypress tests" are automated ones
        plainly.add("automatyzacja")
    return [(things - plainly, kind, single) for things, kind, single in limits if things - plainly]


def _limits_lost(text, evidence):
    """What was done once, a little or as a help, and is said here without that."""
    used = _things(text)
    lost = {name for things, kind, single in evidence.limited for name in used & things if not (
        kind.search(text) or single and re.search(rf"\ban?\s+(?:[\w-]+\s+){{0,3}}?{re.escape(single)}\b", text, re.I))}
    return [f"zgubione ograniczenie z faktu: {', '.join(sorted(lost))}"] if lost else []


def _goes_on(part):
    """Whether a list continues here: "Postman, [SQL] and [visual tests]", but not "and [writes tests]". So
    does anything said of "them"."""
    part = re.sub(r"^\s*(?:(?:the|an?|its|their|our)\s+)?", "", part, flags=re.I)
    return bool(any(p.match(part) for p in _TERMS.values()) and not re.match(r"automat(?:e|es|ed|ing)\b", part, re.I)
                or re.match(r"(?!\w+(?:s|ed)\b|wrote\b|ran\b)[\w-]+\s+(?:tests?|testing)\b", part, re.I) or _PRONOUN.search(part))


def _statements(text):
    """The text cut into what is said together: for each statement the parts between "with", "in", "of"…,
    and for each part the entries of its list. "Tests APIs with Postman and SQL" -> [[[Tests APIs], [Postman, SQL]]]."""
    pieces = []
    for clause in _SPLIT.split(text):
        first, *rest = _LINK.split(clause)
        if pieces and _PRONOUN.search(first):
            pieces[-1] += f" {first}"
        else:
            pieces.append(first)
        for link, part in zip(rest[::2], rest[1::2]):
            if _goes_on(part):
                pieces[-1] += link + part
            else:
                pieces.append(part)
    # "API, regression and visual tests" is one thing, whatever the commas.
    one = re.compile(r"\b(?:tests?|testing|checks?)\s*$", re.I)
    return [[[part] if one.search(part) else [e for e in re.split(r"[,/+&]|\b(?:and|or)\b", part) if e.strip()] for part in _TIE.split(piece)]
            for piece in pieces]


def _things(text):
    """What a text is about: its names from TERMS, then the roots of its other telling words."""
    names, done = _named(text), {root for _, root, _ in _deeds(text)}
    for name in names:
        text = _TERMS[name].sub(" ", text)
    return names - _PERSONAL | {w for w in _about(re.sub(r"\b(?:remote(?:ly)?|distributed|hybrid)\b", " ", text, flags=re.I)) - done}


def _automated(text):
    """What the text says was automated: "automated API tests", "payment tests in Cypress". Tools next to
    each other in a list say nothing about one another."""
    text = re.sub(r"\b(automat(?:e|es|ed|ing)\s+(?:the\s+)?)manual\w*\s+", r"\1", text, flags=re.I)
    by_hand = r"\bmanual\w*\b(?:(?!\bautomat)[^,;:()])*?\b(?:test\w*|work|check\w*)\b|\bmanual\w*"
    found = set()
    for statement in _statements(re.sub(by_hand, " ", text, flags=re.I)):
        entries = [(at, n, _things(entry)) for at, part in enumerate(statement) for n, entry in enumerate(part)]
        tools = [(at, n, "automatyzacja" in things) for at, n, things in entries if things & _AUTOMATION]
        for at, n, things in entries:
            if any(at != other or anywhere or n == own for other, own, anywhere in tools):
                found |= things - _AUTOMATION
    return found


def _joined(text, evidence):
    """Things put to work together that no fact puts together: "tests HL7 messages with Kafka", when the one was
    at this company and the other at that one, or "accessibility tests in GitLab CI" of two facts of one job."""
    found = []
    for statement in _statements(text):
        parts = [_things(",".join(part)) for part in statement]
        pairs = {(a, b) for n, part in enumerate(parts) for later in parts[n + 1:] for a in part for b in later if a != b}
        for a, b in sorted(pairs):
            if evidence.places and not any({a, b} <= place for place in evidence.places):
                found.append(f"nie z jednej pracy: {a} + {b}")
            elif {a, b} & _KINDS and {a, b} <= _TASKS and not any({a, b} <= names for names in evidence.together):
                found.append(f"nie razem w faktach: {a} + {b}")
    return found


_TASKS = set(TERMS) - _DOMAINS - _PERSONAL - _TRACKERS - {"testy manualne"}
_SPAN = re.compile(r"\b(?:(over|more\s+than|at\s+least)\s+)?(\d+\+?|many|several|numerous|multiple|long)[\s-]*years?\b"
                   r"|\b(?:since|from|in|until)\s+(?:[A-Z][a-z]{2,8}\s+)?((?:19|20)\d\d)\b", re.I)
# A clause that begins like this no longer says what the years were spent on.
_NEXT = re.compile(r"\W*(?:and\s+)?(?:who|which|currently|now|recently|also|including|includ\w+|familiar|comfortable"
                   r"|(?:analy[sz]|automat|check|combin|cover|document|investigat|know|perform|read|report|test|us|validat|verifi|work|writ)\w*s)\b", re.I)


def _spans(text, narrow=False):
    """[(number of years or a year, whether it is "and more", what it is said about)]. In a fact only the clause
    itself and its list count (`narrow`), in a new sentence also what follows: "8+ years of experience: Cypress, fintech"."""
    found = []
    for sentence in sentences(text):
        clauses = re.split(r"[,;:()–—]", sentence)
        for n, clause in enumerate(clauses):
            for m in _SPAN.finditer(clause):
                about = _SPAN.sub(" ", clause)
                if n and not set(map(str.lower, _tokens(about))) - {"of", "experience", "for", "over", "with", "and"}:
                    about += f" {clauses[n - 1]}"  # "Cypress, 6+ years"
                # "8+ years in manual, API and web testing" goes on after the comma, "8+ years, fintech" doesn't.
                listed = re.search(r"\b(?:in|of|with|testing)\b", clause[m.end():], re.I)
                for later in filter(str.strip, clauses[n + 1:]):
                    if _NEXT.match(later) or narrow and not (listed and _goes_on(later)):
                        break
                    about += f" {_SPAN.sub(' ', later)}"
                found.append(((m[2] or m[3]).lower().rstrip("+"), bool(m[1] or m[2] and m[2].endswith("+")), about))
    return found


def _years_of(text, evidence):
    """What `text` gives a number of years to: they are for the whole career, never for one tool."""
    found = []
    for years, more, about in _spans(text):
        known = [(plus, _tokens(what)) for number, plus, what in evidence.spans if number == years]
        given = {_stem(w) for _, words in known for w in words}
        if years[0].isdigit() and (not known or more and not any(plus for plus, _ in known)):
            found.append(years + "+" * more)
        found += [f"lata pracy przypisane do: {w}" for w in _tokens(about) if w.lower() not in _CAREER_WORDS and _stem(w) not in given | evidence.always]
    return found


def _ranked(text):
    """Groups of people the candidate isn't simply in, with or reporting to."""
    found = []
    for clause in re.split(r"[,;:()–—]", text):
        words = [w.lower() for w in _tokens(clause)]
        for n in (n for n, word in enumerate(words) if word in _GROUP):
            at = next((m for m in range(n - 1, -1, -1) if words[m] in _AMONG or words[m] not in _LIKE and _STRENGTH.fullmatch(words[m])), None)
            if at is None or words[at] not in _AMONG or words[at] == "of" and words[at - 1:at] not in (["part"], ["team"]) or words[at] == "for" and words[at - 1:at] == ["responsible"]:
                found.append(words[n])
    return found


def _titles(text, evidence):
    """A job title the facts don't give: "test automation engineer"."""
    titles = [re.split(r"\b(?:an?|the|as|and|or|with|by|to|for|of|in|at|who|is|experienced|remote|certified)\s+", m[0], flags=re.I)[-1]
              for m in _TITLE.finditer(text)]
    return [title for title in titles if not _ROLE.match(title) and not re.search(rf"\b{re.escape(title)}\b", evidence.shown, re.I)]


def unsupported(text, evidence):
    """The words of `text` that claim something `evidence` doesn't show, as short reasons in Polish."""
    if _NOW.search(text):  # true of a present job, or not at all
        text, years = _clean(_NOW.sub(" ", text)), _years_of(text, evidence)
        found = [why for why in unsupported(text, evidence) if not why.startswith("lata pracy")] + years
        return found or ([] if any(not unsupported(_SPAN.sub(" ", text), job) for job in evidence.now) else ["to nie obecna praca"])
    # The first words may be any name of the same role, as in the headline.
    opening = re.match(r"((?:[A-Z][\w-]*\s+){1,4}?(?:Engineer|Analyst|Specialist|Tester))\s+with\b", text)
    if opening and _ROLE.match(opening[1]):
        text = f"QA Engineer{text[opening.end(1):]}"
    text = _even(text)
    # Polish words, or letters of another script that only look Latin.
    odd = [w for w in re.findall(r"[^\W\d_]+", text) if not w.isascii() and not evidence.has(w)]
    if odd:
        return [f"nie po angielsku: {', '.join(odd)}"]
    if re.search(r"[^\w\s.,;:()/&+#%@!?*'’\"“”–—-]", text):
        return ["dziwne znaki"]
    found = [*unproven(text, evidence.shown), *_unknown(text, evidence), *_overstated(text, evidence), *_limits_lost(text, evidence),
             *(f"automatyzacja przypisana do: {name}" for name in sorted(_automated(text) - evidence.automated)),
             *_joined(text, evidence), *_years_of(text, evidence), *_ranked(text), *_titles(text, evidence),
             *(f"to testował ktoś inny: {w}" for clause in _clauses(text) for w in sorted(_tested(clause) & evidence.theirs))]
    if _CERTIFICATE.search(_ISTQB.sub(" ", text)) or re.search(r"\bistqb[\s-]+(?=\w)", text, re.I) and _CERTIFICATE.search(text) and not _ISTQB.search(text):
        found.append("wykształcenie lub certyfikat")
    if re.search(r"\b[ABC][12]\b", text):
        found.append("poziom języka")
    if any(re.match(r"(?:(?:most|all|half|many|much|some|part)\s+of\s+)?(?:them|these|those|this|that|they|it|which)\b", s, re.I)
           for s in sentences(text)):
        found.append("zdanie oparte na poprzednim")
    return list(dict.fromkeys(found))


class BaseCV:
    """cv.html read into the parts a plan may change, with the evidence for each."""

    def __init__(self, html, facts):
        self.html, self.facts = html, facts
        soup = BeautifulSoup(html, "html.parser")
        self.headline = _clean(getattr(soup.select_one(".eyebrow"), "text", ""))
        self.profile = sentences(getattr(soup.select_one(".profile"), "text", ""))
        # facts.yaml "jobs" names the heading each fact prefix belongs to: {acme: Acme}.
        prefixes = {_clean(heading).lower(): key for key, heading in (facts.get("jobs") or {}).items()}
        self.jobs = {}
        for job in soup.select(".job"):
            heading = _clean(job.h3.text)
            prefix = key = prefixes.get(heading.lower(), heading)
            while key in self.jobs:  # two roles at one employer
                key += "+"
            own = [f["text"] for f in facts["facts"] if str(f["id"]).startswith(f"{prefix}-")]
            self.jobs[key] = {
                "heading": heading, "prefix": prefix, "dates": _clean(getattr(job.select_one(".dates"), "text", "")),
                "role": _clean(getattr(job.select_one(".role"), "text", "")),
                "bullets": [_clean(li.text) for li in job.select("ul li")],
                "stack": [_clean(s.text) for s in job.select(".stack span:not(.k)")],
                "evidence": Evidence(f"QA {heading}", *(_clean(e.get_text(" ")) for e in job.select(".role, li")), *own,
                                     lists=map(_said, job.select(".stack"))),
            }
        self.skills = {_clean(dt.text): split_list(dt.find_next("dd").text) for dt in _skill_terms(soup)}
        self.text = _clean((soup.body or soup).get_text(" "))
        # Block by block, so that a claim is compared with one of them, not with the whole page. "Advanced"
        # in the Languages section says nothing about the work.
        blocks = [e for e in soup.select(".eyebrow, .profile, .role, li, .stack, dl.grid dd, h3") if not _in_section(e, "languages")]
        bare = [e for e in blocks if e.name == "dd" or "stack" in (e.get("class") or [])]
        texts = [f["text"] for f in facts["facts"]]
        self.evidence = Evidence(*(_clean(e.get_text(" ")) for e in blocks if e not in bare),
                                 *(t for f, t in zip(facts["facts"], texts) if not str(f["id"]).startswith("lang")), lists=map(_said, bare))
        general = [f["text"] for f in facts["facts"] if not str(f["id"]).startswith(("lang", *(f"{j['prefix']}-" for j in self.jobs.values())))]
        self.evidence.places = [_things(text) for text in (*(job["evidence"].shown for job in self.jobs.values()), *general, *self.profile)]
        self.evidence.always = set.intersection(*(job["evidence"].stems for job in self.jobs.values())) if self.jobs else set()
        for job in self.jobs.values():
            own = job["evidence"]
            job["named"] = Evidence(*own.texts, *(text for text in general if not _SPAN.search(text)), lists=own.lists)
            if re.search(r"\b(?:present|now|current|today|obecnie)\b", job["dates"], re.I):
                own.now, job["named"].now = [own], [job["named"]]
                self.evidence.now.append(job["named"])
        # What the bank lists between commas or in brackets: tools and skills by their names.
        self.listed = {_clean(e).lower(): _clean(e) for t in texts for e in re.split(r"[,;:()/]", _DENIED.sub(" ", _own(t)[0]))}

    def evidence_for(self, text):
        """What a profile sentence may draw on: the whole CV, or one employer's part when it names that
        employer. None when it names several: what was done where is then anyone's guess."""
        named = [job for job in self.jobs.values() if re.search(rf"(?<!\w){re.escape(job['heading'].split()[0])}(?!\w)", text, re.I)]
        return self.evidence if not named else named[0]["named"] if len({job["heading"] for job in named}) == 1 else None

    def outline(self):
        """The CV as the prompt shows it."""
        jobs = {key: {"employer": job["heading"], "dates": job["dates"], "role": job["role"], "bullets": job["bullets"],
                      "stack": ", ".join(job["stack"])} for key, job in self.jobs.items()}
        return yaml.safe_dump({"headline": self.headline, "profile": " ".join(self.profile), "jobs": jobs,
                               "skills": {k: ", ".join(v) for k, v in self.skills.items()}},
                              allow_unicode=True, sort_keys=False, width=1000)


def _said(element):
    """The text of a block; a stack becomes a list with commas."""
    tools = [_clean(s.text) for s in element.select("span:not(.k)")] if "stack" in (element.get("class") or []) else []
    return ", ".join(tools) or _clean(element.get_text(" "))


def _in_section(element, label):
    section = element.find_parent("section")
    heading = section.select_one("p.label") if section else None
    return bool(heading) and _clean(heading.text).lower() == label


def _skill_terms(soup):
    """The <dt> of the Skills list only: Languages uses the same grid."""
    for label in soup.select("p.label"):
        if _clean(label.text).lower() == "skills":
            return label.parent.select("dt")
    return []


def parse(reply, required):
    """The JSON object in Claude's answer, which may sit in a code fence or behind a sentence."""
    match = re.search(r"\{.*\}", reply or "", re.S)
    try:
        # An escape for half of a surrogate pair is valid JSON, but no file can hold it.
        data = json.loads(re.sub(r"\\u[dD][89a-fA-F][0-9a-fA-F]{2}", "", match.group(0))) if match else None
    except json.JSONDecodeError as exc:
        raise PlanError(f"not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get(required), (list, dict)):
        raise PlanError(f'no "{required}" in the answer')
    return data


def _entries(items):
    """[(text, fact ids)] from a plan's list, whatever shape the entries came in."""
    result = []
    for item in items if isinstance(items, list) else []:
        text, ids = (item.get("text"), item.get("facts")) if isinstance(item, dict) else (item, None)
        text = _clean(text)
        if text:
            result.append((text if text[-1] in ".!?" else f"{text}.", [str(i) for i in ids] if isinstance(ids, list) else []))
    return result


def _closest(text, candidates):
    """The candidate that shares the most telling words with `text`."""
    telling = lambda t: {_stem(w) for w in _tokens(t) if w.lower() not in _PLAIN}
    return max(candidates, key=lambda c: len(telling(text) & telling(c)), default=None)


def _headline(plan, base, refused):
    years = base.headline.partition("·")[2].strip()
    role = _clean(plan.get("headline")).split("·")[0].strip()
    if not role:
        return base.headline
    listed = {e.lower() for entries in base.skills.values() for e in entries} | {t.lower() for j in base.jobs.values() for t in j["stack"]}

    def known(item):  # a skill by its name, never a claim: "(API, Cypress)", not "(team lead)"
        named = item.lower() in listed or any(p.fullmatch(item) for p in _TERMS.values()) and not unproven(item, base.evidence.shown)
        return named and not _TERMS["automatyzacja"].search(item)

    parts = re.fullmatch(r"([^()]*?)\s*(?:\(([^()]*\w[^()]*)\))?", role)
    if not parts or not _ROLE.match(parts[1]) or not all(map(known, split_list(parts[2] or ""))):
        refused.append({"where": "Nagłówek", "text": role, "why": "inny rodzaj roli niż w CV"})
        return base.headline
    return role + (f" · {years}" if years else "")


def _placed(reasons, own, opening=None):
    """(the accepted sentences in their order, the base ones left over). The closest unused base sentence
    takes a refused one's place; the `opening` takes the first one's."""
    free = [b for b in own if b not in reasons]
    # A re-worded sentence stands for one of the base ones, which then can't come back next to it.
    for text, why in reasons.items():
        if not why and text not in own and free:
            free.remove(_closest(text, free))
    placed = []
    for n, (text, why) in enumerate(reasons.items()):
        if why:
            text = opening if n == 0 and opening else _closest(text, free)
            free = [b for b in free if b != text]
        if text and text not in placed:
            placed.append(text)
    return placed, free


def _profile(plan, base, check, refused):
    reasons = {text: [] if text in base.profile else check(text, ids, base.evidence_for(text), 260)
               for proposed, ids in _entries(plan.get("profile"))[:5] for text in sentences(proposed)}
    refused += [{"where": "Profil", "text": text, "why": ", ".join(why)} for text, why in reasons.items() if why]
    # The opening has to be there: it says who the candidate is.
    kept, _ = _placed(reasons, base.profile, opening=base.profile[0] if base.profile else None)
    while len(kept) > 2 and len(" ".join(kept)) > 1.25 * len(" ".join(base.profile)):
        kept.pop()
    return kept if len(kept) >= 2 else base.profile


def _bullets(proposed, job, check, refused):
    own = job["bullets"]
    if not proposed:
        return own
    reasons = {text: [] if text in own else check(text, ids, job["evidence"], 230, f"{job['prefix']}-") for text, ids in proposed}
    refused += [{"where": job["heading"], "text": text, "why": ", ".join(why)} for text, why in reasons.items() if why]
    bullets, free = _placed(reasons, own)
    return bullets + free[:max(0, min(2, len(own)) - len(bullets))] or own


def _extra_skills(plan, base, refused):
    """Skills the bank lists and the CV doesn't, e.g. Git, by group."""
    listed = {e.lower() for entries in base.skills.values() for e in entries}
    proposed, added = plan.get("skills_add"), {}
    for group, entries in proposed.items() if isinstance(proposed, dict) else ():
        for entry in [e for text in (entries if isinstance(entries, list) else []) for e in split_list(_clean(text))]:
            if entry.lower() in listed:
                continue
            listed.add(entry.lower())
            if group in base.skills and entry.lower() in base.listed:
                added.setdefault(group, []).append(base.listed[entry.lower()])
            else:
                refused.append({"where": "Umiejętności", "text": entry, "why": "nie ma w banku faktów"})
    return added


def settle(plan, base, doubted=None, read=None):
    """(content, refused): the plan with every unsupported sentence replaced by the base CV's own. After
    the second reading `doubted` maps the sentences it didn't accept to the reason, and `read` holds
    all it was shown: nothing else may get in any more."""
    doubted, refused = doubted or {}, []
    known = {str(f["id"]) for f in base.facts["facts"]}

    def check(text, ids, evidence, limit, prefix=""):
        if len(text) > limit:
            return ["za długie"]
        found = unsupported(text, evidence) if evidence else ["kilka firm w jednym zdaniu"]
        if text in doubted:
            found.append(doubted[text])
        # A job's bullet must rest on a fact of that same job, when the bank has any.
        usable = {i for i in known if i.startswith(prefix)}
        if usable and not usable & set(ids):
            found.append("bez wskazanego faktu")
        if not found and read is not None and text not in read:
            found.append("bez drugiego czytania")
        return found

    proposed = plan.get("jobs") if isinstance(plan.get("jobs"), dict) else {}
    return {
        "headline": _headline(plan, base, refused),
        "profile": _profile(plan, base, check, refused),
        "jobs": {key: _bullets(_entries(proposed.get(key))[:len(job["bullets"]) + 1], job, check, refused)
                 for key, job in base.jobs.items()},
        "skills_add": _extra_skills(plan, base, refused),
    }, refused


def changed_sentences(content, base):
    """[(scope, text)] that differ from the base CV: what the second reading and the owner have to read."""
    changed = [("profile", text) for text in content["profile"] if text not in base.profile]
    return changed + [(key, text) for key, bullets in content["jobs"].items()
                      for text in bullets if text not in base.jobs[key]["bullets"]]


def offer_text(offer):
    return f"{offer.get('title') or ''}\n{offer.get('description') or ''}"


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
