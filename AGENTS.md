# Instructions for AI agents (Claude, Gemini, …)

Read `README.md` first (features, architecture, local run, deployment), then `docs/HOSTING.md`
(what runs where, which credentials) and `docs/ROADMAP.md`. Local-only plans (gitignored, present on the
owner's disk): `docs/JOB_SEARCH_PLAN.md`, `docs/SOURCES_PLAN.md` — read their *Progress* sections before
continuing that work.

## Context

JOffers is the owner's daily job-search tool (remote QA roles: manual + API, Playwright/TypeScript automation,
EU-institution contractors) and a public portfolio piece; long term it may become a public multi-user product.
**Talk to the owner in Polish**, briefly and concretely. Code, commits and docs in this repo are in English.

## Ground rules

1. **Lean execution.** The owner pays for tokens and dislikes over-engineering: do the task directly, no large
   multi-agent runs, no speculative refactors. Ask before anything big.
2. **Secrets never in git** (the repo is public): `DATABASE_URL`, SMTP password, InfoJobs keys, tokens live in
   GitHub Secrets, Streamlit secrets and gitignored local files (`.streamlit/secrets.toml`, `web/.env.local`).
   Don't print them. The owner types passwords and signs in himself.
3. **No personal data in the repo** beyond what is already there by design (the controller name/contact are
   repository variables). The CV lives outside the repo in `../CV`.
4. **Respect the boards.** Don't scrape what a site's terms or robots.txt forbid (e.g. Jobgether), and don't
   work around blocks (CzyJestEldorado blocks GitHub runners — it is skipped there, not proxied).
   Himalayas offers must link back to Himalayas.
5. **Production database changes** (`db/*.sql` against Supabase) need the owner's explicit approval first.
6. **Tests before "done":** `pytest -q` (Python), and for `web/`: `npm run build` and `npm run test:e2e`
   (Supabase is mocked). Visual baselines only from the Linux Playwright container (see README).

## Git (owner's work laptop)

- Global git config belongs to the owner's **work** account — never change it. This repo has a repo-local
  identity and the remote `git@github-personal:michalszuryga/Job-offers.git` (SSH alias with a personal key).
- The `gh` CLI on that laptop is logged into the work account: it cannot dispatch workflows on this repo.
- Commit and push to `main` yourself only when the owner asked for the change; small, descriptive commits.

## Decisions already made (don't re-propose unless asked)

- Keep the `automation_title` −30 score penalty, even though it hits Playwright/TS automation roles.
- Hybrid offers with strong "fully remote possible" phrases go to a separate *Potencjalnie zdalne* bucket
  (`remote_hint`), not into the main remote list.
- Notifications are e-mails: per fast run only when something is new, plus the 11:00/18:00 summary and the
  Monday weekly report. No push/ntfy.
- New ATS companies found by `discover-ats` wait for the owner's approval (Monday e-mail links).
- CV tailoring runs locally through the `claude -p` CLI (owner's subscription, no paid API). Other agents can't
  run it; don't replace it with a paid API without asking.

## Operations to remember

- Punctual triggers come from the owner's cron-job.org account (11:00 / 18:00 full, fast tier every 30 min on
  workdays). The fine-grained GitHub token `joffers-daily-fetch-trigger` **expires 2027-06-14** — remind the
  owner to renew it and update the cron-job.org Authorization header before then.
- Silent-source alarm: a source broken for 48 h or quiet for 4 days is flagged in the e-mails — check those
  first when the owner says "few offers lately".
- Adding companies = editing `config/companies.yaml` only; then check that the GitHub-runner fetch doesn't get
  403 for them.
