import pytest as _pytest


@_pytest.fixture(autouse=True)
def _no_real_devin_cli(monkeypatch):
    """Never launch the locally installed Devin CLI from the test suite."""
    import os

    if os.environ.get("ALLOW_DEVIN_CLI_IN_TESTS") != "1":
        monkeypatch.setenv("DEVIN_BACKEND", "off")
