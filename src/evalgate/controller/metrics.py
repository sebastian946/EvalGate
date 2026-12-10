"""DeepEval metrics that `evalgate run` can use, and which test data each one needs."""
from dataclasses import dataclass
from typing import Callable

from deepeval.metrics import (
    AnswerRelevancyMetric,
    BaseMetric,
    ContextualPrecisionMetric,
    ContextualRecallMetric,
    ContextualRelevancyMetric,
    FaithfulnessMetric,
    GEval,
)
from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import SingleTurnParams

from .run_config import CustomMetric

# Fields of a test case: "expected_output" comes from the YAML,
# "retrieval_context" from the app's response.
EXPECTED = "expected_output"
CONTEXT = "retrieval_context"


@dataclass
class MetricSpec:
    name: str
    needs: frozenset[str]  # fields that must be present, otherwise the metric is skipped
    build: Callable[[float, DeepEvalBaseLLM], BaseMetric]


def _common(threshold: float, model: DeepEvalBaseLLM) -> dict:
    # Sync mode: EvalGate runs one measurement at a time and handles retries itself
    return {"threshold": threshold, "model": model, "async_mode": False}


BUILTIN_METRICS: dict[str, MetricSpec] = {
    spec.name: spec
    for spec in [
        MetricSpec(
            "answer_relevancy", frozenset(),
            lambda th, m: AnswerRelevancyMetric(**_common(th, m)),
        ),
        MetricSpec(
            "faithfulness", frozenset({CONTEXT}),
            lambda th, m: FaithfulnessMetric(**_common(th, m)),
        ),
        MetricSpec(
            "contextual_relevancy", frozenset({CONTEXT}),
            lambda th, m: ContextualRelevancyMetric(**_common(th, m)),
        ),
        MetricSpec(
            "contextual_precision", frozenset({CONTEXT, EXPECTED}),
            lambda th, m: ContextualPrecisionMetric(**_common(th, m)),
        ),
        MetricSpec(
            "contextual_recall", frozenset({CONTEXT, EXPECTED}),
            lambda th, m: ContextualRecallMetric(**_common(th, m)),
        ),
        MetricSpec(
            "correctness", frozenset({EXPECTED}),
            lambda th, m: GEval(
                name="Correctness",
                criteria="Determine whether the actual output is factually correct and complete "
                         "compared to the expected output.",
                evaluation_params=[
                    SingleTurnParams.INPUT,
                    SingleTurnParams.ACTUAL_OUTPUT,
                    SingleTurnParams.EXPECTED_OUTPUT,
                ],
                **_common(th, m),
            ),
        ),
    ]
}


def custom_metric_spec(custom: CustomMetric) -> MetricSpec:
    """G-Eval metric from a rubric written in the YAML."""
    params = [SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT]
    if custom.use_expected_output:
        params.append(SingleTurnParams.EXPECTED_OUTPUT)
    return MetricSpec(
        custom.name,
        frozenset({EXPECTED}) if custom.use_expected_output else frozenset(),
        lambda th, m: GEval(name=custom.name, criteria=custom.criteria, evaluation_params=params, **_common(th, m)),
    )
