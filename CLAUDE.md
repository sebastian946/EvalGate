# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

EvalGate is an early-stage Python CLI (Typer) that gates LLM apps on quality with [DeepEval](https://github.com/confident-ai/deepeval). Two commands: `generate` writes test questions from documents into a YAML file; `run` sends each question to the user's app over HTTP, scores the answers with an LLM judge, and exits non-zero when a metric is under its threshold. Works in English and Spanish.

## Tooling & commands

- Python 3.13, dependencies managed with **uv** (`uv.lock` is committed; CI runs `uv sync --locked`, so update the lock with `uv add`/`uv remove`). Dev tools (`pytest`, `ruff`, `pre-commit`) are in the `dev` group.
- Run the CLI (console script `evalgate = "evalgate.main:app"`, installed editable via hatchling):
  - `uv run evalgate generate -d <docs_dir> [-p anthropic|openai|ollama] [-l auto|en|es]`
  - `uv run evalgate run [-c evalgate_files/evalgate.yaml] [-p ...] [--retries 2] [-r report.json]`
- Try `run` locally without a real app: `uv run python playground/demo_app.py` (stdlib HTTP server on :8000 answering from `playground/docs`; `--bad` gives wrong answers), then `cd playground && uv run evalgate run -p ollama`.
- Tests: `uv run pytest`; single test: `uv run pytest tests/test_cli.py::test_full_flow_writes_the_yaml`. Tests never call a real LLM (DeepEval's `Synthesizer` and `build_model` are monkeypatched).
- Lint: `uv run ruff check .` (config in `pyproject.toml`). Pre-commit hooks (ruff + pytest): `uv run pre-commit install`.
- CI: `.github/workflows/ci.yml` runs ruff, pytest on Ubuntu **and Windows** (encoding bugs only show on Windows), then `uv build` and a smoke test of the built wheel.
- `playground/` holds sample docs and a fake `datasets/goldens.json` for manual testing. To test YAML generation without an LLM, run from `playground/`:
  `uv run --project .. python -c "from evalgate.controller.generate_file_yml import put_tests_in_yaml_file as f; f()"`

## Configuration

- Provider: `anthropic` (default), `openai` or `ollama`, via `--provider/-p` or `EVALGATE_PROVIDER`. Language via `--language/-l` or `EVALGATE_LANGUAGE`. Per-provider variables are documented in `.env.example` (copy to `.env`).
- `main.py` loads `.env` with `find_dotenv(usecwd=True)` **before** importing DeepEval (hence the ruff E402 ignore), so it is found from subfolders too.
- `utils/config.py` `build_model()` builds the DeepEval model per provider. For Ollama it checks the server is up and the model is pulled before starting.

## Architecture

Flow of `evalgate generate`:
1. `main.py` walks `--docs` recursively (sorted), keeping `.pdf .txt .docx .md` and skipping `.git`, `.venv`, `node_modules`, `__pycache__`.
2. `controller/load_documents.py` reads each file (pypdf / docx2txt / UTF-8 text), detects its language, and splits it into ~1500-char chunks (`Context` objects).
3. `controller/generate_question.py` groups contexts by target language and, per group, sets a DeepEval `StylingConfig` telling the LLM which language to write in, then calls `generate_goldens_from_contexts`. Each call replaces `synthesizer.synthetic_goldens`, so all goldens are put back before `save_as(..., file_name="goldens")` → `./datasets/goldens.json`. Do **not** switch to `generate_goldens_from_docs`: it needs an embeddings model and Anthropic has none.
4. `controller/generate_file_yml.py` merges the goldens into `./evalgate_files/evalgate.yaml` (ruamel.yaml), skipping inputs already present.

Flow of `evalgate run` (`controller/`):
1. `run_config.py` loads and validates the YAML (`app`, `thresholds`, optional `custom_metrics` G-Eval rubrics, `tests`); `${VAR}` in `app` values is read from the environment. Invalid config raises `EvalGateError`.
2. `app_client.py` POSTs `{input_field: question}` to the app and reads `output_field` / `context_field` (dot paths allowed). Network errors and 5xx are retried; 4xx and non-JSON are not.
3. `run_eval.py` builds a fresh DeepEval metric per measurement (`metrics.py` registry: name → required fields → builder, all `async_mode=False`) and retries judge errors. Per test and metric the status is `passed`/`failed` (vs threshold), `skipped` (missing `expected_output` or retrieved context) or `errored` (app or judge kept failing). Each metric's gate uses the mean of scored tests. Exit codes: 0 pass, 1 a metric failed, 2 usage/config error (Typer usage errors and `EvalGateError` before the run), 3 nothing failed but something errored or a metric never ran.
4. Judge cost and tokens: `track_usage` wraps the model's `generate`/`a_generate`; DeepEval's returned cost is an `EvaluationCost` carrying token counts for Anthropic/OpenAI (Ollama reports none).
5. `report.py` prints Rich tables (scores + failed/errored tests) and optionally writes a JSON report.

Both output paths of `generate` are relative to the **current working directory**, not to `--docs`. Read/write files with `encoding="utf-8"`: on Windows the default encoding corrupts accented text.

Errors and languages:
- `utils/errors.py`: raise `EvalGateError` (or its subclass `ConfigError`) for problems the user can fix; `main.py` catches it and prints a short red message instead of a traceback.
- `utils/i18n.py`: every user-facing message goes through `t("key", ...)` and needs both `en` and `es` entries in `MESSAGES` (a test checks this). `--language auto` = messages in English, questions in each document's detected language (`detect_language`, a stop-word heuristic).

The app defines an `@app.callback()` so Typer keeps subcommands explicit (`evalgate generate ...`); without it a single-command app collapses and the command name would be rejected.
