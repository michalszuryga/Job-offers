import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import perf_counter

from .config import load_config, overrides_from_meta
from .models import dedup_key
from .rescore import AGGREGATORS, hide_duplicates, rescore, row_to_job
from .scoring import score_job
from .storage import JobStore
from .sources.nofluff import NoFluffSource
from .sources.pracuj import PracujSource
from .sources.justjoin import JustJoinSource
from .sources.remoteok import RemoteOKSource
from .sources.weworkremotely import WeWorkRemotelySource
from .sources.bulldogjob import BulldogJobSource
from .sources.testdevjobs import TestDevJobsSource
from .sources.eldorado import EldoradoSource
from .sources.himalayas import HimalayasSource
from .sources.solidjobs import SolidJobsSource
from .sources.infojobs import InfoJobsSource
from .sources.ats import (AshbySource, GreenhouseSource, LeverSource, RecruiteeSource, SmartRecruitersSource,
                          TalentClueSource, WorkableSearchSource, WorkableSource, WorkdaySource)


@dataclass
class SourceResult:
    name: str
    count: int = 0
    inserted: int = 0
    updated: int = 0
    rejected: int = 0
    duplicate: int = 0
    candidates: int = 0
    parsed: int = 0
    skipped_known: int = 0
    rejected_by_reason: dict = field(default_factory=dict)
    seconds: float = 0.0
    error: str = ""
    error_type: str = ""
    expired: int = 0
    inserted_urls: list = field(default_factory=list)
    # Offers kept although an aggregator's copy was there first (the aggregator's gets hidden).
    superseded: int = 0


class _SeenRecorder(set):
    """known_urls stand-in that records every URL a source checks against it,
    i.e. every offer still on its listing — including known ones it skips
    without re-parsing, which would otherwise never be marked as still live."""

    def __init__(self, known):
        super().__init__(known)
        self.asked = set()

    def __contains__(self, item):
        self.asked.add(item)
        return super().__contains__(item)


def _fetch_and_score(source, cfg, known_urls):
    """Network I/O only — no DB writes here, so sources can run concurrently
    without a lock. Storing happens afterwards, serially, once every source's
    jobs are in hand and can be deduplicated against each other."""
    started = perf_counter()
    try:
        jobs = source.fetch(known_urls=known_urls)
        scored_jobs = [score_job(job, cfg) for job in jobs]
        return {
            "source": source,
            "scored_jobs": scored_jobs,
            "count": len(jobs),
            "candidates": getattr(source, "candidates", len(jobs)),
            "parsed": getattr(source, "parsed", len(jobs)),
            "skipped_known": getattr(source, "skipped_known", 0),
            "seconds": perf_counter() - started,
            "error": "; ".join(source.errors[:3]) if getattr(source, "errors", None) else "",
            "error_type": "OfferParseError" if getattr(source, "errors", None) else "",
        }
    except Exception as exc:
        return {
            "source": source,
            "scored_jobs": [],
            "count": 0, "candidates": 0, "parsed": 0, "skipped_known": 0,
            "seconds": perf_counter() - started,
            "error": str(exc),
            "error_type": type(exc).__name__,
        }


# For UI use (e.g. "N/SOURCE_COUNT sources fetched so far") — kept as a plain
# number, not a captured list of the classes themselves: collect_live_jobs()
# below looks up each source class by name at call time (module-level lookup),
# which is what lets tests monkeypatch e.g. `collector.JustJoinSource` and have
# it take effect. A list captured once at import time would freeze in the
# original classes and silently ignore any later monkeypatching.
SOURCE_COUNT = 20
SENSITIVE_SOURCE_COUNT = 3  # Pracuj.pl, No Fluff Jobs, CzyJestEldorado


def collect_live_jobs(config_path="config/profile.yaml", on_source_fetched=None, skip_sensitive=False,
                      store=None, expire_after_days=14, skip_names=(), tier="full"):
    """Returns (results, cfg): cfg is the effective config (profile + DB
    overrides) every offer was scored with, so callers can record and reuse it
    instead of reloading a possibly different one."""
    store = store or JobStore()
    cfg = load_config(config_path, overrides_from_meta(store.get_all_meta()))
    sources = [
        NoFluffSource(), PracujSource(), JustJoinSource(),
        RemoteOKSource(), WeWorkRemotelySource(), BulldogJobSource(), TestDevJobsSource(),
        EldoradoSource(),
        # Companies' own ATS job boards (EU-institution contractors), from config/companies.yaml.
        WorkableSource(), SmartRecruitersSource(), TalentClueSource(),
        # Product companies' public ATS boards (companies.yaml + approved discoveries).
        GreenhouseSource(), LeverSource(), AshbySource(), RecruiteeSource(), WorkdaySource(),
        # Workable's own search across every company on it.
        WorkableSearchSource(),
        # Remote board (Himalayas) and a Polish board's aggregator API (Solid.jobs).
        HimalayasSource(), SolidJobsSource(),
        # Spain's main board, official API (needs INFOJOBS_CLIENT_ID / _SECRET).
        InfoJobsSource(),
    ]
    sources = [source for source in sources if getattr(source, "ready", lambda: True)()]
    for source in sources:
        # Companies you approved from discover-ats join the ones in companies.yaml.
        ats = getattr(source, "ats", "")
        if ats and isinstance(getattr(source, "companies", None), list):
            configured = {str(c.get("slug")) for c in source.companies}
            source.companies = source.companies + [c for c in store.approved_ats(ats) if c["slug"] not in configured]
    if tier == "fast":
        # The every-30-minutes workday run: light sources only (JobSource.tier).
        sources = [source for source in sources if getattr(source, "tier", "full") == "fast"]
    if skip_sensitive:
        # Skip sources that have shown rate-limiting/blocking under load
        # (Pracuj.pl, No Fluff Jobs, CzyJestEldorado) — for a fast run, or to
        # avoid poking a site that's already actively blocking this IP.
        sources = [source for source in sources if not source.sensitive]
    if skip_names:
        # E.g. a board that blocks GitHub-hosted runners: leaving it out keeps
        # a permanent "failed" off the dashboard and the e-mail.
        skip = {name.lower() for name in skip_names}
        sources = [source for source in sources if source.name.lower() not in skip]
    # Offers already in the database don't need their detail page re-fetched;
    # this is what keeps repeat fetches fast (and Pracuj.pl's Cloudflare
    # protection happy) once the first cold run has populated the store.
    existing_rows = store.list_fields("url", "external_id", "title", "company", "source")
    known_urls = {row["url"] for row in existing_rows}
    known_ids = {row["external_id"] for row in existing_rows}
    # Aggregators (e.g. CzyJestEldorado) re-host postings that already exist
    # under a different URL on a direct board — URL-based known_urls can't
    # catch that, so seed a title+company dedup set from what's already stored.
    # Each key remembers whose copy it is: a direct copy (the company's ATS, a board) beats
    # an aggregator's (Himalayas, CzyJestEldorado), so you apply at the source.
    seen_dedup_keys = {}
    for row in existing_rows:
        key = dedup_key(row.get("title"), row.get("company"))
        if seen_dedup_keys.get(key, "") in AGGREGATORS or key not in seen_dedup_keys:
            seen_dedup_keys[key] = row.get("source") or ""
    superseded_keys = set()

    # Sources are independent and network-bound; fetching them concurrently
    # keeps total wall-clock close to the slowest single source instead of
    # their sum (Pracuj's rate-limited fetch alone can take a minute).
    #
    # Storing + dedup happens right here, inline, as each source finishes —
    # not in a second pass after every source is done. That's what lets a
    # caller show real offers appearing progressively instead of one blank
    # wait for the slowest source. Dedup stays correct either way (a later
    # completion never misses an earlier one's keys), but which source "wins"
    # when the same posting shows up on two of them depends on completion
    # order, not the list order above — e.g. if an aggregator happens to finish
    # first, its copy is what gets kept and the direct board's is the duplicate.
    results = []
    recorders = {source: _SeenRecorder(known_urls) for source in sources}
    with ThreadPoolExecutor(max_workers=len(sources)) as executor:
        futures = {
            executor.submit(_fetch_and_score, source, cfg, recorders[source]): source
            for source in sources
        }
        for future in as_completed(futures):
            source = futures[future]
            raw = future.result()

            inserted = updated = rejected = duplicate = superseded = 0
            rejected_by_reason = {}
            inserted_urls = []
            new_jobs = []
            to_store = []
            for scored in raw["scored_jobs"]:
                if getattr(scored, "rejected", False):
                    rejected += 1
                    reason = scored.reject_reason or "Unknown"
                    rejected_by_reason[reason] = rejected_by_reason.get(reason, 0) + 1
                    # Store rejected offers too (hidden from the dashboard by
                    # the rejected=0 filter) so their URL is known next time
                    # and its detail page doesn't need re-fetching.
                    to_store.append(scored)
                    continue

                key = dedup_key(scored.title, scored.company)
                if key in seen_dedup_keys:
                    if not (seen_dedup_keys[key] in AGGREGATORS and source.name not in AGGREGATORS):
                        duplicate += 1
                        continue
                    superseded += 1
                    superseded_keys.add(key)
                seen_dedup_keys[key] = source.name

                to_store.append(scored)
                if scored.external_id in known_ids:
                    updated += 1
                else:
                    known_ids.add(scored.external_id)
                    inserted += 1
                    inserted_urls.append(scored.external_id)
                    new_jobs.append(scored)

            # One bulk write per source: per-offer writes cost a full network
            # round trip each against a remote Postgres.
            store.upsert_many(to_store)
            expired = 0
            listing_ok = raw["candidates"] > 0 and raw["error_type"] in ("", "OfferParseError")
            if listing_ok:
                seen = recorders[source].asked | {job.external_id for job in raw["scored_jobs"]}
                store.touch_seen(seen)
                # Only for a source whose listing actually loaded — a blocked or
                # failed source would otherwise make all its offers look expired.
                expired = store.delete_expired(source.name, expire_after_days)

            result = SourceResult(
                name=source.name,
                count=raw["count"],
                inserted=inserted,
                updated=updated,
                rejected=rejected,
                duplicate=duplicate,
                candidates=raw["candidates"],
                parsed=raw["parsed"],
                skipped_known=raw["skipped_known"],
                rejected_by_reason=rejected_by_reason,
                seconds=raw["seconds"],
                error=raw["error"],
                error_type=raw["error_type"],
                expired=expired,
                inserted_urls=inserted_urls,
                superseded=superseded,
            )
            results.append(result)

            # Fired on the main thread as soon as this source is fetched AND
            # stored — the dashboard can render `new_jobs` immediately rather
            # than waiting for every source to finish.
            if on_source_fetched:
                on_source_fetched(raw, result, new_jobs)

    if superseded_keys:
        # Hide the aggregator's copy of each offer a direct source brought too — unless
        # you already acted on it (hide_duplicates keeps that one).
        rows = store.visible_by_ids(row["external_id"] for row in store.list_fields("external_id", "title", "company")
                                    if dedup_key(row["title"], row["company"]) in superseded_keys)
        jobs = hide_duplicates([score_job(row_to_job(row), cfg) for row in rows], rows)
        store.upsert_many([job for job in jobs if job.reject_reason == "Duplicate"], touch_last_seen=False)
    return results, cfg


def result_to_dict(result):
    return {
        "name": result.name, "count": result.count, "inserted": result.inserted,
        "updated": result.updated, "rejected": result.rejected, "duplicate": result.duplicate,
        "expired": result.expired, "candidates": result.candidates, "parsed": result.parsed,
        "skipped_known": result.skipped_known, "rejected_by_reason": result.rejected_by_reason,
        "seconds": round(result.seconds, 2), "error": result.error, "error_type": result.error_type,
    }


# The web app's "New" view: offers first seen this long ago or less. With a fetch every
# 30 minutes, "the last fetch" alone would be a handful of offers.
NEW_VIEW_HOURS = 24


def run_fetch(store, trigger, skip_sensitive=False, on_source_fetched=None, skip_names=(), tier="full"):
    """One fetch end to end — shared by the dashboard button and the scheduled
    GitHub Actions run so both record the same "last fetch" state. tier="fast" is the
    light every-30-minutes run (JobSource.tier); "full" reads every source."""
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results, cfg = collect_live_jobs(on_source_fetched=on_source_fetched, skip_sensitive=skip_sensitive,
                                     store=store, skip_names=skip_names, tier=tier)
    finished_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    store.set_meta("last_fetch_at", finished_at)
    if tier == "full":
        # The 11:00 / 18:00 slots are done only by a full fetch (cli daily-due).
        store.set_meta("last_full_fetch_at", finished_at)
    # This run's own new offers: what its e-mail lists (notify.summary_rows).
    store.set_meta("last_run_new_ids", json.dumps(sorted({url for r in results for url in r.inserted_urls})))
    store.set_meta("last_fetch_new_ids", json.dumps(sorted(store.new_ids_since(NEW_VIEW_HOURS))))
    store.record_fetch_run(started_at, finished_at, trigger if tier == "full" else f"{trigger} ({tier})",
                           [result_to_dict(r) for r in results])
    # Known offers are skipped by the sources, so without this their freshness
    # and stale penalty would only move when someone opened the dashboard. It also
    # writes meta 'scoring_profile', which the web app reads category maxima from.
    # The fast runs rescore only on a new day or a config change (rescore() decides).
    rescore(store, cfg, store.get_all_meta(), lambda: store.list(0), force=tier == "full")
    return results
