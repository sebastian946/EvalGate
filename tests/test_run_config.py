import pytest

from evalgate.controller.run_config import load_run_config
from evalgate.utils.errors import EvalGateError

KNOWN = {"answer_relevancy", "faithfulness", "correctness"}


def write(tmp_path, text):
    path = tmp_path / "evalgate.yaml"
    path.write_text(text, encoding="utf-8")
    return path


VALID = """
app:
  endpoint: http://localhost:8000/ask
thresholds:
  answer_relevancy: 0.7
tests:
  - input: "¿Cuál es la política de devolución?"
    expected_output: "30 días."
  - input: "Is the store open on Sundays?"
"""


def test_valid_config_with_defaults(tmp_path):
    config = load_run_config(write(tmp_path, VALID), KNOWN)

    assert config.app.endpoint == "http://localhost:8000/ask"
    assert config.app.method == "POST"
    assert config.app.input_field == "input"
    assert config.app.output_field == "output"
    assert config.app.context_field == "retrieval_context"
    assert config.thresholds == {"answer_relevancy": 0.7}
    assert config.tests[0].input == "¿Cuál es la política de devolución?"
    assert config.tests[0].expected_output == "30 días."
    assert config.tests[1].expected_output is None


def test_old_metric_name_is_accepted(tmp_path):
    text = VALID.replace("answer_relevancy: 0.7", "answer_relevance: 0.7")
    assert load_run_config(write(tmp_path, text), KNOWN).thresholds == {"answer_relevancy": 0.7}


def test_env_variables_in_endpoint_and_headers(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_HOST", "my-app.com")
    monkeypatch.setenv("APP_TOKEN", "secret")
    text = VALID.replace(
        "endpoint: http://localhost:8000/ask",
        'endpoint: https://${APP_HOST}/ask\n  headers:\n    Authorization: "Bearer ${APP_TOKEN}"',
    )
    app = load_run_config(write(tmp_path, text), KNOWN).app
    assert app.endpoint == "https://my-app.com/ask"
    assert app.headers == {"Authorization": "Bearer secret"}


def test_missing_env_variable(tmp_path):
    text = VALID.replace("http://localhost:8000/ask", "https://${NOT_SET_ANYWHERE}/ask")
    with pytest.raises(EvalGateError, match="NOT_SET_ANYWHERE"):
        load_run_config(write(tmp_path, text), KNOWN)


def test_custom_metrics(tmp_path):
    text = VALID + """
custom_metrics:
  - name: tone
    criteria: "Polite and professional."
    threshold: 0.6
"""
    custom = load_run_config(write(tmp_path, text), KNOWN).custom_metrics
    assert [(c.name, c.criteria, c.threshold, c.use_expected_output) for c in custom] == [
        ("tone", "Polite and professional.", 0.6, False)
    ]


def test_only_custom_metrics_is_enough(tmp_path):
    text = VALID.replace("thresholds:\n  answer_relevancy: 0.7\n", "") + """
custom_metrics:
  - name: tone
    criteria: "Polite."
"""
    config = load_run_config(write(tmp_path, text), KNOWN)
    assert config.thresholds == {}
    assert config.custom_metrics[0].threshold == 0.5


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("endpoint: http://localhost:8000/ask", "other: 1"), "app.endpoint"),
        (("answer_relevancy: 0.7", "bleu: 0.7"), "Unknown metric 'bleu'"),
        (("answer_relevancy: 0.7", "answer_relevancy: 1.5"), "between 0 and 1"),
        (("answer_relevancy: 0.7", "answer_relevancy: high"), "between 0 and 1"),
        (('  - input: "Is the store open on Sundays?"', '  - expected_output: "x"'), r"tests\[1\].input"),
    ],
)
def test_invalid_values(tmp_path, change, message):
    with pytest.raises(EvalGateError, match=message):
        load_run_config(write(tmp_path, VALID.replace(*change)), KNOWN)


def test_no_metrics(tmp_path):
    text = VALID.replace("thresholds:\n  answer_relevancy: 0.7\n", "")
    with pytest.raises(EvalGateError, match="no metrics"):
        load_run_config(write(tmp_path, text), KNOWN)


def test_no_tests(tmp_path):
    text = VALID.split("tests:")[0] + "tests: []\n"
    with pytest.raises(EvalGateError, match="no tests"):
        load_run_config(write(tmp_path, text), KNOWN)


def test_file_not_found(tmp_path):
    with pytest.raises(EvalGateError, match="evalgate generate"):
        load_run_config(tmp_path / "missing.yaml", KNOWN)


def test_invalid_yaml(tmp_path):
    with pytest.raises(EvalGateError, match="not valid YAML"):
        load_run_config(write(tmp_path, "app: [unclosed"), KNOWN)
