"""Daily summary e-mail, sent through Gmail SMTP with an app password (the
same one Supabase Auth uses for sign-in links)."""

import json
import os
import re
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

from .blockers import find_blockers
from .rescore import AGGREGATORS
from .storage import SENT_STATUSES

# The summary step runs straight after the fetch. A last fetch older than this
# means today's failed before recording anything, so its new ids and failed
# sources are yesterday's. Well under a day, so a late cron can't hide that.
CURRENT_FETCH_HOURS = 12
# The most offers one e-mail lists.
MAX_LISTED = 100
# Offers on EU-institution projects go first in the e-mail and get a flag.
EU_PATTERN = re.compile(
    r"\b(?:EU|European)\s+(?:institutions?|agenc(?:y|ies)|public\s+(?:sector|organisations?|institutions?))\b"
    r"|\bEuropean\s+(?:Commission|Parliament|Investment\s+Bank|Central\s+Bank)\b|\beu-LISA\b|\bEuropol\b",
    re.I,
)
EU_FLAG = "🇪🇺"
# One-tap "not applying, because…" links under each offer (web ?mark=skip&reason=…).
# Keys must match save_skip_reason() in db/web_access.sql and web/src/lib/router.ts.
SKIP_REASONS = {"rate": "stawka", "fit": "nie pasuje", "hybrid": "hybryda", "language": "język",
                "automation": "automatyzacja", "other": "inny powód"}
# Bigger e-mails leave the reasons out: Gmail cuts a message off at about 100 kB.
MAX_WITH_REASONS = 30
# The weekly report asks about replies to applications this recent; silence needs no click.
REPLY_DAYS = 28
# Seconds to wait before logging in to the mail server again after it dropped the connection.
LOGIN_WAITS = (5, 20)


def is_eu_institution(row):
    return bool(EU_PATTERN.search(" ".join(str(row.get(k) or "") for k in ("title", "company", "description"))))


def _title(row):
    return (f"{EU_FLAG} " if is_eu_institution(row) else "") + (row.get("title") or "")


def _salary(row):
    low, high = row.get("salary_min"), row.get("salary_max")
    if low is None and high is None:
        return ""
    values = [v for v in dict.fromkeys((low, high)) if v is not None]
    amounts = "–".join(f"{v:,.0f}".replace(",", " ") for v in values)
    period = {"hour": "/h", "day": "/dzień", "month": "/mies.", "year": "/rok"}.get((row.get("salary_period") or "").lower(), "")
    return f"{amounts} {row.get('salary_currency') or ''}{period}".strip()


# The e-mails' look: the app's colours (web/src/styles/tokens.css) and links big enough for a thumb, since they are
# read on a phone. Inline, because mail programs drop style sheets.
INK, MUTED, LINE, BORDER, DANGER, WARNING = "#14171A", "#596168", "#DDE1E4", "#737C84", "#BE2318", "#855000"


def page(html):
    return f'<div style="font-family:system-ui,sans-serif;font-size:15px;line-height:1.45;color:{INK}">{html}</div>'


def heading(text):
    return f'<h3 style="font-size:17px;margin:24px 0 6px">{escape(text)}</h3>'


def items(rows):
    """One block per row, with a line between them."""
    return ('<ul style="list-style:none;padding:0;margin:0">'
            + "".join(f'<li style="margin:0;padding:14px 0;border-top:1px solid {LINE}">{row}</li>' for row in rows) + "</ul>")


def link(label, url, style=f"color:{INK}"):
    return f'<a href="{escape(url, quote=True)}" style="{style}">{escape(label)}</a>'


def title_link(label, url):
    return link(label, url, f"font-size:17px;font-weight:600;color:{INK}")


def button(label, url, filled=False):
    return link(label, url, "display:inline-block;margin:8px 8px 0 0;padding:8px 14px;border-radius:6px;text-decoration:none;"
                + (f"border:1px solid {INK};background:{INK};color:#FFFFFF" if filled else f"border:1px solid {BORDER};color:{INK}"))


def note(text):
    """A smaller line; its sign says how bad the news is."""
    color = {"⛔": DANGER, "⚠": WARNING}.get(text[:1], MUTED)
    return f'<br><span style="color:{color};font-size:14px">{escape(text)}</span>'


def skip_links(app_url, offer_id):
    """The one-tap reasons for not applying; the tall lines keep them apart under a thumb."""
    return (f'<div style="margin-top:6px;font-size:14px;line-height:2.4;color:{MUTED}">Nie, bo: ' + " · ".join(
        link(label, app_link(app_url, offer=offer_id, mark="skip", reason=key), f"color:{MUTED}")
        for key, label in SKIP_REASONS.items()) + "</div>")


def _failed_sources(last_run):
    # By type first: an exception's message can be empty (AssertionError()).
    return [
        f"{r['name']}: {r.get('error_type') or 'błąd'}"
        for r in (last_run or {}).get("results", [])
        if (r.get("error_type") or r.get("error")) and r.get("error_type") != "OfferParseError"
    ]


def _plural(n, one, few, many):
    """Polish plural forms: 1 oferta, 2–4 / 22–24 oferty, otherwise ofert."""
    if n == 1:
        return one
    return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def app_link(app_url, **params):
    """APP_URL with `params` as its query, e.g. ?view=new. The path always ends in "/", so
    APP_URL may be set with or without one (GitHub Pages would otherwise redirect
    /Job-offers to /Job-offers/). Values are percent-encoded like encodeURIComponent, so an
    offer id, itself a URL, survives the round trip through ?offer=."""
    parts = urlsplit(app_url.strip())
    path = parts.path if parts.path.endswith("/") else f"{parts.path}/"
    return urlunsplit((parts.scheme, parts.netloc, path, urlencode(params, quote_via=quote), ""))


def fetch_is_current(store, now=None):
    """Whether the last recorded fetch is the one this summary reports on."""
    try:
        finished = datetime.fromisoformat(store.get_meta("last_fetch_at") or "")
    except ValueError:
        return False
    if finished.tzinfo is None:
        finished = finished.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return now - finished <= timedelta(hours=CURRENT_FETCH_HOURS)


def summary_rows(store, fallback_hours=24, now=None):
    """Returns (rows, hours). The e-mail covers exactly the last fetch's own new
    offers that are still visible (meta last_run_new_ids), so a fetch every 30 minutes
    never lists an offer twice. The hours window is the fallback when that fetch isn't
    today's (it failed before recording its new ids) or the meta key is missing."""
    try:
        new_ids = json.loads(store.get_meta("last_run_new_ids") or "null")
    except json.JSONDecodeError:
        new_ids = None
    if not isinstance(new_ids, list) or not fetch_is_current(store, now):
        return store.new_since(fallback_hours), fallback_hours
    return store.visible_by_ids(new_ids), None


def _offer_id(row):
    return row.get("external_id") or row.get("url") or ""


def build_summary(new_rows, last_run, hours=None, alarms=()):
    """Returns (subject, plain_text, html). `hours` set means the rows come from
    the time-window fallback, which the subject then says. Offers that are only
    potentially remote (remote_hint, see web_utils.remote_hint) get a section of
    their own below the rest, each with the phrase that put it there. `alarms` are what
    to check (source_alarms, laptop_alarm), listed at the end."""
    blockers = {_offer_id(row): find_blockers(row) for row in new_rows}
    # Stable sort: plainly remote first, offers with a warning last in their section, then
    # EU-institution offers first, the store's order kept.
    new_rows = sorted(new_rows, key=lambda row: (bool(row.get("remote_hint")), bool(blockers[_offer_id(row)]),
                                                 not is_eu_institution(row)))
    # The best offer (subject, "open the best") is one without a warning, when there is any.
    best = max(new_rows, key=lambda row: (not blockers[_offer_id(row)], row.get("score") or 0), default=None)
    count = len(new_rows)
    eu_count = sum(is_eu_institution(row) for row in new_rows)
    window = f" ({hours} h)" if hours else ""
    if count:
        subject = f"JOffers: {count} {_plural(count, 'nowa oferta', 'nowe oferty', 'nowych ofert')}{window}"
        if eu_count:
            subject += f" · {EU_FLAG} {eu_count} UE"
        # The phone shows the subject: the best offer in it is often enough to decide.
        subject += f" · {best.get('score') or 0:.0f} pkt {best.get('title') or ''} — {best.get('company') or '?'}"
    else:
        subject = f"JOffers: brak nowych ofert{window}"
    # Every new offer is listed — the owner reads them all — up to a safety cap for an
    # unusually big fetch; only beyond it does a "… i jeszcze N" line appear.
    shown = new_rows[:MAX_LISTED]
    more = count - len(shown)
    failed = _failed_sources(last_run)
    app_url = os.environ.get("APP_URL")
    # Numbered in the text itself ("1." … "12."), not with <ol>: Gmail clipped two-digit list
    # numbers. The score follows as "70 pkt" so the two numbers can't be confused.
    numbered = list(enumerate(shown, 1))
    sections = [(None, [(n, r) for n, r in numbered if not r.get("remote_hint")]),
                ("Potencjalnie zdalne", [(n, r) for n, r in numbered if r.get("remote_hint")])]

    from .cv_variants import load_variants, suggest_variant
    variants = load_variants()

    def cv_line(row):
        key = suggest_variant(row, variants)
        return f"CV: {variants[key].get('label') or key}" if key else ""

    def middleman(row):
        # Aggregators re-post companies' offers: applying there may never reach the company's ATS.
        source = row.get("source") or ""
        return (f"Pośrednik ({source}): znajdź ofertę na stronie kariery firmy i aplikuj tam"
                if source in AGGREGATORS else "")

    def warnings(row):
        return [f"{what}: „{phrase}”" if phrase else what for what, phrase in blockers[_offer_id(row)]]

    def applied_link(row):
        # Opens the offer in the app and marks it Applied (web ?mark=applied), one tap.
        return app_link(app_url, offer=_offer_id(row), mark="applied") if app_url else ""

    def cv_link(row):
        # Asks for a CV tailored to this offer (web ?mark=cv); the always-on computer makes it.
        return app_link(app_url, offer=_offer_id(row), mark="cv") if app_url else ""

    lines = []
    for section, rows in sections:
        if not rows:
            continue
        if section:
            lines.extend(["", f"— {section} (hybryda, ale ogłoszenie wspomina o pracy zdalnej) —"])
        for number, row in rows:
            salary = _salary(row)
            lines.append(f"{number}. {row.get('score') or 0:.0f} pkt · {_title(row)} — {row.get('company') or '?'}"
                         + (f" · {salary}" if salary else "") + f"\n   {row.get('url')}")
            if row.get("remote_hint"):
                lines.append(f"   „{row['remote_hint']}”")
            lines.extend(f"   ⛔ {w}" for w in warnings(row))
            if middleman(row):
                lines.append(f"   ⚠️ {middleman(row)}")
            if cv_line(row):
                lines.append(f"   {cv_line(row)}")
            if app_url:
                lines.append(f"   Aplikowałem: {applied_link(row)}")
                lines.append(f"   Zrób CV pod tę ofertę: {cv_link(row)}")
    more_line = f"… i jeszcze {more} {_plural(more, 'oferta', 'oferty', 'ofert')}"
    if more > 0:
        lines.append(more_line)
    if not shown:
        lines.append("Ostatni fetch nie dodał nowych ofert.")
    if failed:
        lines.append("")
        lines.extend(f"⚠️ {f}" for f in failed)
    if alarms:
        lines.extend(["", "Do sprawdzenia:"] + [f"🔕 {a}" for a in alarms])
    text = "\n".join(lines)

    def item(number, row):
        salary = _salary(row)
        html = (f'<span style="color:{MUTED}">{number}.</span> <strong>{row.get("score") or 0:.0f} pkt</strong>'
                + (f" · {escape(salary)}" if salary else "")
                + f'<br>{title_link(_title(row), row.get("url") or "")}<br>{escape(row.get("company") or "?")}')
        if cv_line(row):
            html += f' <span style="color:{MUTED}">· {escape(cv_line(row))}</span>'
        if row.get("remote_hint"):
            html += note(f"„{row['remote_hint']}”")
        html += "".join(note(f"⛔ {warning}") for warning in warnings(row))
        if middleman(row):
            html += note(f"⚠️ {middleman(row)}")
        if app_url and len(shown) <= MAX_WITH_REASONS:
            html += (f'<br>{button("Zrób CV pod tę ofertę", cv_link(row))}{button("✓ Aplikowałem", applied_link(row))}'
                     + skip_links(app_url, _offer_id(row)))
        elif app_url:
            html += f'<br>{link("Zrób CV pod tę ofertę", cv_link(row))} · {link("✓ Aplikowałem", applied_link(row))}'
        return html

    html = ""
    for section, rows in sections:
        if not rows:
            continue
        if section:
            html += (heading(section) + f'<p style="margin:0 0 12px;color:{MUTED};font-size:14px">'
                     'Hybryda lub biuro, ale ogłoszenie wspomina o pracy w pełni zdalnej — warto dopytać.</p>')
        html += items(item(n, r) for n, r in rows)
    if not shown:
        html += "<p>Ostatni fetch nie dodał nowych ofert.</p>"
    if more > 0:
        html += f"<p>{more_line}</p>"
    if failed:
        html += f'<p style="color:{WARNING}">' + "<br>".join(f"⚠️ {escape(f)}" for f in failed) + "</p>"
    if alarms:
        html += (f'<p style="color:{WARNING}"><strong>Do sprawdzenia</strong><br>'
                 + "<br>".join(f"🔕 {escape(a)}" for a in alarms) + "</p>")
    if app_url:
        # The app opens on the New view: the same offers this e-mail lists (web ?view=new).
        links = [("Otwórz JOffers", app_link(app_url, view="new"))]
        if new_rows:
            links.append(("Otwórz najlepszą ofertę", app_link(app_url, offer=_offer_id(best))))
        html += "<p>" + "".join(button(label, url, filled=not n) for n, (label, url) in enumerate(links)) + "</p>"
        text += "\n\n" + "\n".join(f"{label}: {url}" for label, url in links)
    return subject, text, page(html)


def attachment_names(paths):
    """Every CV has the same file name; several in one e-mail also carry their offer's folder name."""
    names = [path.name for path in paths]
    if len(set(names)) == len(names):
        return names
    return [f"{path.stem} - {path.parent.name}{path.suffix}" for path in paths]


def _log_in(user, password):
    """A logged-in connection. One that breaks before that is tried again: nothing has been sent
    yet, so no e-mail can go out twice. A refused password isn't: it would only be refused again."""
    host, port = os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "465"))
    for wait in (*LOGIN_WAITS, None):
        try:
            smtp = smtplib.SMTP_SSL(host, port, timeout=30)
            smtp.login(user, password)
            return smtp
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, ConnectionError, TimeoutError):
            if wait is None:
                raise
        time.sleep(wait)


def send_email(subject, text, html, attachments=()):
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    if not (user and password):
        return False
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"JOffers <{user}>"
    message["To"] = os.environ.get("SUMMARY_TO") or user
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    for path, name in zip(attachments, attachment_names(attachments)):
        message.add_attachment(path.read_bytes(), maintype="application", subtype="pdf", filename=name)
    with _log_in(user, password) as smtp:
        # Not repeated when it breaks: the server may have taken the e-mail already.
        smtp.send_message(message)
    return True


def build_ats_candidates(candidates, app_url=""):
    """Returns (subject, text, html): the companies discover-ats found, each with its board
    and one-tap links that approve or skip it in the web app (?company=ats/slug&decision=…)."""
    from .discover import BOARD_URLS
    count = len(candidates)
    subject = f"JOffers: {count} {_plural(count, 'nowa firma', 'nowe firmy', 'nowych firm')} do akceptacji"
    lines, blocks = [], []
    for number, c in enumerate(candidates, 1):
        board = BOARD_URLS.get(c["ats"], "").format(slug=c["slug"])
        what = (f"{c['name']} — {c['ats'].title()} · {c.get('jobs') or 0} ofert, w tym QA: {c.get('qa_jobs') or 0}"
                + (f" · tablica: „{c['board_name']}”" if c.get("board_name") else ""))
        decide = {d: app_link(app_url, company=f"{c['ats']}/{c['slug']}", decision=d) for d in ("approve", "skip")} \
            if app_url else {}
        lines.append(f"{number}. {what}\n   {board}"
                     + (f"\n   Dodaj: {decide['approve']}\n   Pomiń: {decide['skip']}" if decide else ""))
        blocks.append(
            f'<span style="color:{MUTED}">{number}.</span> {title_link(c["name"], board)}' + note(what.split(" — ", 1)[1])
            + (f'<br>{button("✓ Dodaj", decide["approve"])}{button("✗ Pomiń", decide["skip"])}' if decide else ""))
    intro = ("Firmy, które ostatnio szukały testerów i mają publiczną tablicę ogłoszeń. "
             "Po dodaniu ich oferty QA będą pobierane co 30 minut prosto z ATS-u.")
    text = intro + "\n\n" + "\n".join(lines)
    return subject, text, page(f"<p>{intro}</p>{items(blocks)}")


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _median(values):
    values = sorted(values)
    if not values:
        return None
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2


def _skip_counts(skips, rows, since):
    """[(reason label, count)] for the week, most frequent first. A skip you undid (the offer
    is stored and no longer "Not for me") doesn't count."""
    status = {r.get("external_id"): r.get("application_status") for r in rows}
    counts = {}
    for skip in skips:
        decided = _parse_time(skip.get("decided_at"))
        if decided and decided > since and status.get(skip["external_id"], "DISMISSED") == "DISMISSED":
            label = SKIP_REASONS.get(skip["reason"], skip["reason"])
            counts[label] = counts.get(label, 0) + 1
    return sorted(counts.items(), key=lambda x: -x[1])


def _had_cv(row):
    return row.get("cv_state") == "ready" or bool(row.get("tailored_cv_path"))


def _replies(rows):
    """(replied, applied) among the offers applied to: an interview or a refusal both count as a reply."""
    applied = [r for r in rows if r.get("application_status") in SENT_STATUSES]
    return sum(r.get("application_status") in ("INTERVIEW", "REJECTED") for r in applied), len(applied)


def weekly_stats(rows, now=None, days=7, good_score=60, skips=()):
    """The week in numbers, from stored rows: how fast offers reach JOffers after they
    are published (boards that give only a date are left out: their time is midnight),
    how fast you apply after JOffers shows one, and the good offers nobody acted on."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    new = [r for r in rows if (_parse_time(r.get("first_seen_at")) or since) > since]
    visible = [r for r in new if not r.get("rejected")]
    lags = {}
    for row in visible:
        published, seen = _parse_time(row.get("published_at")), _parse_time(row.get("first_seen_at"))
        # Published this week too: a new source's first fetch brings months-old offers.
        if published and seen and published > since and (published.hour, published.minute, published.second) != (0, 0, 0):
            lags.setdefault(row.get("source") or "?", []).append(max(0.0, (seen - published).total_seconds() / 3600))
    applied = [r for r in rows if r.get("application_status") in SENT_STATUSES
               and (_parse_time(r.get("applied_at")) or since) > since]
    to_apply = [((_parse_time(r["applied_at"]) - _parse_time(r["first_seen_at"])).total_seconds() / 3600)
                for r in applied if _parse_time(r.get("first_seen_at"))]
    untouched = [r for r in visible if (r.get("score") or 0) >= good_score
                 and (r.get("application_status") or "TO_REVIEW") in ("TO_REVIEW", "REVIEW")]
    all_lags = [h for values in lags.values() for h in values]
    replied, applied_total = _replies(rows)
    return {
        "new": len(new), "visible": len(visible),
        "maybe": sum(1 for r in visible if r.get("remote_hint")),
        "good": sum(1 for r in visible if (r.get("score") or 0) >= good_score),
        "lag_hours": _median(all_lags),
        "lag_by_source": sorted(((source, _median(v), len(v)) for source, v in lags.items()), key=lambda x: x[1]),
        "applied": len(applied), "apply_hours": _median(to_apply),
        "replied": replied, "applied_total": applied_total,
        "replies_with_cv": _replies([r for r in rows if _had_cv(r)]),
        "replies_without_cv": _replies([r for r in rows if not _had_cv(r)]),
        "awaiting": sorted((r for r in rows if r.get("application_status") == "APPLIED"
                            and (_parse_time(r.get("applied_at")) or now - timedelta(days=REPLY_DAYS + 1))
                            > now - timedelta(days=REPLY_DAYS)), key=lambda r: r["applied_at"], reverse=True),
        "skip_reasons": _skip_counts(skips, rows, since),
        "untouched_good": sorted(untouched, key=lambda r: -(r.get("score") or 0)),
    }


def source_alarms(runs, rows, now=None, broken_hours=48, quiet_days=4, history_days=30, min_days=3):
    """Sources worth a look, as e-mail lines. Two kinds:
    - broken: every run in the last `broken_hours` (at least two) failed or listed nothing;
    - quiet: it loads, yet stored no new offer for `quiet_days`, though before that it
      brought new offers on at least `min_days` different days (a board's first, one-off
      backfill doesn't count — single-company boards are quiet by nature).
    Only sources that still run are checked: one left out on purpose (--skip-source) isn't news."""
    now = now or datetime.now(timezone.utc)
    recent = {}
    for run in sorted(runs, key=lambda r: r.get("started_at") or "", reverse=True):
        started = _parse_time(run.get("started_at"))
        if started and now - timedelta(hours=broken_hours) < started <= now:
            for result in run.get("results") or []:
                recent.setdefault(result["name"], []).append(result)
    alarms, broken = [], set()
    for name, results in sorted(recent.items()):
        failed = [r for r in results
                  if not r.get("candidates") or r.get("error_type") not in ("", None, "OfferParseError")]
        if len(results) >= 2 and len(failed) == len(results):
            broken.add(name)
            why = results[0].get("error_type") or "pusta lista ogłoszeń"
            alarms.append(f"{name}: nie działa od {broken_hours} h ({len(results)} "
                          f"{_plural(len(results), 'próba', 'próby', 'prób')}, ostatnio: {why})")
    quiet_since, history_since = now - timedelta(days=quiet_days), now - timedelta(days=history_days)
    for name in sorted(set(recent) - broken):
        seen = sorted(t for t in (_parse_time(r.get("first_seen_at")) for r in rows if r.get("source") == name) if t)
        if not seen or seen[-1] > quiet_since:
            continue
        days = {t.date() for t in seen if history_since < t <= quiet_since} - {seen[0].date()}
        if len(days) >= min_days:
            idle = (now - seen[-1]).days
            alarms.append(f"{name}: od {idle} {_plural(idle, 'dnia', 'dni', 'dni')} ani jednej nowej oferty "
                          f"(wcześniej nowe w {len(days)} {_plural(len(days), 'dzień', 'dni', 'dni')} z {history_days})")
    return alarms


def laptop_alarm(store, now=None):
    """[a line] when the computer that judges offers and makes the CVs has been silent for a day: it can't
    say so itself. After a month it is off on purpose."""
    seen = _parse_time(store.get_meta("last_prepare_at"))
    idle = (now or datetime.now(timezone.utc)) - seen if seen else timedelta()
    if not timedelta(days=1) <= idle < timedelta(days=30):
        return []
    return [f"Laptop: od {idle.days} {_plural(idle.days, 'dnia', 'dni', 'dni')} nie ocenia ofert i nie robi CV. "
            "Zaloguj się do niego i w folderze JOffers uruchom: bash nowy-laptop.sh stan"]


def _hours(value):
    if value is None:
        return "—"
    return f"{value * 60:.0f} min" if value < 1 else f"{value:.1f} h" if value < 48 else f"{value / 24:.1f} dni"


def build_weekly(stats, candidates, app_url="", alarms=()):
    """Returns (subject, text, html): the Monday report, then the companies to approve."""
    subject = f"JOffers: tydzień — {stats['visible']} ofert, {stats['applied']} aplikacji"
    if candidates:
        subject += f" · {len(candidates)} {_plural(len(candidates), 'firma', 'firmy', 'firm')} do akceptacji"
    facts = [
        f"Nowe oferty: {stats['visible']} widocznych (z {stats['new']} pobranych), w tym ≥60 pkt: {stats['good']}, "
        f"potencjalnie zdalnych: {stats['maybe']}",
        f"Od publikacji do JOffers (mediana): {_hours(stats['lag_hours'])}",
        f"Oznaczonych jako „Aplikowałem”: {stats['applied']}"
        + (f", od pojawienia się w JOffers do aplikacji (mediana): {_hours(stats['apply_hours'])}"
           if stats["apply_hours"] is not None else ""),
        f"Odpowiedzi (rozmowa lub odmowa): {stats['replied']} z {stats['applied_total']} aplikacji",
        f"Dobre oferty (≥60 pkt) bez reakcji: {len(stats['untouched_good'])}",
    ]
    if stats["replies_with_cv"][1]:
        facts.append("Odpowiedzi z dopasowanym CV: {} z {}, bez niego: {} z {}".format(
            *stats["replies_with_cv"], *stats["replies_without_cv"]))
    if stats["skip_reasons"]:
        facts.append("Pominięte, bo: " + ", ".join(f"{label} {n}" for label, n in stats["skip_reasons"]))
    by_source = [f"{source}: {_hours(h)} ({n})" for source, h, n in stats["lag_by_source"]]
    waiting = [f"{r.get('score') or 0:.0f} pkt · {r.get('title')} — {r.get('company')}"
               + (f"\n   {app_link(app_url, offer=_offer_id(r))}" if app_url else f"\n   {r.get('url')}")
               for r in stats["untouched_good"][:10]]
    text = "\n".join(facts)
    if by_source:
        text += "\n\nCzas do JOffers wg źródła: " + "; ".join(by_source)
    if waiting:
        text += "\n\nCzekają na decyzję:\n" + "\n".join(waiting)
    html = "<ul>" + "".join(f"<li>{escape(f)}</li>" for f in facts) + "</ul>"
    if by_source:
        html += f'<p style="color:{MUTED};font-size:14px">Czas do JOffers wg źródła: {escape("; ".join(by_source))}</p>'
    if waiting:
        html += heading("Czekają na decyzję") + items(
            title_link(r.get("title") or "", app_link(app_url, offer=_offer_id(r)) if app_url else r.get("url") or "")
            + f'<br>{escape(r.get("company") or "")} · {r.get("score") or 0:.0f} pkt' for r in stats["untouched_good"][:10])
    if stats["awaiting"] and app_url:
        # Only a reply needs a click; an application left alone counts as silence.
        ask = f"Ktoś się odezwał? (aplikacje z {REPLY_DAYS} dni; cisza = nic nie klikaj)"
        replies = [(f"{r.get('title')} — {r.get('company')} ({str(r['applied_at'])[:10]})",
                    app_link(app_url, offer=_offer_id(r), mark="interview"),
                    app_link(app_url, offer=_offer_id(r), mark="rejected")) for r in stats["awaiting"]]
        text += f"\n\n{ask}\n" + "\n".join(f"{what}\n   Odezwali się: {yes}\n   Odmowa: {no}" for what, yes, no in replies)
        html += heading(ask) + items(
            f'{escape(what)}<br>{button("✓ Odezwali się", yes)}{button("✗ Odmowa", no)}' for what, yes, no in replies)
    if alarms:
        text += "\n\nDo sprawdzenia:\n" + "\n".join(f"🔕 {a}" for a in alarms)
        html += heading("Do sprawdzenia") + "<ul>" + "".join(f"<li>{escape(a)}</li>" for a in alarms) + "</ul>"
    if candidates:
        _, ctext, chtml = build_ats_candidates(candidates, app_url)
        text += "\n\n— Firmy do akceptacji —\n" + ctext
        html += heading("Firmy do akceptacji") + chtml
    return subject, text, page(html)
