# The always-on computer

The fetch, e-mails and web app run in the cloud and need no computer. Only the Claude part does:
`prepare` makes the CVs you asked for, judges each new offer against your fact bank and tailors the
CV for the strong ones, through the Claude Code CLI signed in to **that computer's** account. Without
it everything else keeps working, and a CV you asked for waits in the queue.

## Set it up

1. Needs: Git, Python 3.11+, Google Chrome (or Chromium, for the PDFs), Claude Code. On Windows all of it goes
   inside Ubuntu (WSL).
2. Get the code and install it, in a folder that will also hold `CV/`. On macOS keep it out of
   Documents, Desktop and Downloads: cron may not read those.

   ```bash
   mkdir -p ~/JOffers && cd ~/JOffers && git clone https://github.com/michalszuryga/Job-offers.git
   cd Job-offers && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   ```

3. Copy the `CV/` folder (it holds `cv.html` and `facts.yaml`) next to `Job-offers/`, directly from the
   old computer (AirDrop, USB, `scp`), never through Git.
4. Put the settings in `Job-offers/.streamlit/secrets.toml`, which Git ignores:

   ```toml
   DATABASE_URL = "the Supabase session-pooler URL"
   SMTP_USER = "you@gmail.com"
   SMTP_PASSWORD = "a Gmail app password; make a new one, the one in GitHub keeps working"
   APP_URL = "https://michalszuryga.github.io/Job-offers/"
   CLAUDE_CODE_OAUTH_TOKEN = "from `claude setup-token`, good for a year; cron can't open the keychain"
   ```

   `SUMMARY_TO` is optional: another address for the e-mails.
5. Try it on two offers. It prints a verdict for each; an e-mail with a tailored CV comes for a strong one only:

   ```bash
   .venv/bin/python -m job_finder.cli prepare --limit 2
   ```

6. Run it every 5 minutes (`crontab -e`), so that a CV you ask for on the phone is there soon. A run
   with nothing to do takes a few seconds, and a second one never starts while the first still works.

   ```cron
   */5 6-23 * * * cd $HOME/JOffers/Job-offers && PATH=$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin .venv/bin/python -m job_finder.cli prepare >> $HOME/JOffers/prepare.log 2>&1
   ```

   Add the folder `claude` is in to `PATH` if it is another one (`which claude`). In WSL cron stops when no window is
   open: let the Windows Task Scheduler start the same command every 5 minutes with `wsl.exe`.

## What it does in a run

1. The CVs you asked for (*Make a CV* in the web app, *Zrób CV pod tę ofertę* in the e-mail), the oldest
   first, whatever the verdict.
2. New offers from the last three days, the best score first, at most 3 in a run, so that a CV you ask for
   meanwhile waits no longer than that. Each gets a verdict, and a strong one a CV as well, unless it repeats a
   project you applied to in the last 60 days (among the offers that have a verdict). An offer you applied to or
   turned down since the run began is skipped.
3. An e-mail for each strong offer and each CV you asked for, as soon as it is done, with the PDF attached and the
   new sentences listed. The same CVs wait in the web app (table `offer_cvs`).

When something goes wrong:

- **A slip in `facts.yaml`:** nothing runs until it is fixed, and an e-mail says at once where it is.
- **Claude is signed out or over its limit, the database can't be reached:** an e-mail says so when nothing has
  worked for 3 hours, once a day at most. Offers wait for a later run, as long as they are at most three days old;
  CVs you asked for wait without a limit.
- **One offer fails** (an unreadable answer, a PDF Chrome didn't print): only that offer is skipped. A CV you
  asked for is marked as failed. The e-mail says why, and so does the web app unless the offer couldn't be judged
  either; an offer Claude can't judge is given up after three tries.
- **An e-mail about offers can't be sent:** it is kept in `CV/.unsent.json` and sent by the next run, for up to
  three days.
- **The computer is off:** the 11:00 and 18:00 e-mails, sent from the cloud, say so after a day, for a month.

These e-mails name commands of `nowy-laptop.sh`, the owner's own script kept next to `CV/`, which does the steps
above. Without it, `auto` is step 6, `ustawienia` is step 4, and `stan` shows the end of `prepare.log`.

## How the verdict is made

Claude lists what the offer requires and names the fact that covers each item. The code then counts:
a fact id that isn't in `facts.yaml` covers nothing, so experience can't be made up. To teach it
something new about you, add a line to `CV/facts.yaml` (and to `cv.html`, if the CV should say it). Write it the way
the CV should say it, with the exact verb: sentences are made of its words.

## How a CV is kept honest

Claude never writes the CV. It proposes sentences with the ids of the facts behind them, and
`job_finder/cv_plan.py` decides:

- **Every word** of a new sentence comes from the facts of that same job, from the base CV or from a short list of
  plain words (*test, check, system, together…*). Anything else is refused, so a tool, a domain or a
  quality nobody confirmed can't slip in under a new name.
- **What you did** must be the facts' own deed, done to the same thing: "viewed requests" doesn't cover "changed
  requests". Only plain testing (*tested, checked, compared, reported…*) needs no such proof.
- **Strong words** (*led, built, owned, main, every, daily…*), numbers, years and automation must be said of the same
  thing in one of the facts. "Built a web app" doesn't cover "built a test framework".
- **What others did proves nothing.** "Tests written by the developers" or "a friend who built the site" is no work of
  yours, whoever the fact is about.
- **Limits stay.** What a fact calls *once*, *helped* or *read only* can't be told without it.
- **In the profile**, which speaks of the whole career, a sentence can't join things from different jobs, name more than
  one employer, say *currently* of a past job or give a number of years to a tool or a domain.
- A refused sentence gives way to the closest one of the base CV.
- What passes is read once more by Claude, against the same facts, with a verdict for each sentence. One it doubts or
  leaves out is refused too; when the answer can't be read, no new sentence gets in.
- Employers, dates, roles, education, certificates and languages are copied from `cv.html` and compared
  afterwards.

None of this is airtight. On made-up testers the code refused 119 of 120 false sentences written without knowing its
rules, but only 47 of 73 aimed at its gaps. The second reading refused all 27 false ones the code had let in, and none
of the 35 honest ones. The price is that the code also refuses honest sentences (31 of 66 there), and then the base
CV's own wording stays. The false sentences the code refuses live in `tests/cv_claims.yaml`: a change to the rules
must keep refusing them. The ones it let in are not there; only the second reading stopped those.

So **read the new sentences before you send the CV**: `notes.md` next to each PDF starts with them. Below: what changed,
what the offer asks for that the CV doesn't have, and every refused sentence with the reason.
