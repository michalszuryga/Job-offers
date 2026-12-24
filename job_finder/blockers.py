"""Things in an offer that usually end an application before anyone reads the CV: a required
language the owner doesn't speak, weekly office days hidden in a "remote" offer, a residence
limit outside Poland, a top rate below the owner's floor.

Plain rules over the stored text, no AI, so they run in every fetch. They only warn (in the
e-mail, with the phrase that triggered them) and never hide an offer: wording is messy."""

import re

from .salary import APPROXIMATE_PLN_RATES, canonical_period

MIN_HOURLY_PLN = 100
HOURS = {"hour": 1, "day": 8, "month": 160}

# English, Polish and Spanish are the owner's languages. Stems, with the label shown.
LANGUAGES = {
    "niemiecki": r"german|niemieck\w+", "francuski": r"french|francusk\w+", "niderlandzki": r"dutch|niderlandzk\w+",
    "rosyjski": r"russian|rosyjsk\w+", "ukraiński": r"ukrainian|ukrai[nń]sk\w+", "włoski": r"italian|w[lł]osk\w+",
    "czeski": r"czech|czesk\w+", "portugalski": r"portuguese|portugalsk\w+", "szwedzki": r"swedish|szwedzk\w+",
    "norweski": r"norwegian|norwesk\w+", "duński": r"danish|du[nń]sk\w+", "węgierski": r"hungarian|w[eę]giersk\w+",
}
_LEVEL = r"(?:\b[BC][12]\b|\bfluen\w+|\bnative\b|\bproficien\w+|\bspeaking\b|\bspeaker\b|\bbiegł\w+|\bpłynn\w+|\bkomunikatywn\w+)"
_SKILL = r"(?:\bznajomo[sś][cć]\s+(?:j[eę]zyka\s+)?|\blanguage\b|\bknowledge\s+of\s+|\bwritten\b|\bspoken\b)"
_OPTIONAL = re.compile(
    r"advantage|nice[\s-]to[\s-]have|preferred|\bplus\b|\basset\b|bonus|beneficial|mile\s+widzian|\batut\w*|dodatkow\w+\s+atut"
    r"|welcome|learning|class(?:es)?|lessons|lekcj\w+|kurs\w*|not\s+required|nie\s+jest\s+wymagan", re.I)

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
    r"poland|polsk\w*|polsce|warsaw|krak[oó]w|wroc[lł]aw|gda[nń]sk|europe\w*|\bE\.?U\b|\bEEA\b|\bEMEA\b|\bCEE\b|\bCET\b"
    r"|worldwide|anywhere|eligible\s+countries|time\s*zone", re.I)


def _snippet(text, start, end, margin=45):
    left = text.rfind(" ", 0, max(0, start - margin)) + 1 if start > margin else 0
    right = text.find(" ", min(len(text), end + margin))
    right = right if right != -1 else len(text)
    return ("… " if left else "") + text[left:right].strip(" ,.;•|") + (" …" if right < len(text) else "")


def _language(title, text):
    for label, stem in LANGUAGES.items():
        if re.search(rf"\b(?:{stem})\b", title, re.I):
            return f"wymagany {label}", title
        for m in re.finditer(rf"\b(?:{stem})\b", text, re.I):
            near = text[max(0, m.start() - 45):m.end() + 45]
            if not re.search(_LEVEL, near, re.I) and not re.search(rf"{_SKILL}", near, re.I):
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


def _rate(row):
    """Only rates that compare to a B2B hourly one: hourly, daily, or monthly on B2B."""
    top = row.get("salary_max") if row.get("salary_max") is not None else row.get("salary_min")
    period = canonical_period(row.get("salary_period"))
    currency = (row.get("salary_currency") or "PLN").upper()
    fx = 1 if currency in ("PLN", "ZŁ") else APPROXIMATE_PLN_RATES.get(currency)
    if top is None or fx is None or period not in HOURS:
        return None
    if period == "month" and "b2b" not in (row.get("contract") or "").lower():
        return None
    hourly = float(top) * fx / HOURS[period]
    return (f"stawka do ok. {hourly:.0f} zł/h", "") if hourly < MIN_HOURLY_PLN else None


def find_blockers(row):
    """[(what, phrase from the offer)], empty when nothing stands out."""
    title = re.sub(r"\s+", " ", row.get("title") or "")
    text = re.sub(r"\s+", " ", row.get("description") or "")
    found = [_language(title, text), _residence(text), _rate(row)]
    # "Potentially remote" offers sit in their own e-mail section that already says so.
    if not row.get("remote_hint"):
        found.insert(1, _office(text))
    return [f for f in found if f]
