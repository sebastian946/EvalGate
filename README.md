# EvalGate

**A quality gate for LLM apps.** EvalGate turns your documents into a test set, asks your app every question, scores the answers with an LLM judge, and fails the build when quality drops below your thresholds.

```text
docs/ ──evalgate generate──► evalgate.yaml ──evalgate run──► your app ──► LLM judge ──► score table + exit code
```

- **Two commands:** `generate` writes the test set, `run` scores your app against it.
- **Any judge:** Anthropic (Claude), OpenAI or a local model with Ollama. With Ollama, nothing leaves your machine.
- **Built for CI:** exit code `1` when a metric is under its threshold, a JSON report, and judge errors kept apart from real failures.
- **English and Spanish:** messages and generated questions in either language. `auto` mode writes each document's questions in that document's own language.

Built on [DeepEval](https://github.com/confident-ai/deepeval). Status: early stage (see [Roadmap](#roadmap)).

## Contents

- [Install](#install)
- [Configure the judge](#configure-the-judge)
- [Quick start](#quick-start)
- [Commands](#commands)
- [The evalgate.yaml file](#the-evalgateyaml-file)
- [Metrics](#metrics)
- [Results and exit codes](#results-and-exit-codes)
- [Use it in CI](#use-it-in-ci)
- [Development](#development)
- [Project structure](#project-structure)
- [Roadmap](#roadmap)

## Install

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/sebastian946/EvalGate.git
cd EvalGate
uv sync
uv run evalgate --help
```

## Configure the judge

EvalGate needs an LLM to write questions (`generate`) and to score answers (`run`). Copy the template and fill in the section of the provider you use:

```bash
cp .env.example .env
```

| Provider | Required | Optional |
|---|---|---|
| `anthropic` (default) | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL_NAME` (default `claude-opus-5-5`) |
| `openai` | `OPENAI_API_KEY` | `OPENAI_MODEL_NAME` (empty = DeepEval's default) |
| `ollama` | `OLLAMA_MODEL_NAME` (run `ollama pull <model>` first) | `OLLAMA_BASE_URL` (default `http://localhost:11434`) |

Choose the provider with `--provider` / `-p` on each command, or set `EVALGATE_PROVIDER` in `.env`. `.env` is found from the current folder upwards and is ignored by git.

If something is missing, EvalGate tells you what to do, for example `OLLAMA_MODEL_NAME is not set...` or `The Ollama model 'llama3.1' isn't downloaded. Download it with: ollama pull llama3.1`.

## Quick start

Try the whole flow locally with the sample documents and a small demo app. No API key is needed if you use Ollama.

```bash
# 1. Generate questions from the sample documents (writes evalgate_files/evalgate.yaml)
cd playground
uv run evalgate generate -d docs -p ollama

# 2. In another terminal, from the repo root, start the demo app (answers from playground/docs on port 8000)
uv run python playground/demo_app.py

# 3. Score the demo app
cd playground
uv run evalgate run -p ollama -r reports/run.json
```

Start the demo app with `--bad` to make it give wrong answers and watch the gate fail.

## Commands

### `evalgate generate`

Reads your documents and writes test questions with expected answers.

```bash
uv run evalgate generate -d ./docs
uv run evalgate generate -d ./docs -p ollama -l es
```

| Option | Default | Description |
|---|---|---|
| `-d`, `--docs` | `.` | Folder with the documents. Searched recursively for `.pdf`, `.txt`, `.docx` and `.md`. Skips `.git`, `.venv`, `node_modules` and `__pycache__`. |
| `-p`, `--provider` | `anthropic` | `anthropic`, `openai` or `ollama`. Env: `EVALGATE_PROVIDER`. |
| `-l`, `--language` | `auto` | `en`, `es` or `auto`. `auto` = messages in English, questions in each document's language. Env: `EVALGATE_LANGUAGE`. |
| `-e`, `--engine` | `deepeval` | Question generator. Only `deepeval` for now. |

It writes two files, relative to the folder you run it from:

- `datasets/goldens.json`: the raw generated questions, answers and contexts.
- `evalgate_files/evalgate.yaml`: the test set used by `run`. New questions are added, existing ones are kept, and values you edited by hand are preserved.

### `evalgate run`

Sends every test question to your app, scores the answers, and compares the scores with the thresholds.

```bash
uv run evalgate run
uv run evalgate run -c path/to/evalgate.yaml -p openai --retries 3 -r report.json
```

| Option | Default | Description |
|---|---|---|
| `-c`, `--config` | `evalgate_files/evalgate.yaml` | YAML file with the app, thresholds and tests. |
| `-p`, `--provider` | `anthropic` | Judge provider. Env: `EVALGATE_PROVIDER`. |
| `-l`, `--language` | `auto` | Language of the messages and tables (`auto` = English). Env: `EVALGATE_LANGUAGE`. |
| `--retries` | `2` | Retries when the app or the judge fails (0-10). |
| `-r`, `--report` | none | Also save the full results as JSON. |

Every command accepts `-h` / `--help`.

## The evalgate.yaml file

`generate` writes a draft; review it, delete bad questions and add your own. It lives in your repo, so every change goes through review.

```yaml
app:
  endpoint: https://my-app.com/api/ask      # EvalGate POSTs each question here
  headers:
    Authorization: "Bearer ${MY_APP_TOKEN}" # ${VAR} is read from the environment
  input_field: input                        # request field with the question  (default: input)
  output_field: output                      # response field with the answer   (default: output)
  context_field: retrieval_context          # response field with retrieved chunks (optional)
  timeout_seconds: 60
thresholds:                                 # metric: minimum average score (0-1)
  answer_relevancy: 0.7
  faithfulness: 0.8
custom_metrics:                             # optional G-Eval rubrics in plain words
  - name: tone
    criteria: "The answer is polite and professional."
    threshold: 0.7
    use_expected_output: false
tests:
  - input: "What is the refund policy?"
    expected_output: "Refunds within 30 days with receipt."   # optional
  - input: "Can I pay with PSE?"
```

**What EvalGate sends to your app and expects back.** With the defaults above:

```http
POST https://my-app.com/api/ask
{"input": "What is the refund policy?"}
```

```json
{"output": "You can get a refund within 30 days.", "retrieval_context": ["Refunds are accepted within 30 days..."]}
```

Field names can be nested with dots, for example `output_field: data.answer`. `retrieval_context` can be a list of strings or of objects with `text`, `content` or `page_content`.

## Metrics

Put a metric under `thresholds` to use it. A metric needs certain data; if a test doesn't have it, the metric is `skipped` for that test.

| Metric | What it checks | Needs `expected_output` | Needs the app's retrieved context |
|---|---|---|---|
| `answer_relevancy` | The answer addresses the question. | | |
| `faithfulness` | The answer is supported by the retrieved context (no made-up facts). | | ✓ |
| `contextual_relevancy` | The retrieved context is relevant to the question. | | ✓ |
| `contextual_precision` | Relevant chunks are ranked above irrelevant ones. | ✓ | ✓ |
| `contextual_recall` | The retrieved context contains what the expected answer needs. | ✓ | ✓ |
| `correctness` | The answer matches the expected answer (G-Eval). | ✓ | |
| `custom_metrics` | Your own rubric (G-Eval). | only with `use_expected_output: true` | |

## Results and exit codes

`run` prints a score table, a table of the tests that failed or errored with the judge's reason, and the judge's usage:

```text
Scores
┌──────────────────┬───────┬───────────┬────────┬────────────────────┐
│ Metric           │ Score │ Threshold │ Status │ Tests              │
├──────────────────┼───────┼───────────┼────────┼────────────────────┤
│ faithfulness     │  1.00 │      0.80 │ passed │ 2 passed           │
│ answer_relevancy │  0.75 │      0.70 │ passed │ 1 passed, 1 failed │
└──────────────────┴───────┴───────────┴────────┴────────────────────┘
Judge: 14 call(s), $0.0000, tokens: not reported by this provider. Time: 48.2s
PASSED: every metric is at or above its threshold.
```

Each test gets a status per metric:

| Status | Meaning |
|---|---|
| `passed` / `failed` | The judge scored it at/above or below the threshold. |
| `skipped` | The test lacks data the metric needs. |
| `errored` | The app or the judge kept failing after the retries (timeout, invalid JSON, HTTP 5xx). It says nothing about quality, so it is **not** counted as `failed`. |

A metric passes when the **average** of its scored tests reaches the threshold. The command then exits with:

| Exit code | Meaning |
|---|---|
| `0` | Every metric passed. |
| `1` | At least one metric is below its threshold. |
| `2` | Wrong usage or configuration: bad option, invalid `evalgate.yaml`, missing API key, Ollama not running. |
| `3` | Nothing failed, but some results errored or a metric could not run at all. |

Judge cost includes retries. Token counts are reported for Anthropic and OpenAI; Ollama runs locally, costs $0 and reports no tokens.

### Failure handling

| What fails | What EvalGate does |
|---|---|
| App unreachable, timeout or HTTP 5xx | Retries, then marks that test's metrics `errored`. |
| App returns HTTP 4xx, non-JSON or no answer field | No retry (it won't fix itself); `errored` with the reason. |
| Judge times out or returns invalid JSON | Retries with a new metric instance, then `errored`. |
| Missing API key, Ollama off, model not pulled | Stops before starting, with a one-line fix. |
| Empty or unreadable document | Stops with a short message naming the file. |

## Use it in CI

A pull-request job that blocks the merge when quality drops. Your app must be reachable from the runner, for example a staging URL or a service started in an earlier step.

```yaml
# .github/workflows/evalgate.yml in your app's repo
name: EvalGate
on: pull_request
jobs:
  quality-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v6
      - name: Score the app
        run: uvx --from git+https://github.com/sebastian946/EvalGate evalgate run -c evalgate.yaml -r evalgate-report.json
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          MY_APP_TOKEN: ${{ secrets.MY_APP_TOKEN }}
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: evalgate-report
          path: evalgate-report.json
```

A ready-made GitHub Action that comments the table on the PR is on the [roadmap](#roadmap).

## Development

```bash
uv sync                                    # install, including dev tools
uv run pytest                              # all tests (no real LLM calls, no API keys)
uv run pytest tests/test_run_eval.py       # one file
uv run pytest tests/test_cli.py::test_run_below_threshold_exits_1   # one test
uv run ruff check .                        # lint
uv run ruff check . --fix                  # lint and fix what it can
uv run pre-commit install                  # run ruff + pytest before each commit
uv build                                   # build wheel and sdist into dist/
```

Test YAML generation without any LLM, using the sample `goldens.json`:

```bash
cd playground
uv run --project .. python -c "from evalgate.controller.generate_file_yml import put_tests_in_yaml_file as f; f()"
```

CI (`.github/workflows/ci.yml`) runs on every pull request and push to `main`: ruff, the tests on Ubuntu **and** Windows (accented text breaks on Windows when files aren't read as UTF-8), then a build and a smoke test of the installed wheel.

## Project structure

```text
src/evalgate/
  main.py                      CLI: generate and run commands
  controller/
    load_documents.py          read pdf/txt/docx/md, detect language, split into chunks
    generate_question.py       DeepEval Synthesizer, one call per language
    generate_file_yml.py       merge generated questions into evalgate.yaml
    run_config.py              load and validate evalgate.yaml
    app_client.py              call the app over HTTP, with retries
    metrics.py                 available metrics and the data each one needs
    run_eval.py                scoring loop, retries, statuses, cost tracking
    report.py                  tables and JSON report
  utils/
    config.py                  build the judge model for each provider
    i18n.py                    English/Spanish messages and language detection
    errors.py                  errors shown to the user without a traceback
tests/                         pytest suite
playground/                    sample docs, sample test set and demo_app.py
```

## Roadmap

- [x] `generate`: test sets from documents, multi-provider, English/Spanish
- [x] `run`: DeepEval metrics, thresholds, exit codes, retries, cost tracking
- [ ] Ragas metrics
- [ ] GitHub Action that comments the score table on the PR, published on the Marketplace
- [ ] Azure DevOps pipeline task
- [ ] Hosted dashboard: score trend per branch, cost per run, failed cases
