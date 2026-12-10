"""Call the user's LLM app with one question and read its answer."""
import time
from dataclasses import dataclass

import httpx

from .run_config import AppConfig


class AppCallError(Exception):
    """The app couldn't be reached or returned something unusable."""


@dataclass
class AppResponse:
    output: str
    retrieval_context: list[str] | None = None


def _get_path(data, path: str):
    """Read a nested field: _get_path({"a": {"b": 1}}, "a.b") == 1. Missing -> None."""
    for key in path.split("."):
        if not isinstance(data, dict) or key not in data:
            return None
        data = data[key]
    return data


def _to_context(value) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        # Accept plain strings or objects like {"text": "..."} / {"content": "..."}
        chunks = []
        for item in value:
            if isinstance(item, dict):
                item = item.get("text") or item.get("content") or item.get("page_content") or str(item)
            chunks.append(str(item))
        return chunks or None
    return [str(value)]


def call_app(
    app: AppConfig,
    question: str,
    retries: int = 2,
    backoff_seconds: float = 1.0,
    client: httpx.Client | None = None,
) -> AppResponse:
    """
    Send `question` to the app and return its answer.
    Network errors, timeouts and 5xx responses are retried; 4xx and bad JSON are not.
    """
    owns_client = client is None
    client = client or httpx.Client(timeout=app.timeout_seconds)
    last_error = ""
    try:
        for attempt in range(retries + 1):
            if attempt:
                time.sleep(backoff_seconds * attempt)
            try:
                response = client.request(
                    app.method,
                    app.endpoint,
                    json={app.input_field: question},
                    headers=app.headers,
                )
            except httpx.HTTPError as error:
                last_error = f"{type(error).__name__}: {error}"
                continue
            if response.status_code >= 500:
                last_error = f"HTTP {response.status_code}"
                continue
            if response.status_code >= 400:
                raise AppCallError(f"HTTP {response.status_code}: {response.text[:200]}")
            try:
                data = response.json()
            except ValueError:
                raise AppCallError(f"response is not JSON: {response.text[:200]}") from None
            output = _get_path(data, app.output_field)
            if output is None:
                raise AppCallError(f"field '{app.output_field}' not found in response")
            context = _get_path(data, app.context_field) if app.context_field else None
            return AppResponse(output=str(output), retrieval_context=_to_context(context))
        raise AppCallError(last_error)
    finally:
        if owns_client:
            client.close()
