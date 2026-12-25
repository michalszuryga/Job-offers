# Instructions for AI agents (Claude, Gemini, …)

Read `README.md` first (features, architecture, local run, deployment), then `docs/HOSTING.md`
(what runs where, which credentials) and `docs/ROADMAP.md`. Only on the owner's disk (gitignored):
`docs/JOB_SEARCH_PLAN.md`, the record of a finished plan with the reasons behind it.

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
3. **No personal data in the repo** beyond what is already there by design (the data controller's name and address
   for the privacy page: defaults in `web-pages.yml`, overridden by `CONTROLLER_NAME` / `CONTACT_EMAIL`): no names of the owner's employers or clients, no remarks on how the job search goes.
   The CV lives outside the repo in `../CV`.
4. **Respect the boards.** Don't scrape what a site's terms or robots.txt forbid (e.g. Jobgether), and don't
   work around blocks (CzyJestEldorado blocks GitHub runners — it is skipped there, not proxied).
   Himalayas offers must link back to Himalayas.
5. **Production database changes** (`db/*.sql` against Supabase) need the owner's explicit approval first.
6. **Tests before "done":** `pytest -q` (Python), and for `web/`: `npm run lint`, `npm run test:unit`,
   `npm run build`, `npm run check-bundle` and `npm run test:e2e` (Supabase is mocked). GitHub also runs the Python tests
   on Postgres, with the access rules of `db/web_access.sql`. Visual baselines only from the Linux Playwright container (see README).

## Git

- This repo has a repo-local identity and the remote `git@github-personal:michalszuryga/Job-offers.git` (SSH alias
  with a personal key). Never change the global git config, and never use the `gh` CLI here: both may belong to
  another account.
- **Ask before every commit and every push**, showing what goes in. A push to `main` that touches `web/` deploys the
  web app at once. Small, descriptive commits, without an AI signature.

## Decisions already made (don't re-propose unless asked)

- Keep the `automation_title` −30 score penalty, even though it hits Playwright/TS automation roles.
- Hybrid offers with strong "fully remote possible" phrases go to a separate *Potencjalnie zdalne* bucket
  (`remote_hint`), not into the main remote list.
- Notifications are e-mails: per fast run only when something is new, the 11:00/18:00 summary, the Monday weekly
  report, and from `prepare` one for each strong offer or CV asked for and one when it fails. No push/ntfy.
- New ATS companies found by `discover-ats` wait for the owner's approval (Monday e-mail links).
- CV tailoring runs locally through the `claude -p` CLI (owner's subscription, no paid API). Other agents can't
  run it; don't replace it with a paid API without asking.
- The model picks, the code writes: every sentence of a tailored CV and of a draft message to a recruiter is the owner's own,
  from `cv.html` or `sentences.yaml`, word for word (`job_finder/cv_plan.py`). Never let text written by a model into either,
  however well it is checked: rules that judged such sentences kept letting false ones through.
- A sentence goes into `sentences.yaml` only after the owner has read that very sentence and approved it.
- Applications are never sent automatically.

## Operations to remember

- Punctual triggers come from the owner's cron-job.org account (11:00 / 18:00 full, fast tier every 30 min on
  workdays). The fine-grained GitHub token `joffers-daily-fetch-trigger` **expires 2027-06-14** — remind the
  owner to renew it and update the cron-job.org Authorization header before then.
- Silent-source alarm: a source broken for 48 h or quiet for 4 days is flagged in the e-mails — check those
  first when the owner says "few offers lately".
- Adding companies = editing `config/companies.yaml` only; then check that the GitHub-runner fetch doesn't get
  403 for them.
- The database is on a free plan that counts what is read (5 GB a month). Nothing that runs every 30 minutes may read
  whole rows: use `store.list_fields(...)`.
- `JobStore()` migrates whatever `DATABASE_URL` points to. Tests and trials run on SQLite. `prepare`, `tailor-cv` and
  `decide-ats` take the address from `.streamlit/secrets.toml` by themselves: for a trial put `DATABASE_URL= SMTP_USER=`
  before the command and point `JOFFERS_CV_DIR` at a copy of the CV folder. The old dashboard (`streamlit run`) can't be
  tried that way: Streamlit loads the file itself, over an empty variable too.
