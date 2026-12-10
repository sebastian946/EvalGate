import pytest
from deepeval.models.utils import EvaluationCost

from evalgate.controller import run_eval
from evalgate.controller.app_client import AppCallError, AppResponse
from evalgate.controller.metrics import CONTEXT, EXPECTED, MetricSpec
from evalgate.controller.run_config import AppConfig, RunConfig, TestCase
from evalgate.controller.run_eval import (
    EXIT_FAILED,
    EXIT_INCOMPLETE,
    EXIT_PASSED,
    Status,
    run_evaluation,
)


class FakeJudge:
    """Stands in for a DeepEval model. Each generate call costs $0.01 and 10/5 tokens."""

    def __init__(self, report_tokens=True):
        self.report_tokens = report_tokens

    def generate(self, prompt, schema=None):
        cost = EvaluationCost(0.01, 10, 5) if self.report_tokens else 0
        return "{}", cost

    async def a_generate(self, prompt, schema=None):
        return self.generate(prompt, schema)


class FakeMetric:
    """Calls the judge once, then returns the next scripted outcome (a score or an exception)."""

    def __init__(self, outcomes, model):
        self.outcomes = outcomes
        self.model = model
        self.score = None
        self.reason = None

    def measure(self, test_case, _show_indicator=True):
        self.model.generate("prompt")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        self.score = outcome
        self.reason = f"reason {outcome}"
        return outcome


def spec(name, outcomes, needs=frozenset()):
    outcomes = list(outcomes)
    return MetricSpec(name, frozenset(needs), lambda threshold, model: FakeMetric(outcomes, model))


def config(tests, thresholds):
    return RunConfig(app=AppConfig(endpoint="http://app.test"), thresholds=thresholds, tests=tests)


@pytest.fixture
def metrics(monkeypatch):
    """Register fake metrics: metrics({"name": spec}) replaces the real ones."""
    def register(specs: dict):
        monkeypatch.setattr(run_eval, "BUILTIN_METRICS", specs)
    return register


def app_answering(output="answer", context=("chunk",)):
    def ask(app, question):
        return AppResponse(output=output, retrieval_context=list(context) if context else None)
    return ask


TWO_TESTS = [TestCase("q1", "e1"), TestCase("q2", "e2")]


def run(cfg, judge=None, ask_app=None, retries=2):
    return run_evaluation(
        cfg, judge or FakeJudge(), retries=retries, backoff_seconds=0, ask_app=ask_app or app_answering()
    )


def test_all_metrics_pass(metrics):
    metrics({"relevancy": spec("relevancy", [0.9, 0.7])})
    result = run(config(TWO_TESTS, {"relevancy": 0.7}))

    summary = result.summaries[0]
    assert summary.status == Status.passed
    assert summary.score == pytest.approx(0.8)
    assert summary.counts[Status.passed] == 2
    assert result.exit_code == EXIT_PASSED


def test_mean_below_threshold_fails_with_exit_code_1(metrics):
    metrics({"relevancy": spec("relevancy", [0.9, 0.3])})
    result = run(config(TWO_TESTS, {"relevancy": 0.7}))

    assert result.summaries[0].status == Status.failed
    assert [t.metrics["relevancy"].status for t in result.tests] == [Status.passed, Status.failed]
    assert result.exit_code == EXIT_FAILED


def test_judge_error_is_retried_then_passes(metrics):
    metrics({"relevancy": spec("relevancy", [ValueError("invalid JSON"), 0.8, 0.8])})
    result = run(config(TWO_TESTS, {"relevancy": 0.7}))

    first = result.tests[0].metrics["relevancy"]
    assert first.status == Status.passed
    assert first.attempts == 2
    assert result.exit_code == EXIT_PASSED


def test_judge_keeps_failing_marks_errored_not_failed(metrics):
    outcomes = [TimeoutError("judge timeout")] * 3 + [0.9]
    metrics({"relevancy": spec("relevancy", outcomes)})
    result = run(config(TWO_TESTS, {"relevancy": 0.7}), retries=2)

    errored = result.tests[0].metrics["relevancy"]
    assert errored.status == Status.errored
    assert errored.attempts == 3
    assert "TimeoutError" in errored.error
    # The other test still counts; the mean ignores the errored one
    assert result.summaries[0].status == Status.passed
    assert result.summaries[0].counts[Status.errored] == 1
    assert result.exit_code == EXIT_INCOMPLETE


def test_failure_wins_over_errors(metrics):
    metrics({
        "good": spec("good", [RuntimeError("x")] * 3 + [0.9]),
        "bad": spec("bad", [0.1, 0.1]),
    })
    result = run(config(TWO_TESTS, {"good": 0.5, "bad": 0.5}))
    assert result.exit_code == EXIT_FAILED


def test_metric_is_skipped_when_data_is_missing(metrics):
    metrics({
        "faithfulness": spec("faithfulness", [0.9, 0.9], needs={CONTEXT}),
        "correctness": spec("correctness", [0.9], needs={EXPECTED}),
    })
    tests = [TestCase("q1", "e1"), TestCase("q2", None)]
    result = run(config(tests, {"faithfulness": 0.5, "correctness": 0.5}), ask_app=app_answering(context=None))

    assert result.tests[0].metrics["faithfulness"].status == Status.skipped
    assert "retrieval_context" in result.tests[0].metrics["faithfulness"].error
    assert result.tests[1].metrics["correctness"].status == Status.skipped
    assert result.summaries[0].status == Status.skipped  # never ran: the gate can't pass on it
    assert result.exit_code == EXIT_INCOMPLETE


def test_app_error_marks_every_metric_errored(metrics):
    metrics({"relevancy": spec("relevancy", [0.9])})

    def ask(app, question):
        if question == "q1":
            raise AppCallError("HTTP 500")
        return AppResponse(output="ok")

    result = run(config(TWO_TESTS, {"relevancy": 0.7}), ask_app=ask)

    assert result.tests[0].app_error == "HTTP 500"
    assert result.tests[0].metrics["relevancy"].status == Status.errored
    assert result.tests[1].metrics["relevancy"].status == Status.passed
    assert result.exit_code == EXIT_INCOMPLETE


def test_cost_and_tokens_include_retries(metrics):
    metrics({"relevancy": spec("relevancy", [ValueError("bad json"), 0.9, 0.9])})
    result = run(config(TWO_TESTS, {"relevancy": 0.7}))

    # 3 measurements (one retry) -> 3 judge calls
    assert result.usage.calls == 3
    assert result.usage.cost == pytest.approx(0.03)
    assert (result.usage.input_tokens, result.usage.output_tokens) == (30, 15)
    assert result.usage.tokens_known


def test_tokens_unknown_for_providers_that_do_not_report_them(metrics):
    metrics({"relevancy": spec("relevancy", [0.9, 0.9])})
    result = run(config(TWO_TESTS, {"relevancy": 0.7}), judge=FakeJudge(report_tokens=False))
    assert result.usage.cost == 0
    assert not result.usage.tokens_known


def test_custom_metrics_run_too(metrics):
    metrics({})
    cfg = config(TWO_TESTS, {})
    from evalgate.controller.run_config import CustomMetric

    cfg.custom_metrics = [CustomMetric(name="tone", criteria="Polite.", threshold=0.5)]
    built = []

    def fake_custom_spec(custom):
        built.append(custom.name)
        return spec(custom.name, [0.9, 0.9])

    run_eval.custom_metric_spec, original = fake_custom_spec, run_eval.custom_metric_spec
    try:
        result = run(cfg)
    finally:
        run_eval.custom_metric_spec = original
    assert built == ["tone"]
    assert result.summaries[0].name == "tone"
    assert result.exit_code == EXIT_PASSED
