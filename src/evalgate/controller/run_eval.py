"""
`evalgate run`: ask the app every test question, score the answers with DeepEval, apply thresholds.

Statuses, per test and metric:
- passed / failed: the judge scored it, above / below the threshold.
- skipped: the test lacks data the metric needs (e.g. no expected_output, or the app returned no context).
- errored: the app or the judge kept failing after the retries (timeout, invalid JSON...).
  Errored is not failed: it says nothing about quality, only that the run is incomplete.
"""
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable

from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import LLMTestCase

from .app_client import AppCallError, AppResponse, call_app
from .metrics import BUILTIN_METRICS, CONTEXT, EXPECTED, MetricSpec, custom_metric_spec
from .run_config import AppConfig, RunConfig, TestCase

EXIT_PASSED = 0
EXIT_FAILED = 1  # a metric is under its threshold
EXIT_INCOMPLETE = 3  # nothing failed, but some results errored or a metric could never run


class Status(str, Enum):
    passed = "passed"
    failed = "failed"
    skipped = "skipped"
    errored = "errored"


@dataclass
class MetricResult:
    status: Status
    score: float | None = None
    reason: str | None = None
    error: str | None = None
    attempts: int = 0


@dataclass
class TestResult:
    test: TestCase
    output: str | None = None
    retrieval_context: list[str] | None = None
    app_error: str | None = None
    metrics: dict[str, MetricResult] = field(default_factory=dict)


@dataclass
class MetricSummary:
    name: str
    threshold: float
    status: Status
    score: float | None  # mean of the scored tests
    counts: dict[Status, int]


@dataclass
class Usage:
    """Judge usage. Tokens are only known for providers that report them (Anthropic, OpenAI)."""
    cost: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    tokens_known: bool = False

    def add(self, cost) -> None:
        self.calls += 1
        self.cost += float(cost or 0)
        if hasattr(cost, "input_tokens"):
            self.tokens_known = True
            self.input_tokens += cost.input_tokens or 0
            self.output_tokens += cost.output_tokens or 0


@dataclass
class RunResult:
    tests: list[TestResult]
    summaries: list[MetricSummary]
    usage: Usage
    duration_seconds: float

    @property
    def exit_code(self) -> int:
        statuses = {s.status for s in self.summaries}
        if Status.failed in statuses:
            return EXIT_FAILED
        any_errored = any(
            r.status == Status.errored for test in self.tests for r in test.metrics.values()
        )
        if any_errored or Status.skipped in statuses or Status.errored in statuses:
            return EXIT_INCOMPLETE
        return EXIT_PASSED


def track_usage(model: DeepEvalBaseLLM, usage: Usage) -> None:
    """
    Wrap the judge's generate methods to add up cost and tokens of every call, retries included.
    DeepEval returns (output, cost); for Anthropic and OpenAI the cost also carries token counts.
    """
    original_generate = model.generate
    original_a_generate = model.a_generate

    def generate(*args, **kwargs):
        output, cost = original_generate(*args, **kwargs)
        usage.add(cost)
        return output, cost

    async def a_generate(*args, **kwargs):
        output, cost = await original_a_generate(*args, **kwargs)
        usage.add(cost)
        return output, cost

    model.generate = generate
    model.a_generate = a_generate


def metric_specs(config: RunConfig) -> list[tuple[MetricSpec, float]]:
    specs = [(BUILTIN_METRICS[name], threshold) for name, threshold in config.thresholds.items()]
    specs += [(custom_metric_spec(c), c.threshold) for c in config.custom_metrics]
    return specs


def _missing_fields(spec: MetricSpec, test: TestCase, response: AppResponse) -> list[str]:
    available = set()
    if test.expected_output:
        available.add(EXPECTED)
    if response.retrieval_context:
        available.add(CONTEXT)
    return sorted(spec.needs - available)


def measure_with_retries(
    spec: MetricSpec,
    threshold: float,
    model: DeepEvalBaseLLM,
    test_case: LLMTestCase,
    retries: int,
    backoff_seconds: float,
) -> MetricResult:
    """Score one test with one metric. Any judge error (timeout, invalid JSON...) is retried."""
    last_error = ""
    for attempt in range(retries + 1):
        if attempt:
            time.sleep(backoff_seconds * attempt)
        metric = spec.build(threshold, model)  # fresh instance: metrics keep state between calls
        try:
            metric.measure(test_case, _show_indicator=False)
        except Exception as error:  # noqa: BLE001 - the judge can fail in many ways
            last_error = f"{type(error).__name__}: {error}"
            continue
        if metric.score is None:
            last_error = "the judge returned no score"
            continue
        score = float(metric.score)
        return MetricResult(
            status=Status.passed if score >= threshold else Status.failed,
            score=score,
            reason=getattr(metric, "reason", None),
            attempts=attempt + 1,
        )
    return MetricResult(status=Status.errored, error=last_error, attempts=retries + 1)


def summarize(name: str, threshold: float, results: list[MetricResult]) -> MetricSummary:
    counts = {status: sum(r.status == status for r in results) for status in Status}
    scores = [r.score for r in results if r.score is not None]
    if not scores:
        status = Status.errored if counts[Status.errored] else Status.skipped
        return MetricSummary(name, threshold, status, None, counts)
    mean = sum(scores) / len(scores)
    return MetricSummary(name, threshold, Status.passed if mean >= threshold else Status.failed, mean, counts)


def run_evaluation(
    config: RunConfig,
    model: DeepEvalBaseLLM,
    retries: int = 2,
    backoff_seconds: float = 1.0,
    ask_app: Callable[[AppConfig, str], AppResponse] | None = None,
    on_test_done: Callable[[int, int, TestResult], None] | None = None,
) -> RunResult:
    started = time.monotonic()
    usage = Usage()
    track_usage(model, usage)
    ask_app = ask_app or (lambda app, question: call_app(app, question, retries, backoff_seconds))
    specs = metric_specs(config)
    results: list[TestResult] = []

    for index, test in enumerate(config.tests, start=1):
        result = TestResult(test=test)
        try:
            response = ask_app(config.app, test.input)
        except AppCallError as error:
            result.app_error = str(error)
            for spec, _ in specs:
                result.metrics[spec.name] = MetricResult(status=Status.errored, error=f"app: {error}")
        else:
            result.output = response.output
            result.retrieval_context = response.retrieval_context
            test_case = LLMTestCase(
                input=test.input,
                actual_output=response.output,
                expected_output=test.expected_output,
                retrieval_context=response.retrieval_context,
            )
            for spec, threshold in specs:
                missing = _missing_fields(spec, test, response)
                if missing:
                    result.metrics[spec.name] = MetricResult(
                        status=Status.skipped, error="missing: " + ", ".join(missing)
                    )
                else:
                    result.metrics[spec.name] = measure_with_retries(
                        spec, threshold, model, test_case, retries, backoff_seconds
                    )
        results.append(result)
        if on_test_done:
            on_test_done(index, len(config.tests), result)

    summaries = [
        summarize(spec.name, threshold, [r.metrics[spec.name] for r in results])
        for spec, threshold in specs
    ]
    return RunResult(results, summaries, usage, time.monotonic() - started)
