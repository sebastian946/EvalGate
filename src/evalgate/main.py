from enum import Enum
from pathlib import Path
from typing import Annotated

import typer
from dotenv import find_dotenv, load_dotenv
from rich.console import Console

# Load .env before importing DeepEval. Searches from the current folder upwards,
# so it also works when running from a subfolder (e.g. playground/).
load_dotenv(find_dotenv(usecwd=True))

from .controller.generate_file_yml import put_tests_in_yaml_file
from .controller.generate_question import generate_question
from .controller.metrics import BUILTIN_METRICS
from .controller.report import print_report, save_report
from .controller.run_config import load_run_config
from .controller.run_eval import run_evaluation
from .utils.config import Provider, build_model
from .utils.errors import EvalGateError
from .utils.i18n import Language, set_language, t

app = typer.Typer(help="EvalGate: A tool for evaluating LLM outputs and generating reports.",
                  no_args_is_help=True,
                  context_settings={"help_option_names": ["-h", "--help"]})

# Extensions supported by the DeepEval document loader
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".docx", ".md"}
IGNORED_PARTS = {".git", ".venv", "__pycache__", "node_modules"}


class Engine(str, Enum):
    deepeval = "deepeval"


@app.callback()
def main():
    """
    EvalGate: A tool for evaluating LLM outputs and generating reports.
    """
    # Having a callback keeps subcommands explicit: `evalgate generate ...`


@app.command("generate")
def get_document(
    docs: Annotated[
        Path,
        typer.Option(
            "--docs",
            "-d",
            exists=True, # Verify the path exists
            file_okay=False, # Disallow files: it must be a directory
            dir_okay=True, # Allow directories
            readable=True, # Check if the path is readable
            resolve_path=True, # Resolve the path to an absolute path
            help="Path to the directory containing the context of the LLM outputs for evaluation. This directory should contain the necessary files for generating the report."
        )
    ] = Path("."),
    engine: Annotated[
        Engine,
        typer.Option(
            "--engine",
            "-e",
            case_sensitive=False,
            help="Engine used to generate the questions.",
        )
    ] = Engine.deepeval,
    provider: Annotated[
        Provider,
        typer.Option(
            "--provider",
            "-p",
            envvar="EVALGATE_PROVIDER",  # default can be set in .env
            case_sensitive=False,
            help="LLM provider that writes the questions. Can also be set with EVALGATE_PROVIDER in .env.",
        )
    ] = Provider.anthropic,
    language: Annotated[
        Language,
        typer.Option(
            "--language",
            "-l",
            envvar="EVALGATE_LANGUAGE",  # default can be set in .env
            case_sensitive=False,
            help="Language of the messages and of the generated questions: en, es, or auto "
                 "(messages in English, questions in each document's language).",
        )
    ] = Language.auto,
):
    """
    Generate test cases from the documents and write them to evalgate_files/evalgate.yaml.
    """
    set_language(language)
    typer.echo(t("searching", path=docs))

    finds: list[Path] = []

    for path in sorted(docs.rglob("*")):
        if not path.is_file():
            continue
        if any(part in IGNORED_PARTS for part in path.relative_to(docs).parts):
            continue
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        finds.append(path)

    if not finds:
        typer.echo(t("no_documents"))
        typer.echo(t("supported_extensions", extensions=", ".join(sorted(SUPPORTED_EXTENSIONS))))
        raise typer.Exit(code=1)

    typer.echo(t("found_documents", count=len(finds)))
    for path in finds:
        typer.echo(f"  - {path.relative_to(docs)}")

    typer.echo(t("generating", engine=engine.value, provider=provider.value))
    try:
        generate_question(finds, engine.value, provider, language)
    except EvalGateError as error:
        typer.secho(t("error", error=error), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from None
    yaml_path = put_tests_in_yaml_file()
    typer.echo(t("tests_written", path=yaml_path))


@app.command("run")
def run(
    config: Annotated[
        Path,
        typer.Option(
            "--config",
            "-c",
            dir_okay=False,
            help="YAML file with the app endpoint, thresholds and tests.",
        )
    ] = Path("evalgate_files/evalgate.yaml"),
    provider: Annotated[
        Provider,
        typer.Option(
            "--provider",
            "-p",
            envvar="EVALGATE_PROVIDER",
            case_sensitive=False,
            help="LLM provider used as the judge that scores the answers.",
        )
    ] = Provider.anthropic,
    language: Annotated[
        Language,
        typer.Option(
            "--language",
            "-l",
            envvar="EVALGATE_LANGUAGE",
            case_sensitive=False,
            help="Language of the messages: en, es, or auto (English).",
        )
    ] = Language.auto,
    retries: Annotated[
        int,
        typer.Option(
            "--retries",
            min=0,
            max=10,
            help="Retries when the app or the judge fails (timeout, invalid JSON...). "
                 "After them the test is marked 'errored', not 'failed'.",
        )
    ] = 2,
    report: Annotated[
        Path | None,
        typer.Option(
            "--report",
            "-r",
            dir_okay=False,
            help="Also save the full results as JSON to this file.",
        )
    ] = None,
):
    """
    Ask the app every test question, score the answers with DeepEval and compare them with the thresholds.

    Exit code: 0 = every metric passed, 1 = a metric is under its threshold,
    2 = wrong usage or configuration, 3 = nothing failed but some results errored or a metric could not run.
    """
    set_language(language)
    console = Console(highlight=False)
    if not console.is_terminal:
        # CI logs and pipes default to 80 columns, which cuts metric names in the tables
        console.width = max(console.width, 160)
    try:
        run_config = load_run_config(config, set(BUILTIN_METRICS))
        judge = build_model(provider)
    except EvalGateError as error:
        # 2, like Typer's usage errors: a broken setup must not look like a quality failure (1)
        typer.secho(t("error", error=error), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from None

    metric_count = len(run_config.thresholds) + len(run_config.custom_metrics)
    typer.echo(t(
        "run_start",
        tests=len(run_config.tests),
        endpoint=run_config.app.endpoint,
        metrics=metric_count,
        provider=provider.value,
    ))

    def progress(index: int, total: int, result) -> None:
        question = result.test.input.replace("\n", " ")
        typer.echo(t("run_progress", index=index, total=total, question=question[:80]))

    result = run_evaluation(run_config, judge, retries=retries, on_test_done=progress)
    print_report(result, console)
    if report:
        save_report(result, report)
        typer.echo(t("report_saved", path=report))
    raise typer.Exit(code=result.exit_code)
