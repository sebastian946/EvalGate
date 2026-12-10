"""Show the result of `evalgate run` as tables, and save it as JSON."""
import json
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from ..utils.i18n import t
from .run_eval import RunResult, Status

STATUS_STYLE = {
    Status.passed: "green",
    Status.failed: "red",
    Status.errored: "yellow",
    Status.skipped: "dim",
}


def _status(status: Status) -> str:
    return f"[{STATUS_STYLE[status]}]{t('status_' + status.value)}[/]"


def _score(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def _short(text: str | None, size: int = 70) -> str:
    text = (text or "").replace("\n", " ").strip()
    text = text if len(text) <= size else text[: size - 1] + "…"
    return escape(text)  # app or judge text may contain [brackets] that Rich would read as markup


def _counts(counts: dict[Status, int]) -> str:
    """Only the non-zero counts, e.g. "2 passed, 1 errored"."""
    return ", ".join(
        f"[{STATUS_STYLE[status]}]{count} {t('status_' + status.value)}[/]"
        for status, count in counts.items()
        if count
    )


def print_report(result: RunResult, console: Console) -> None:
    table = Table(title=t("table_title"), title_justify="left")
    # Never cut metric names, even in narrow terminals: the other columns shrink instead
    longest_name = max((len(s.name) for s in result.summaries), default=0)
    table.add_column(t("col_metric"), no_wrap=True, min_width=longest_name)
    table.add_column(t("col_score"), justify="right")
    table.add_column(t("col_threshold"), justify="right")
    table.add_column(t("col_status"))
    table.add_column(t("col_tests"))
    for summary in result.summaries:
        table.add_row(
            summary.name,
            _score(summary.score),
            _score(summary.threshold),
            _status(summary.status),
            _counts(summary.counts),
        )
    console.print(table)

    # Tests that need attention: failed or errored
    problems = Table(title=t("problems_title"), title_justify="left", show_lines=True)
    problems.add_column("#", justify="right")
    problems.add_column(t("col_question"))
    problems.add_column(t("col_metric"))
    problems.add_column(t("col_status"))
    problems.add_column(t("col_score"), justify="right")
    problems.add_column(t("col_detail"))
    for number, test in enumerate(result.tests, start=1):
        for name, metric in test.metrics.items():
            if metric.status in (Status.failed, Status.errored):
                problems.add_row(
                    str(number),
                    _short(test.test.input, 50),
                    name,
                    _status(metric.status),
                    _score(metric.score),
                    _short(metric.error or metric.reason, 90),
                )
    if problems.row_count:
        console.print(problems)

    usage = result.usage
    tokens = (
        t("tokens_value", input=f"{usage.input_tokens:,}", output=f"{usage.output_tokens:,}")
        if usage.tokens_known
        else t("tokens_unknown")
    )
    console.print(t(
        "usage_line",
        calls=usage.calls,
        cost=f"{usage.cost:.4f}",
        tokens=tokens,
        seconds=f"{result.duration_seconds:.1f}",
    ))
    console.print(t("verdict_" + {0: "passed", 1: "failed", 3: "incomplete"}[result.exit_code]))


def result_to_dict(result: RunResult) -> dict:
    return {
        "exit_code": result.exit_code,
        "metrics": [
            {
                "name": s.name,
                "score": s.score,
                "threshold": s.threshold,
                "status": s.status.value,
                "counts": {status.value: count for status, count in s.counts.items()},
            }
            for s in result.summaries
        ],
        "tests": [
            {
                "input": r.test.input,
                "expected_output": r.test.expected_output,
                "output": r.output,
                "retrieval_context": r.retrieval_context,
                "app_error": r.app_error,
                "metrics": {
                    name: {
                        "status": m.status.value,
                        "score": m.score,
                        "reason": m.reason,
                        "error": m.error,
                        "attempts": m.attempts,
                    }
                    for name, m in r.metrics.items()
                },
            }
            for r in result.tests
        ],
        "usage": {
            "cost_usd": round(result.usage.cost, 6),
            "judge_calls": result.usage.calls,
            "input_tokens": result.usage.input_tokens if result.usage.tokens_known else None,
            "output_tokens": result.usage.output_tokens if result.usage.tokens_known else None,
        },
        "duration_seconds": round(result.duration_seconds, 2),
    }


def save_report(result: RunResult, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result_to_dict(result), ensure_ascii=False, indent=2), encoding="utf-8")
