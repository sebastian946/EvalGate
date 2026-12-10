"""
Load and validate evalgate.yaml for `evalgate run`.

Example:

    app:
      endpoint: http://localhost:8000/ask
      headers:
        Authorization: "Bearer ${MY_APP_TOKEN}"   # ${VAR} is read from the environment
      input_field: input                # JSON field that receives the question
      output_field: output              # JSON field with the answer (dots for nested: data.answer)
      context_field: retrieval_context  # optional: list of chunks the app retrieved
      timeout_seconds: 60
    thresholds:
      answer_relevancy: 0.7
      faithfulness: 0.8
    custom_metrics:                     # optional G-Eval rubrics
      - name: tone
        criteria: "The answer is polite and professional."
        threshold: 0.7
    tests:
      - input: "What is the refund policy?"
        expected_output: "Refunds within 30 days."   # optional
"""
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from ..utils.errors import EvalGateError
from ..utils.i18n import t

# Old name used by earlier versions of `evalgate generate`
METRIC_ALIASES = {"answer_relevance": "answer_relevancy"}


@dataclass
class AppConfig:
    endpoint: str
    method: str = "POST"
    headers: dict[str, str] = field(default_factory=dict)
    input_field: str = "input"
    output_field: str = "output"
    context_field: str | None = "retrieval_context"
    timeout_seconds: float = 60


@dataclass
class CustomMetric:
    name: str
    criteria: str
    threshold: float
    use_expected_output: bool = False


@dataclass
class TestCase:
    __test__ = False  # not a pytest test class, despite the name

    input: str
    expected_output: str | None = None


@dataclass
class RunConfig:
    app: AppConfig
    thresholds: dict[str, float]
    tests: list[TestCase]
    custom_metrics: list[CustomMetric] = field(default_factory=list)


def _expand_env(value: str) -> str:
    """Replace ${VAR} with the environment variable VAR."""
    def replace(match: re.Match) -> str:
        name = match.group(1)
        if name not in os.environ:
            raise EvalGateError(t("config_missing_env", name=name))
        return os.environ[name]
    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", replace, value)


def _threshold(value, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise EvalGateError(t("config_bad_threshold", where=where, value=value))
    return float(value)


def load_run_config(path: Path, known_metrics: set[str]) -> RunConfig:
    if not path.exists():
        raise EvalGateError(t("config_not_found", path=path))
    try:
        data = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except YAMLError as error:
        raise EvalGateError(t("config_invalid_yaml", path=path, error=error)) from None
    if not isinstance(data, dict):
        raise EvalGateError(t("config_invalid_yaml", path=path, error="not a mapping"))

    # app
    app_data = data.get("app")
    if not isinstance(app_data, dict) or not app_data.get("endpoint"):
        raise EvalGateError(t("config_missing_field", field="app.endpoint"))
    app = AppConfig(
        endpoint=_expand_env(str(app_data["endpoint"])),
        method=str(app_data.get("method", "POST")).upper(),
        headers={str(k): _expand_env(str(v)) for k, v in (app_data.get("headers") or {}).items()},
        input_field=str(app_data.get("input_field", "input")),
        output_field=str(app_data.get("output_field", "output")),
        context_field=app_data.get("context_field", "retrieval_context") or None,
        timeout_seconds=float(app_data.get("timeout_seconds", 60)),
    )

    # thresholds
    thresholds: dict[str, float] = {}
    for name, value in (data.get("thresholds") or {}).items():
        metric = METRIC_ALIASES.get(name, name)
        if metric not in known_metrics:
            raise EvalGateError(
                t("config_unknown_metric", name=name, known=", ".join(sorted(known_metrics)))
            )
        thresholds[metric] = _threshold(value, f"thresholds.{name}")

    # custom G-Eval metrics
    custom: list[CustomMetric] = []
    for i, item in enumerate(data.get("custom_metrics") or []):
        where = f"custom_metrics[{i}]"
        if not isinstance(item, dict) or not item.get("name") or not item.get("criteria"):
            raise EvalGateError(t("config_missing_field", field=f"{where}.name / {where}.criteria"))
        custom.append(CustomMetric(
            name=str(item["name"]),
            criteria=str(item["criteria"]),
            threshold=_threshold(item.get("threshold", 0.5), f"{where}.threshold"),
            use_expected_output=bool(item.get("use_expected_output", False)),
        ))

    if not thresholds and not custom:
        raise EvalGateError(t("config_no_metrics"))

    # tests
    tests: list[TestCase] = []
    for i, item in enumerate(data.get("tests") or []):
        if not isinstance(item, dict) or not str(item.get("input") or "").strip():
            raise EvalGateError(t("config_missing_field", field=f"tests[{i}].input"))
        expected = item.get("expected_output")
        tests.append(TestCase(
            input=str(item["input"]),
            expected_output=str(expected) if expected not in (None, "") else None,
        ))
    if not tests:
        raise EvalGateError(t("config_no_tests"))

    return RunConfig(app=app, thresholds=thresholds, tests=tests, custom_metrics=custom)
