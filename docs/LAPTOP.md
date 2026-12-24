# The always-on computer

The fetch, e-mails and web app run in the cloud and need no computer. Only the Claude part does:
`prepare` judges each new offer against your fact bank and tailors the CV for the strong ones,
through the Claude Code CLI signed in to **that computer's** account. Without it everything else
keeps working.

## Move it there

1. Needs: Git, Python 3.12+, Google Chrome (or Chromium, for the PDFs), Claude Code.
2. Get the code and install it, in a folder that will also hold `CV/`:

   ```bash
   mkdir -p ~/JOffers && cd ~/JOffers && git clone https://github.com/michalszuryga/Job-offers.git
   cd Job-offers && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   ```

3. Copy two things from the old computer directly (AirDrop, USB, `scp`), never through Git:
   - the whole `CV/` folder, next to `Job-offers/` (it holds `cv.html` and `facts.yaml`);
   - `Job-offers/.streamlit/secrets.toml`. Add to it what the e-mails need (the same Gmail app
     password as in the GitHub secrets):

   ```toml
   SMTP_USER = "you@gmail.com"
   SMTP_PASSWORD = "app password"
   APP_URL = "https://michalszuryga.github.io/Job-offers/"
   ```

4. Try it on two offers. It prints a verdict for each and e-mails the strong ones with a tailored CV:

   ```bash
   .venv/bin/python -m job_finder.cli prepare --limit 2
   ```

5. Run it every 30 minutes on workdays, a few minutes after each fetch (`crontab -e`):

   ```cron
   PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
   20,50 7-22 * * 1-5 cd $HOME/JOffers/Job-offers && .venv/bin/python -m job_finder.cli prepare >> $HOME/JOffers/prepare.log 2>&1
   ```

   Add the folder `claude` is in to `PATH` if it is another one, written out in full
   (`which claude`). If `claude` says it is signed out under cron but works in a terminal, run
   `claude setup-token` and put `CLAUDE_CODE_OAUTH_TOKEN=…` at the top of the crontab.

If Claude is signed out or over its limit, you get one e-mail a day saying so; offers wait and are
judged on a later run, as long as they are at most three days old.

## How the verdict is made

Claude lists what the offer requires and names the fact that covers each item. The code then counts:
a fact id that isn't in `facts.yaml` covers nothing, so experience can't be made up. To teach it
something new about you, add a line to `CV/facts.yaml` (and to `cv.html`, if the CV should say it).
