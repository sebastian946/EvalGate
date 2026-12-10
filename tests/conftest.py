import os

# Must be set before DeepEval is imported: no telemetry and no .env autoload in tests
os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "1"
os.environ["DEEPEVAL_DISABLE_DOTENV"] = "1"

import pytest
import typer.rich_utils

from evalgate.utils import i18n

# Variables read by EvalGate. Cleared in every test so a developer's real .env can't leak in.
EVALGATE_VARS = [
    "EVALGATE_PROVIDER",
    "EVALGATE_LANGUAGE",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL_NAME",
    "OPENAI_API_KEY",
    "OPENAI_MODEL_NAME",
    "OLLAMA_MODEL_NAME",
    "OLLAMA_BASE_URL",
]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in EVALGATE_VARS:
        monkeypatch.delenv(name, raising=False)
    # Messages in English unless a test changes it
    i18n.set_language(i18n.Language.en)
    yield
    i18n.set_language(i18n.Language.en)


@pytest.fixture(autouse=True)
def plain_cli_output(monkeypatch):
    """
    Make CLI output plain text, the same on every machine.

    Typer turns on colors when GITHUB_ACTIONS is set, and the ANSI codes split words like
    "--docs". It also wraps messages at 80 columns, splitting long ones. Typer reads its
    environment variables at import time (possibly before this file runs), so the values
    are patched directly.
    """
    monkeypatch.setattr(typer.rich_utils, "FORCE_TERMINAL", False)
    monkeypatch.setattr(typer.rich_utils, "COLOR_SYSTEM", None)
    monkeypatch.setattr(typer.rich_utils, "MAX_WIDTH", 300)
    # Rich consoles created by EvalGate itself read these when they are created
    for name in ("FORCE_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "200")


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """Run the test inside an empty temporary folder (outputs use relative paths)."""
    monkeypatch.chdir(tmp_path)
    return tmp_path
