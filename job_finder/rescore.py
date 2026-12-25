"""Reapplying the scoring rules to stored offers. Shared by the scheduled
fetch (daily, so freshness and the stale penalty move without anyone opening
the dashboard) and the Streamlit dashboard (on a config change)."""

import json
from collections import defaultdict
from datetime import datetime, timezone

from .models import Job, dedup_key
from .scoring import SCORING_VERSION, score_job
from .sources.web_utils import infer_remote, location_work_mode


def scoring_inputs(cfg):
    """Everything that can change a score. Stored as-is in meta 'scoring_profile'
    so the web app shows the same maxima and terms the scorer used."""
    inputs = {key: cfg.get(key) for key in ("candidate", "scoring", "filters", "hard_exclusions")}
    inputs["scoring_version"] = SCORING_VERSION
    return inputs


def config_signature(cfg):
    return json.dumps(scoring_inputs(cfg), sort_keys=True, ensure_ascii=False)


def row_to_job(row):
    published_at = row.get("published_at")
    try:
        published_at = datetime.fromisoformat(published_at.replace("Z", "+00:00")) if published_at else None
    except ValueError:
        published_at = None
    # The current remote inference overrides the stored flag (older parsers set
    # it differently), so remote-only filtering stays consistent across rows.
    remote = None if row.get("remote") is None else bool(row["remote"])
    # The board's own work mode, kept in the location (web_utils.with_work_mode), wins.
    inferred_remote = location_work_mode(row.get("location") or "")
    if inferred_remote is None:
        inferred_remote = infer_remote(" ".join((row.get("title") or "", row.get("description") or "",
                                                 row.get("location") or "")))
        # A "remote" somewhere in the text doesn't bring back an offer the fetch hid: it knew the board's answer.
        if inferred_remote and row.get("reject_reason") == "Remote-only preference":
            inferred_remote = None
    if inferred_remote is not None:
        remote = inferred_remote
    # Job.__post_init__ runs salary.normalize_salary, so a stored row with an
    # impossible period (85 PLN "month") comes back corrected, and rescore()'s
    # upsert writes the corrected salary fields back to the DB.
    return Job(title=row.get("title") or "", company=row.get("company") or "", url=row.get("url") or "",
               source=row.get("source") or "", description=row.get("description") or "",
               location=row.get("location") or "", remote=remote, contract=row.get("contract") or "",
               salary_min=row.get("salary_min"), salary_max=row.get("salary_max"),
               salary_currency=row.get("salary_currency") or "", salary_period=row.get("salary_period") or "",
               seniority=row.get("seniority") or "", published_at=published_at)


# Re-hosts of postings that also exist on a direct board: the copy to drop first.
# Boards that re-post other sites' offers: their copy loses to a direct one.
AGGREGATORS = {"CzyJestEldorado", "Himalayas"}
UNTOUCHED = ("TO_REVIEW", "REVIEW")


def hide_duplicates(jobs, rows):
    """One visible offer per title + company. A fetch stores rejected offers without
    deduplicating them (only their URL matters there), so a rule change that un-rejects
    them — e.g. the potentially remote ones — brought back one copy per city. Keeps the
    copy you acted on, then one with a CV, then a direct board's, then the best score, then the
    oldest; only untouched copies are hidden (rejected as "Duplicate")."""
    by_id = {job.external_id: row for job, row in zip(jobs, rows)}
    status = lambda job: by_id.get(job.external_id, {}).get("application_status") or "TO_REVIEW"
    has_cv = lambda job: bool(by_id.get(job.external_id, {}).get("cv_state"))
    groups = defaultdict(list)
    for job in jobs:
        if not job.rejected:
            groups[dedup_key(job.title, job.company)].append(job)
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda job: (status(job) in UNTOUCHED, not has_cv(job), status(job) == "TO_REVIEW", job.source in AGGREGATORS,
                                    -(job.score or 0), by_id.get(job.external_id, {}).get("first_seen_at") or ""))
        for job in group[1:]:
            if status(job) in UNTOUCHED and not has_cv(job):
                job.rejected, job.reject_reason, job.score = True, "Duplicate", 0
                job.score_breakdown = {"hard_reject": "Duplicate"}
    return jobs


def rescore(store, cfg, meta, visible_rows, today=None, force=False):
    """Rescore on a config change, once a day, or when forced. Returns whether
    anything was rewritten. State lives in the DB, so a new browser session or
    a second run on the same day doesn't rescore on its own. `visible_rows` may be a
    function, called only when the rows are needed (they carry full descriptions)."""
    signature = config_signature(cfg)
    today = str(today or datetime.now(timezone.utc).date())
    config_changed = meta.get("score_config_signature") != signature
    if not (force or config_changed or meta.get("scores_refreshed_on") != today):
        return False

    # A config change can flip hard rejections, so it needs every row. A new
    # day only moves freshness and stale-offer points, which matter just for
    # visible offers — known offers skipped by a fetch are never re-scored
    # otherwise, so their freshness would stay frozen.
    rows = store.list_all() if config_changed else visible_rows() if callable(visible_rows) else visible_rows
    jobs = hide_duplicates([score_job(row_to_job(row), cfg) for row in rows], rows)
    store.upsert_many(jobs, touch_last_seen=False)
    store.set_meta("score_config_signature", signature)
    # Written with every rescore, so the web app's maxima and penalty thresholds
    # always describe the config the stored scores came from.
    store.set_meta("scoring_profile", json.dumps(scoring_inputs(cfg), ensure_ascii=False))
    store.set_meta("scores_refreshed_on", today)
    return True
