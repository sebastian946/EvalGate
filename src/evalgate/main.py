from enum import Enum
from pathlib import Path
from typing import Annotated

import typer
from dotenv import find_dotenv, load_dotenv

# Load .env before importing DeepEval. Searches from the current folder upwards,
# so it also works when running from a subfolder (e.g. playground/).
load_dotenv(find_dotenv(usecwd=True))

from .controller.generate_file_yml import put_tests_in_yaml_file
from .controller.generate_question import generate_question
from .utils.config import Provider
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
