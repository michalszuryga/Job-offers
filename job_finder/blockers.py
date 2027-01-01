"""Things in an offer that usually end an application before anyone reads the CV: a required
language the owner doesn't speak, weekly office days hidden in a "remote" offer, a residence
limit outside Poland, an employment contract as the only form, a top rate too low to consider.

Plain rules over the stored text, no AI, so they run in every fetch. They only warn (in the
e-mail, with the phrase that triggered them) and never hide an offer: wording is messy."""

import re

from .salary import APPROXIMATE_PLN_RATES, HOURS_PER_MONTH, canonical_period

MIN_HOURLY_PLN = 80
HOURS = {"hour": 1, "day": 8, "month": HOURS_PER_MONTH}

# English, Polish and Spanish are the owner's languages. Stems, with the label shown.
LANGUAGES = {
    "niemiecki": r"german|niemieck\w+", "francuski": r"french|francusk\w+", "niderlandzki": r"dutch|niderlandzk\w+",
    "rosyjski": r"russian|rosyjsk\w+", "ukraiński": r"ukrainian|ukrai[nń]sk\w+", "włoski": r"italian|w[lł]osk\w+",
    "czeski": r"czech|czesk\w+", "portugalski": r"portuguese|portugalsk\w+", "szwedzki": r"swedish|szwedzk\w+",
    "norweski": r"norwegian|norwesk\w+", "duński": r"danish|du[nń]sk\w+", "węgierski": r"hungarian|w[eę]giersk\w+",
    "fiński": r"finnish|fi[nń]sk\w+", "rumuński": r"romanian|rumu[nń]sk\w+", "słowacki": r"slovak|s[lł]owack\w+",
    "bułgarski": r"bulgarian|bu[lł]garsk\w+", "chorwacki": r"croatian|chorwack\w+", "litewski": r"lithuanian|litewsk\w+",
    "grecki": r"greek|greck\w+", "turecki": r"turkish|tureck\w+", "hebrajski": r"hebrew|hebrajsk\w+", "arabski": r"arabic|arabsk\w+",
    "japoński": r"japanese|japo[nń]sk\w+", "chiński": r"chinese|mandarin|chi[nń]sk\w+", "koreański": r"korean|korea[nń]sk\w+",
}
_LEVEL = r"(?:\b[BC][12]\b|\bfluen\w+|\bnative\b|\bproficien\w+|\bspeaking\b|\bspeaker\b|\bbiegł\w+|\bpłynn\w+|\bkomunikatywn\w+)"
_SKILL = (r"(?:\bznajomo[sś][cć]\s+(?:j[eę]zyka\s+)?|\blanguage\b|\bknowledge\s+of\s+|\bcommand\s+of\s+|\bwritten\b|\bspoken\b"
          r"|\brequired\b|\bmust\b|\bmandatory\b|\bwymagan\w+|\bkonieczn\w+|\bdobr\w+)")
# A language asked for ends its phrase or goes on with one of these words. Any other word makes the
# name an adjective: "a German client", "francuskiego banku".
_ASKED = re.compile(
    r"\s*(?:$|[^\w\s-]|-\s|-speak|(?:and|or|i|oraz|lub|albo|a|language|speak\w+|skills?|level|proficiency|is|are|to|for|as|with|in|at|on"
    r"|required|must|mandatory|na|w|we|z|do|dla|co|min|jest|jako|minimum|wymagan\w*|konieczn\w*|biegł\w*|płynn\w*|komunikatywn\w*|[abc][12])\b)", re.I)
_ITS_SKILLS = re.compile(r"\s+(?:language\s+|and\s+\w+\s+)?skills\b", re.I)
_NAMED_AS_LANGUAGE = re.compile(r"\bj[eę]zyk\w*\s+(?:\w+\s+){0,3}$", re.I)
_OPTIONAL = re.compile(
    r"advantage|nice[\s-]to[\s-]have|preferred|\bplus\b|\basset\b|bonus|beneficial|mile\s+widzian|\batut\w*|dodatkow\w+\s+atut"
    r"|welcome|learning|class(?:es)?|lessons|lekcj\w+|kurs\w*|\boptional\w*|\bopcjonaln\w*", re.I)
_NOT_NEEDED = re.compile(
    r"(?:\bnot|n't)\s+(?:an?\s+)?(?:required?|must|mandatory|necessary|need\w*|essential|obligatory)\b|\bno\s+need\b"
    r"|\bnie\s+(?:jest|s[aą])\s+(?:wymagan|konieczn|niezb[eę]dn|obowi[aą]zkow)|\bnie\s+wymaga|\bbez\s+znajomo[sś]ci", re.I)
# "English or German", "German (C1) or English", "English, German or French": one of the owner's languages is enough.
_OWN = r"\b(?:english|polish|spanish|angielsk\w+|polski\w*|hiszpa[nń]sk\w+)\b"
_GAP = rf"(?:(?!{_OWN}|\b(?:and|oraz|i)\b)[^.;!?•]){{0,25}}"
_OR = r"\b(?:or|lub|albo)\s+(?:\w+\s+)?"
_OR_OWN, _OR_ANOTHER = re.compile(_GAP + _OR + _OWN, re.I), re.compile(_GAP + _OR, re.I)
_OWN_OR, _OWN_LISTED = re.compile(_OWN + _GAP + _OR + "$", re.I), re.compile(_OWN + _GAP + r",\s*$", re.I)

_NUMBER = r"(?:[1-5](?:\s*[-–/]\s*[1-5])?|one|two|three|four|five|jeden|dwa|trzy|cztery|pi[eę][cć])"
_OFFICE = r"(?:office|on-?\s?site|biur\w+|stacjonarn\w+|siedzib\w+)"
_WEEKLY = re.compile(
    rf"\b{_NUMBER}\s*x?\s*(?:days?|dni|dzie[nń]|razy?)\b(?:\s*(?:/|per|a|each|every|in\s+the|w)\s*(?:week|tygodni\w+|tydzie[nń]))?", re.I)
_HYBRID = re.compile(
    r"\bhybrid\s+(?:work(?:ing)?\s+)?(?:model|setup|mode|role|position|schedule)\b|\bwork\s+flexibility:\s*hybrid"
    r"|\b(?:praca|prac[ey]|tryb\w*(?:\s+pracy)?:?|model\w*(?:\s+pracy)?:?)\s+(?:w\s+formie\s+|w\s+trybie\s+)?hybrydow\w+|\bhybrydow\w+\s+(?:tryb|model)", re.I)
_REMOTE_NEAR = re.compile(r"zdaln\w+|remote|dowoln\w+|to\s+be\s+agreed|do\s+ustalenia", re.I)

_RESIDENCE = re.compile(
    r"(?:must\s+(?:currently\s+)?(?:reside|be\s+based|live|be\s+located|be\s+resident)\s+in"
    r"|(?:only\s+)?open\s+(?:only\s+)?to\s+(?:residents|candidates\s+(?:based|located|residing))\s+(?:of|in)"
    r"|partner\s+is\s+(?:looking\s+for|seeking)\s+an?\s[^.]{3,90}?\bbased\s+in"
    r"|\brole\s+is\s+only\s+available\s+(?:to\s+\w+\s+)?in)\s+(?P<where>[^.;!?]{2,140})", re.I)
_FROM_POLAND = re.compile(
    r"poland|polsk\w*|polsce|warsz?aw|krak[oó]w|wroc[lł]aw|gda[nń]sk|\bgdyni|\bsopo[ct]|tr[oó]jmia|tri-?city|\bpozna[nń]"
    r"|\b[lł][oó]d[zź]|\blublin|\bkatowic|\bgliwic|\bszczecin|\bbydgoszcz|\brzesz[oó]w|\bbia[lł]yst|\btoru[nń]|\bkielc|\bolszty"
    r"|europe\w*|\bE\.?U\b|\bEEA\b|\bEMEA\b|\bCEE\b|\bCET\b"
    r"|worldwide|anywhere|eligible\s+countries|time\s*zone", re.I)

# An employment contract on offer. Singular only: contracts in the plural ("obsługa umów o pracę") are
# what a product is about, and "your employment contract" is no offer of one.
_EMPLOYMENT = re.compile(
    r"\bumow(?:[aeęyą]|ie)\s+o\s+prac[eę]\b|\buop\b|\bcontract\s+of\s+employment\b|\bpermanent\s+contract\b"
    r"|(?<!\byour\s)(?<!\btheir\s)(?<!\bany\s)(?<!\bthis\s)\b(?:employment|labou?r)\s+(?:contract|agreement)\b(?!\s+type)", re.I)
# Any other form named anywhere leaves the choice open, and so do pay by invoice and "any form of cooperation" ...
_FORM = (r"(?:b[\s-]?2[\s-]?b|contractors?|freelanc\w*|independent\s+(?:worker|consultant)s?"
         r"|kontrakt(?:u|em|ach|or\w*)?|kontrakcie)")
_KIND = r"(?:of\s+)?(?:wsp[oó][lł]pracy|zatrudnienia|umowy|cooperation|collaboration|employment|engagement|contract)\b"
_OTHER_FORM = re.compile(
    rf"\b{_FORM}\b|\bna\s+kontrakty\b|\bself-?\s?employ\w*|\bsamozatrudni\w+|\bJDG\b"
    r"|\b(?:dzia[lł]alno[sś][cć]|wsp[oó][lł]prac)\w*\s+gospodarcz\w+|\bw[lł]asn\w+\s+(?:dzia[lł]alno[sś][cć]\w*|firm\w+)"
    r"|\bumow\w+[\s-]+(?:zleceni\w+|cywilnoprawn\w+|(?:o\s+)?wsp[oó][lł]prac\w+|o\s+dzie[lł]o|o\s+[sś]wiadczeni\w+)"
    r"|\b(?:services?|cooperation|consult\w+)\s+(?:contract|agreement)\b|\bcontract[\s-](?:role|to[\s-](?:hire|perm\w*))\b"
    r"|\bfaktur(?:[aąeę]|ze)\b|\b(?:na|podstawie)\s+faktur\w*|\bwystawi\w+\s+(?:nam\s+)?faktury\b|\bFV\b|\+\s*VAT\b"
    r"|(?:\b(?:you|on|by|via|sends?)\s+|\()invoic\w+|\binvoic\w+\s+(?:us|via|through)\b"
    rf"|\b(?:form\w*|type|rodzaj\w*)\s+{_KIND}[^.;!?]{{0,30}}(?:do\s+(?:wyboru|uzgodnienia|ustalenia)|dowoln\w+|elastyczn\w+|flexible"
    r"|to\s+be\s+(?:agreed|discussed)|your\s+cho\w+|you\s+(?:choose|prefer))"
    rf"|\b(?:wybier\w+|inn\w+|dowoln\w+|elastyczn\w+|choose|any|other|flexible)\s+(?:\w+\s+)?(?:form\w*|type|rodzaj\w*)\s+{_KIND}"
    r"|\botwar\w+\s+na\s+inn\w+\s+form\w*|\binn\w+\s+opcj\w+|\bflexible\s+(?:about|on|with)\s+(?:the\s+)?contract\b", re.I)
# ... unless it is named to rule it out ("no B2B", "nie współpracujemy w modelu B2B", "B2B is not an option")
# or is the company's trade: "B2B SaaS", in small letters, because "B2B Technologie: Java" is where the next
# heading starts. "The only option" goes with them: it says "only", not "optional".
_NOT_A_FORM = re.compile(
    r"(?<!je[sś]li )(?<!je[zż]eli )(?<!\bif )(?:\b(?:no|not|cannot|unable|nie|brak|bez|without)|n't)\s+(?:an?\s+)?"
    r"(?:(?:to\s+)?(?:offer|accept|consider|hire|work|looking|oferujemy|proponujemy|akceptujemy|dopuszczamy|przewidujemy|zatrudniamy"
    r"|szukamy|wsp[oó][lł]pracujemy|(?:ma\s+)?(?:mo[zż]liwo[sś]ci|opcji))\s+"
    r"(?:(?:an?|for|on|via|with|through|na|w|z|przez|formie|podstawie|ramach|modelu|wsp[oó][lł]pracy|zatrudnienia|rozlicz\w+|si[eę])\s+){0,4})?"
    rf"(?:{_FORM}|faktur\w*|(?:inn\w+|any|other)\s+(?:other\s+)?form\w*(?:\s+{_KIND})?)\b"
    rf"(?:(?:\s*[,/]\s*|\s+(?:(?:or|and|nor|ani|i|lub)\s+)?){_FORM}\b)*"
    rf"|\b{_FORM}(?:\s+(?:{_FORM}|contracts?|agreements?|cooperation|wsp[oó][lł]prac\w+))?\s+(?:(?:is|are|jest|s[aą]|nas)\s+)?"
    r"(?:wyklucz\w+|excluded|(?:not|nie)\s+(?:(?:jest|s[aą]|an?)\s+)?(?:possible|available|accepted|option|mo[zż]liw\w+|dost[eę]pn\w+"
    r"|akceptowan\w+|przewid\w+|wchodzi|interesuj\w+))"
    rf"|\b(?:inn\w+|other)\s+form\w*(?:\s+{_KIND})?\s+nie\s+\w+|\btest\w*\s+kontrakt\w+"
    r"|\bb2b\s+(?:saas|(?-i:software|sales|marketing|e-?commerce|products?|platforms?|portals?|apps?|solutions?|compan(?:y|ies)|clients?"
    r"|customers?|markets?|environments?|services?\s+provider\w*))\b"
    r"|\bb2b\s*(?:/|&|and|i|oraz)\s*b2c\b|\bb2c\s*(?:/|&|and|i|oraz)\s*b2b\b"
    r"|\b(?:klien\w+|rynk\w+|sektor\w*|segmen\w+|bran[zż]\w+|platform\w*|portal\w*|sklep\w*|aplikacj\w+|rozwi[aą]za\w+|sprzeda[zż]\w*|e-?commerce)\s+b2b\b"
    r"|\b(?:jedyn\w+|only)\s+(?:opcj\w+|mo[zż]liwo\w+|option)\b", re.I)
# "... lub inna forma", "zlecenie / umowa o pracę": ¶ stands for the employment contract.
_CHOICE = re.compile(
    r"¶\)?\s*(?:\([^)]{0,60}\)\s*)?(?:,?\s*(?:lub|albo|czy|b[aą]d[zź]|ewentualnie|or)\b|/|[,|]\s*(?:zleceni\w+|UZ|UoD)\b)"
    r"|(?:\b(?:lub|albo|czy|b[aą]d[zź]|or)|/)\s*(?:(?:na|an?|w\s+ramach|na\s+podstawie)\s+)?¶", re.I)
# A mention that offers nothing: refused, only possible, one to choose, later, small print on personal data,
# what the product does, or a perk for those on such a contract ("urlop (tylko UoP)", "dla osób na UoP").
_NOT_OFFERED = re.compile(
    r"\b(?:nie|brak|bez|ani|zamiast|not|no|nor|nothing|cannot|without|instead|then|jak\s+(?:na|w)|prior\s+to|entering\s+into"
    r"|(?:duration|performance)\s+of|conver\w+\s+(?:in)?to|w\s+przypadku|in\s+case\s+of)\b|n't\b|\b(?:wykonani|trwani)[ae]\s+¶"
    r"|\b(?:preferowan|preferr?ed|mo[zż]liw|opcj|option|docelowo|ewentualn|zawarci|przej[sś]ci|zdecyduj|wybierz|choos)\w*"
    r"|\b(?:generat(?:es?|ing)|generowan\w+|kadrow\w+|payroll|modu[lł]\w*|modules?|podpis(?:a[cć]|ze|uj[aą])|elektroniczn\w+)\b"
    r"|\b(?:dla|dotyczy|przy|for|osobom)\s+(?:(?:os[oó]b|pracownik[oó]w|zatrudnion\w+|employees|people|those|na|on|with|an?)\s+){0,3}¶"
    r"|\b(?:urlop\w*|woln\w+|L4|KUP|medic\w+|medyczn\w+|sport\w*|ubezpiecz\w+|benefit\w*|holidays?|leave|vacation|days|insurance)\b"
    r"[^()]{0,30}\(\s*(?:(?:tylko|only|na|on)\s+)?¶", re.I)
# What a board's own label says about hours, not about the kind of contract.
_HOURS_ONLY = re.compile(r"(?:full|part)[\s_-]?time|employment", re.I)


def _snippet(text, start, end, margin=45):
    left = text.rfind(" ", 0, max(0, start - margin)) + 1 if start > margin else 0
    right = text.find(" ", min(len(text), end + margin))
    right = right if right != -1 else len(text)
    return ("… " if left else "") + text[left:right].strip(" ,.;•|") + (" …" if right < len(text) else "")


def _in_sentence(text, m, margin):
    """The words next to a language, in its own sentence: "Fluent in English. Our client is German."."""
    return (re.split(r"[.;!?•]\s", text[max(0, m.start() - margin):m.start()])[-1] + m.group(0)
            + re.split(r"[.;!?•]\s", text[m.end():m.end() + margin])[0])


def _asked(text, m):
    """Whether a language is named as one to know, and none of the owner's would do instead."""
    before = text[max(0, m.start() - 60):m.start()]
    return bool((_ASKED.match(text, m.end()) or _NAMED_AS_LANGUAGE.search(before))
                and not _OR_OWN.match(text, m.end()) and not _OWN_OR.search(before)
                and not (_OWN_LISTED.search(before) and _OR_ANOTHER.match(text, m.end()))
                and not _NOT_NEEDED.search(_in_sentence(text, m, 70)))


def _language(title, text):
    for label, stem in LANGUAGES.items():
        if any(_asked(title, m) for m in re.finditer(rf"\b(?:{stem})\b", title, re.I)):
            return f"wymagany {label}", title
        for m in re.finditer(rf"\b(?:{stem})\b", text, re.I):
            if not _asked(text, m):
                continue
            near = _in_sentence(text, m, 45)
            if not (re.search(_LEVEL, near, re.I) or re.search(_SKILL, near, re.I) or _ITS_SKILLS.match(text, m.end())):
                continue
            if _OPTIONAL.search(text[max(0, m.start() - 70):m.end() + 70]):
                continue
            return f"wymagany {label}", _snippet(text, m.start(), m.end())
    return None


def _office(text):
    for m in _WEEKLY.finditer(text):
        near = text[max(0, m.start() - 40):m.end() + 40]
        if re.search(_OFFICE, near, re.I) and not re.search(r"month|miesi[aą]c\w*|\bmsc\b|\bmies\b|open\s+to\s+remote|kwarta[lł]\w*|quarter|year|\brok", near, re.I):
            return "dni w biurze", _snippet(text, m.start(), m.end())
    for m in _HYBRID.finditer(text):
        if not _REMOTE_NEAR.search(text[max(0, m.start() - 50):m.end() + 50]):
            return "hybryda", _snippet(text, m.start(), m.end())
    return None


def _residence(text):
    # Jobgether names one country up front and lists the others it accepts further down.
    if re.search(r"(?:eligible\s+countries|\breside\s+in|\bopen\s+to)\b[^.]{0,250}\bPoland\b", text, re.I):
        return None
    for m in _RESIDENCE.finditer(text):
        if not _FROM_POLAND.search(text[m.start():m.end() + 60]):
            return "kraj spoza Polski", _snippet(text, m.start(), m.start("where") + 20, margin=10)
    return None


def contract_kinds(label):
    """The kinds of contract a board lists, without what only says how many hours."""
    return [kind for kind in re.split(r"\s*,\s*", label or "") if kind and not _HOURS_ONLY.fullmatch(kind)]


def _contract(label, title, text):
    """An employment contract and nothing else: the board lists just that, or the text offers it and
    leaves no choice. The board's list comes first: many texts say nothing about the contract."""
    kinds = contract_kinds(label)
    if not (kinds or _EMPLOYMENT.search(text)) or not all(_EMPLOYMENT.search(kind) for kind in kinds):
        return None
    # Dots of the same length: `text` is quoted by position, and long runs of spaces are slow to match.
    title, left = (_NOT_A_FORM.sub(lambda m: "·" * len(m.group()), t) for t in (title, text))
    joined = re.sub(r"¶[\s/(]*(?=¶)", "", _EMPLOYMENT.sub("¶", left))  # "Umowa o pracę (UoP)" is one
    if _CHOICE.search(joined) or _OTHER_FORM.search(left) or _OTHER_FORM.search(title):
        return None
    for m in _EMPLOYMENT.finditer(left):
        start, end = left.rfind(" ", 0, max(0, m.start() - 80)) + 1, left.find(" ", m.end() + 30)  # whole words
        clause = (re.split(r"[.,;!?•]\s", left[start:m.start()])[-1] + "¶"
                  + re.split(r"[.,;:!?•]\s", left[m.end():end if end != -1 else None])[0])
        if not _NOT_OFFERED.search(clause):
            return "tylko umowa o pracę", _snippet(text, m.start(), m.end())
    return ("tylko umowa o pracę", "") if kinds else None


def _rate(row):
    """Only rates that compare to a B2B hourly one: hourly, daily, or monthly on B2B."""
    top = row.get("salary_max") if row.get("salary_max") is not None else row.get("salary_min")
    period = canonical_period(row.get("salary_period"))
    currency = (row.get("salary_currency") or "PLN").upper()
    fx = 1 if currency in ("PLN", "ZŁ") else APPROXIMATE_PLN_RATES.get(currency)
    if top is None or fx is None or period not in HOURS:
        return None
    # Of several contracts the first is the one the pay is for, or may be.
    if period == "month" and "b2b" not in (row.get("contract") or "").split(",")[0].lower():
        return None
    hourly = float(top) * fx / HOURS[period]
    return (f"stawka do ok. {hourly:.0f} zł/h", "") if hourly < MIN_HOURLY_PLN else None


def find_blockers(row):
    """[(what, phrase from the offer)], empty when nothing stands out."""
    title = re.sub(r"\s+", " ", row.get("title") or "")
    text = re.sub(r"\s+", " ", row.get("description") or "")
    found = [_language(title, text), _residence(text), _contract(row.get("contract") or "", title, text), _rate(row)]
    # "Potentially remote" offers sit in their own e-mail section that already says so.
    if not row.get("remote_hint"):
        found.insert(1, _office(text))
    return [f for f in found if f]
