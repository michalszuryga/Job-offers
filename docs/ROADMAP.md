# Roadmap

Long-term goal: a public, multi-user product — **JOffers** — that anyone can use
the way the author does today.

## Stage 1 — correctness and foundations ✅
- [x] Whole-word keyword matching (substring matches inflated AI/Git points)
- [x] All tests green, CI on every push
- [x] Pinned dependencies, dev dependencies split out
- [x] Scoring settings stored in the database, shared by every device
- [x] Fast dashboard: one cached read instead of several per interaction
- [x] Stale offers expire after 14 days off their board

## Stage 2 — fetch in the background ✅
- [x] Scheduled fetch in GitHub Actions, triggered at 11:00 and 18:00 Europe/Warsaw by cron-job.org
  (GitHub's own crons at :41 is only a fallback: it ran hours late or not at all)
- [x] Fetch history stored in the database (diagnostics survive reloads)
- [x] Daily summary e-mail (Gmail SMTP)
- [x] Check whether boards block GitHub-hosted runners: CzyJestEldorado does (403 on every run),
  so the scheduled fetch leaves it out (`--skip-source CzyJestEldorado`); the others work
- [x] Alert when a source is broken for 48 h or finds nothing for 4 days (in the 11:00 / 18:00 e-mail)

## Stage 3 — new web app (alongside Streamlit, same database)
- [x] React + TypeScript frontend on GitHub Pages, reading Supabase directly
- [x] Supabase Auth (magic link) + row-level security, access via `app_members`
- [x] Offer list with the daily filters, details, status/rate/notice tracking
- [x] Playwright end-to-end tests (desktop + phone, Supabase mocked) in CI
- [x] Product redesign (docs/UI_REDESIGN_PLAN.md): design tokens with light/dark themes,
  Polish and English, prerendered landing page, demo on sample data, privacy page
- [x] Daily triage: the "New" view from the e-mail, explained match score, status in
  two taps with Undo, "Not for me", previous/next, keyboard shortcuts on desktop
- [x] Accessibility (axe, WCAG 2.2 AA) and per-route bundle budgets checked in CI
- [x] Fetch diagnostics in the web app (per-source results of the last fetch, when a source failed or was partial)
- [ ] Scoring settings in the web app
- [ ] "Fetch now" triggers the GitHub workflow instead of scraping in the page

## Stage 3b — multi-tenant data model (once Streamlit is retired)
- [ ] Shared scraped offers; per-user profile, scores, statuses, notes and quoted rates
- [ ] Scheduled fetch scores offers for every user's profile

## Stage 4 — switch over
- [ ] Retire the Streamlit dashboard
- [ ] Postgres only: drop the SQLite fallback, real timestamp types, versioned migrations

## Before going public
- [ ] Legal review: terms of service of each board for commercial reuse of listings
- [x] Privacy policy page (`/privacy`, for the private beta)
- [ ] GDPR review for multi-user accounts and application data
- [ ] Per-user scheduled fetch costs and rate limits
- [ ] Account-based e-mail notifications
- [ ] Billing, if commercialized

## Later ideas
- [x] AI-assisted offer analysis and tailored CV generation (`prepare`, docs/LAPTOP.md): a verdict against the
  owner's fact bank, a CV per offer on request or for strong matches, made only of sentences the owner approved
- [ ] Which CVs and which verdicts get replies: the outcomes are recorded (Interview / Rejected) and the weekly report
  compares them with and without a tailored CV; by verdict is still to do. Needs about 30 applications to say anything
- [ ] Application assistant with human approval before anything is sent
- [x] Visual redesign with a distinct art direction: a departures board (docs/UI_REDESIGN_PLAN.md, *Direction since December 2026*)
- [x] 'Not for me' offers sink to the end of the list instead of hiding
