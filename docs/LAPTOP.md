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

3. Copy the `CV/` folder (it holds `cv.html`, `facts.yaml` and `sentences.yaml`) next to `Job-offers/`, directly from the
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
3. An e-mail for each strong offer and each CV you asked for, as soon as it is done, with the PDF attached. The
   same CVs wait in the web app (table `offer_cvs`).

When something goes wrong:

- **A slip in `facts.yaml` or `sentences.yaml`:** nothing runs until it is fixed, and an e-mail says at once where it is.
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
something new about you, add a line to `CV/facts.yaml`. For the CV to say it, add a sentence to `CV/sentences.yaml`.

## How a CV is kept honest

Claude doesn't write a word of the CV. It gets the sentences you have approved, each under a number, and answers with
numbers. `job_finder/cv_plan.py` puts those sentences into a copy of `cv.html`:

- **Applications sent outside JOffers** go in `CV/applied.yaml` (optional: a list of `company`, `title`, `date`). An offer with
  that company and title, or those of one marked "Applied", gets no CV unless you ask for it a second time.
- **Sentences** come from `cv.html` and `CV/sentences.yaml`, word for word. Any text in an answer is ignored.
- A sentence listed under one job never appears under another, and of several wordings of one thing only one is used.
- **Skills and the role name** come from the same two files.
- Employers, dates, roles, education, certificates and languages stay as they are in `cv.html`: Claude can't change them.
- **The finished page is read once more by the code.** A text that is in neither file, or a fixed part that differs by a
  letter, stops the CV, and the e-mail says so.

So a CV needs no reading before you send it, as long as the sentences in the two files are true. Add one only after you
have read it and could tell more about it in an interview. The file, with every part optional:

```yaml
headlines: [Software Tester]        # role names, beside the one in cv.html
openings:                           # the first sentence of the profile: who you are
  - Tester with 5 years in online shops.
profile:                            # the other ones; a list inside the list holds wordings of one thing
  - ["Most of the work is manual API testing.", "Manual API testing is the main focus."]
jobs:                               # by the short names from "jobs:" in facts.yaml
  acme:
    - ["API testing with Postman.", "Manual API testing of a booking system with Postman."]  # the first is in cv.html
    - Checked booking data with SQL.
skills:                             # by the groups of cv.html
  Tools: [Git]
messages:                           # by language: the draft message; the first one opens it, the rest keep this order
  en: [I test booking APIs by hand.]
```

A sentence that says two of `cv.html`'s at once stands in two lists, beside each of them. Of two roles at one employer
`acme` is the older and `acme+` the newer. Quotation marks keep a text with a colon in one piece, and in the `[a, b]` form one with a comma. A slip in one of the files
stops the run before the first offer and is named with its place. The draft message is made the same way; without `messages`
there is none.
`notes.md` next to each PDF says what was moved or left out, and what the offer asks for that the CV doesn't have.
