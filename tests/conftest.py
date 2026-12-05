import pytest as _pytest


@_pytest.fixture(autouse=True)
def _no_real_devin_cli(monkeypatch):
    """Never launch the locally installed Devin CLI from the test suite."""
    import os

    if os.environ.get("ALLOW_DEVIN_CLI_IN_TESTS") != "1":
        monkeypatch.setenv("DEVIN_BACKEND", "off")


@_pytest.fixture(autouse=True)
def _no_real_email_provider(monkeypatch):
    """Tests never talk to Resend: blank the key that .env may have loaded (a test can set its own)."""
    monkeypatch.setenv("RESEND_API_KEY", "")
    monkeypatch.setenv("EMAIL_FROM", "")


@_pytest.fixture(autouse=True)
def _no_progress_pings_or_prewarm(monkeypatch):
    """Background niceties are off in tests unless a test turns them on."""
    monkeypatch.setenv("DEVIN_PROGRESS_SECONDS", "0")
    monkeypatch.setenv("PREWARM_DISABLED", "1")


@_pytest.fixture(autouse=True)
def _email_guards_off_in_tests(monkeypatch):
    """The quota guards in .env (pause, cap) must not change test behaviour; tests set them when they test them."""
    monkeypatch.setenv("EMAIL_PAUSED", "0")
    monkeypatch.setenv("EMAIL_MAX_PER_DAY", "1000")


@_pytest.fixture(autouse=True)
def _strict_approvals_by_default_in_tests(monkeypatch):
    """Most tests describe the review-first policy (ADVICE_REVIEW=1, APPROVALS=strict). The lighter default
    policy has its own tests, which switch these off."""
    monkeypatch.setenv("ADVICE_REVIEW", "1")
    monkeypatch.setenv("APPROVALS", "strict")
