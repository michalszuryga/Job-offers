"""What the commands print. GitHub's logs are public."""

import pytest

from job_finder import cli
from job_finder.models import Job
from job_finder.sources.web_utils import BlockedError, _looks_like_challenge_page
from job_finder.storage import JobStore


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    store = JobStore(tmp_path / "jobs.db")
    store.upsert(Job("QA Engineer", "Acme", "https://example.com/jobs/1", "test", score=70))
    store.set_status("https://example.com/jobs/1", "APPLIED")
    store.add_ats_candidate("lever", "acme", "Acme", 9, 2)
    monkeypatch.setattr(cli, "JobStore", lambda: store)
    monkeypatch.setattr(cli, "_local_database_url", lambda: None)

    def command(*args):
        monkeypatch.setattr(cli.sys, "argv", ["cli", *args])
        cli.main()
        return capsys.readouterr().out.strip()

    return command


@pytest.mark.parametrize("command, name", [("notify-weekly", "Weekly report"), ("notify-summary", "Summary"),
                                           ("notify-ats-candidates", "Companies to approve")])
@pytest.mark.parametrize("sent, said", [(True, "sent."), (False, "not sent, SMTP_USER/SMTP_PASSWORD not set.")])
def test_a_public_log_says_only_whether_the_email_went_out(run, monkeypatch, command, name, sent, said):
    monkeypatch.setattr(cli, "send_email", lambda *_: sent)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert run(command) == f"{name}: {said}"


def test_on_your_own_computer_an_email_that_cant_be_sent_is_printed(run, monkeypatch):
    monkeypatch.setattr(cli, "send_email", lambda *_: False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    out = run("notify-weekly")
    assert out.startswith("Not sent (SMTP_USER/SMTP_PASSWORD not set):\nJOffers: tydzień") and "Acme" in out


def test_a_page_that_blocks_us_is_said_in_one_line(run, monkeypatch):
    def blocked(url, *_):
        raise BlockedError(f"{url} returned an anti-bot challenge page")

    monkeypatch.setattr("job_finder.sources.web_utils.parse_offer", blocked)
    with pytest.raises(SystemExit, match="Not saved: https://firma.test/1 returned an anti-bot"):
        run("tailor-cv", "https://firma.test/1")


@pytest.mark.parametrize("html, blocked", [
    ('<head><script src="https://www.google.com/recaptcha/api.js" async></script></head><h1>QA Engineer</h1>', False),
    ('<title>Just a moment...</title><script src="https://www.google.com/recaptcha/api.js"></script>', True),
    ('<form><p>Solve the captcha to go on</p><script src="https://www.google.com/recaptcha/api.js"></script></form>', True),
    ("<h1>Access denied</h1>", True),
])
def test_the_captcha_of_an_ordinary_form_is_no_block(html, blocked):
    assert _looks_like_challenge_page(html) is blocked
