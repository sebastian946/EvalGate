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


# ---------- evalgate run ----------

RUN_YAML = """
app:
  endpoint: http://app.test/ask
thresholds:
  answer_relevancy: 0.7
tests:
  - input: "¿Puedo devolverlo?"
  - input: "Is it open on Sundays?"
"""


@pytest.fixture
def run_setup(workdir, monkeypatch):
    """A config file, a fake judge, a fake app and a fake metric that returns scripted scores."""
    from evalgate.controller import metrics, run_eval
    from evalgate.controller.app_client import AppResponse
    from evalgate.controller.metrics import MetricSpec

    config = workdir / "evalgate.yaml"
    config.write_text(RUN_YAML, encoding="utf-8")
    scores = []

    class Judge:
        def generate(self, *a, **k):
            return "{}", 0.0

        async def a_generate(self, *a, **k):
            return "{}", 0.0

    class Metric:
        score = None
        reason = "because"

        def measure(self, test_case, _show_indicator=True):
            self.score = scores.pop(0)

    monkeypatch.setattr(cli, "build_model", lambda provider: Judge())
    monkeypatch.setattr(run_eval, "call_app", lambda app, q, r, b: AppResponse(output="answer"))
    monkeypatch.setitem(
        metrics.BUILTIN_METRICS,
        "answer_relevancy",
        MetricSpec("answer_relevancy", frozenset(), lambda th, m: Metric()),
    )
    return config, scores


def test_run_passes_with_exit_code_0(run_setup):
    config, scores = run_setup
    scores += [0.9, 0.8]
    result = run("run", "-c", str(config), "-p", "ollama")
    assert result.exit_code == 0, result.output
    assert "answer_relevancy" in result.output
    assert "PASSED" in result.output


def test_run_below_threshold_exits_1(run_setup):
    config, scores = run_setup
    scores += [0.2, 0.3]
    result = run("run", "-c", str(config), "-p", "ollama")
    assert result.exit_code == 1, result.output
    assert "FAILED" in result.output


def test_run_saves_json_report(run_setup, workdir):
    config, scores = run_setup
    scores += [0.9, 0.2]
    result = run("run", "-c", str(config), "-p", "ollama", "-r", "out/report.json")

    report = json.loads((workdir / "out" / "report.json").read_text(encoding="utf-8"))
    assert result.exit_code == 1, result.output  # mean 0.55 is under 0.7
    assert report["metrics"][0]["name"] == "answer_relevancy"
    assert report["tests"][0]["input"] == "¿Puedo devolverlo?"
    assert report["tests"][1]["metrics"]["answer_relevancy"]["status"] == "failed"


def test_run_messages_in_spanish(run_setup):
    config, scores = run_setup
    scores += [0.9, 0.9]
    result = run("run", "-c", str(config), "-p", "ollama", "-l", "es")
    assert "APROBADO" in result.output
    assert "Puntajes" in result.output


def test_run_without_config_file(workdir):
    result = run("run", "-c", str(workdir / "missing.yaml"), "-p", "ollama")
    assert result.exit_code == 2
    assert "evalgate generate" in result.output


def test_run_without_judge_configuration(workdir):
    (workdir / "evalgate.yaml").write_text(RUN_YAML, encoding="utf-8")
    result = run("run", "-c", str(workdir / "evalgate.yaml"), "-p", "anthropic")
    assert result.exit_code == 2
    assert "ANTHROPIC_API_KEY" in result.output
