"""
LLM provider configuration.

The provider is chosen with `--provider` or EVALGATE_PROVIDER in .env.
Each provider reads its own variables from the environment (see .env.example).
"""
import json
import os
import urllib.error
import urllib.request
from enum import Enum

from deepeval.models import AnthropicModel, DeepEvalBaseLLM, OllamaModel, OpenAIModel

from .errors import ConfigError
from .i18n import t

DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"


class Provider(str, Enum):
    anthropic = "anthropic"
    openai = "openai"
    ollama = "ollama"


def _env(name: str) -> str | None:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else None


def _require(name: str, provider: Provider) -> str:
    value = _env(name)
    if not value:
        raise ConfigError(t("missing_variable", name=name, provider=provider.value))
    return value


def _check_ollama(base_url: str, model: str) -> None:
    """Fail early with a clear message if Ollama isn't running or the model isn't downloaded."""
    try:
        with urllib.request.urlopen(f"{base_url}/api/tags", timeout=5) as response:
            installed = [m["name"] for m in json.load(response).get("models", [])]
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ConfigError(t("ollama_unreachable", url=base_url)) from None
    # "llama3.1" matches "llama3.1:latest"
    if not any(name == model or name.split(":")[0] == model for name in installed):
        raise ConfigError(t("ollama_model_missing", model=model))


def build_model(provider: Provider) -> DeepEvalBaseLLM:
    """Create the DeepEval model for the chosen provider."""
    if provider == Provider.anthropic:
        _require("ANTHROPIC_API_KEY", provider)
        return AnthropicModel(model=_env("ANTHROPIC_MODEL_NAME") or DEFAULT_ANTHROPIC_MODEL)

    if provider == Provider.openai:
        _require("OPENAI_API_KEY", provider)
        # Without OPENAI_MODEL_NAME, DeepEval uses its own default model
        return OpenAIModel(model=_env("OPENAI_MODEL_NAME"))

    if provider == Provider.ollama:
        model = _require("OLLAMA_MODEL_NAME", provider)
        base_url = (_env("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).rstrip("/")
        _check_ollama(base_url, model)
        return OllamaModel(model=model, base_url=base_url)

    raise ConfigError(f"Unknown provider: {provider}")
