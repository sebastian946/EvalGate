import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from evalgate import main as cli

runner = CliRunner()


def run(*args, **env):
    return runner.invoke(cli.app, list(args), env=env or None)


@pytest.fixture
def docs(workdir):
    folder = workdir / "docs"
    folder.mkdir()
    (folder / "politica.md").write_text("Los clientes pueden devolver el producto.", encoding="utf-8")
    return folder


@pytest.fixture
def fake_generation(monkeypatch):
    """Replace question generation with one that writes a fixed goldens.json."""
    calls = []

    def generate_question(docs, engine, provider, language):
        calls.append({"docs": docs, "engine": engine, "provider": provider, "language": language})
        Path("datasets").mkdir(exist_ok=True)
        Path("datasets/goldens.json").write_text(
            json.dumps([{"input": "¿Puedo devolverlo?", "expected_output": "Sí."}], ensure_ascii=False),
            encoding="utf-8",
        )

    monkeypatch.setattr(cli, "generate_question", generate_question)
    return calls


def test_help_lists_generate():
    result = run("--help")
    assert result.exit_code == 0
    assert "generate" in result.output


def test_generate_help_shows_options():
    result = run("generate", "--help")
    assert result.exit_code == 0
    for option in ("--docs", "--provider", "--language"):
        assert option in result.output


def test_full_flow_writes_the_yaml(docs, fake_generation):
    result = run("generate", "-d", str(docs), "-p", "ollama")

    assert result.exit_code == 0, result.output
    assert "Found 1 document(s)" in result.output
    assert fake_generation[0]["provider"].value == "ollama"
    assert "¿Puedo devolverlo?" in Path("evalgate_files/evalgate.yaml").read_text(encoding="utf-8")


def test_finds_files_in_subfolders_and_skips_ignored(docs, fake_generation):
    (docs / "sub").mkdir()
    (docs / "sub" / "a.txt").write_text("texto", encoding="utf-8")
    (docs / "node_modules").mkdir()
    (docs / "node_modules" / "b.txt").write_text("ignorar", encoding="utf-8")
    (docs / "data.csv").write_text("a,b", encoding="utf-8")

    result = run("generate", "-d", str(docs), "-p", "ollama")

    assert result.exit_code == 0, result.output
    found = sorted(p.relative_to(docs).as_posix() for p in fake_generation[0]["docs"])
    assert found == ["politica.md", "sub/a.txt"]


def test_messages_in_spanish(docs, fake_generation):
    result = run("generate", "-d", str(docs), "-p", "ollama", "-l", "es")
    assert result.exit_code == 0, result.output
    assert "Se encontraron 1 documento(s)" in result.output
    assert "Tests guardados en" in result.output


def test_provider_and_language_from_environment(docs, fake_generation):
    result = run("generate", "-d", str(docs), EVALGATE_PROVIDER="openai", EVALGATE_LANGUAGE="es")
    assert result.exit_code == 0, result.output
    assert fake_generation[0]["provider"].value == "openai"
    assert fake_generation[0]["language"].value == "es"


def test_flag_wins_over_environment(docs, fake_generation):
    result = run("generate", "-d", str(docs), "-p", "ollama", EVALGATE_PROVIDER="openai")
    assert result.exit_code == 0, result.output
    assert fake_generation[0]["provider"].value == "ollama"


def test_folder_without_documents(workdir):
    (workdir / "empty").mkdir()
    result = run("generate", "-d", str(workdir / "empty"))
    assert result.exit_code == 1
    assert "No documents found" in result.output


def test_docs_must_be_a_folder(docs):
    result = run("generate", "-d", str(docs / "politica.md"))
    assert result.exit_code == 2
    assert "is a file" in result.output


def test_docs_folder_must_exist(workdir):
    result = run("generate", "-d", str(workdir / "missing"))
    assert result.exit_code == 2
    assert "does not exist" in result.output


def test_invalid_provider(docs):
    result = run("generate", "-d", str(docs), "-p", "gemini")
    assert result.exit_code == 2


def test_missing_api_key_is_a_short_error(docs):
    result = run("generate", "-d", str(docs), "-p", "anthropic")
    assert result.exit_code == 1
    assert "ANTHROPIC_API_KEY" in result.output
    assert "Traceback" not in result.output


def test_empty_document_is_a_short_error(workdir):
    folder = workdir / "empty_doc"
    folder.mkdir()
    (folder / "empty.txt").write_text("", encoding="utf-8")

    result = run("generate", "-d", str(folder), "-l", "es")

    assert result.exit_code == 1
    assert "no tienen texto" in result.output
    assert not isinstance(result.exception, ValueError)
