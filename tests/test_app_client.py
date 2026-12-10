import json

import httpx
import pytest

from evalgate.controller.app_client import AppCallError, call_app
from evalgate.controller.run_config import AppConfig


def client_returning(*responses):
    """httpx client whose requests get `responses` in order (an Exception is raised instead)."""
    sent = []
    queue = list(responses)

    def handler(request):
        sent.append(request)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    return httpx.Client(transport=httpx.MockTransport(handler)), sent


APP = AppConfig(endpoint="http://app.test/ask")


def ask(app=APP, *responses, retries=2):
    client, sent = client_returning(*responses)
    return call_app(app, "¿Pregunta?", retries=retries, backoff_seconds=0, client=client), sent


def test_sends_the_question_and_reads_the_answer():
    response, sent = ask(APP, httpx.Response(200, json={"output": "Sí", "retrieval_context": ["a", "b"]}))

    assert response.output == "Sí"
    assert response.retrieval_context == ["a", "b"]
    assert sent[0].method == "POST"
    assert json.loads(sent[0].content) == {"input": "¿Pregunta?"}


def test_custom_fields_nested_paths_and_headers():
    app = AppConfig(
        endpoint="http://app.test/ask",
        headers={"Authorization": "Bearer t"},
        input_field="question",
        output_field="data.answer",
        context_field="data.sources",
    )
    body = {"data": {"answer": "42", "sources": [{"text": "chunk 1"}, {"content": "chunk 2"}]}}
    response, sent = ask(app, httpx.Response(200, json=body))

    assert json.loads(sent[0].content) == {"question": "¿Pregunta?"}
    assert sent[0].headers["Authorization"] == "Bearer t"
    assert response.output == "42"
    assert response.retrieval_context == ["chunk 1", "chunk 2"]


def test_context_is_optional():
    response, _ = ask(APP, httpx.Response(200, json={"output": "ok"}))
    assert response.retrieval_context is None


def test_retries_network_errors_and_5xx():
    response, sent = ask(
        APP,
        httpx.ConnectError("refused"),
        httpx.Response(503),
        httpx.Response(200, json={"output": "ok"}),
    )
    assert response.output == "ok"
    assert len(sent) == 3


def test_gives_up_after_the_retries():
    with pytest.raises(AppCallError, match="HTTP 500"):
        ask(APP, httpx.Response(500), httpx.Response(500), retries=1)


def test_4xx_is_not_retried():
    with pytest.raises(AppCallError, match="HTTP 401"):
        ask(APP, httpx.Response(401, text="bad token"))


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(200, text="<html>"), "not JSON"),
        (httpx.Response(200, json={"answer": "x"}), "'output' not found"),
    ],
)
def test_unusable_responses(response, message):
    with pytest.raises(AppCallError, match=message):
        ask(APP, response)
