import io
import json
import urllib.error

import pytest
from deepeval.models import AnthropicModel, OllamaModel, OpenAIModel

from evalgate.utils import config
from evalgate.utils.config import Provider, build_model
from evalgate.utils.errors import ConfigError
from evalgate.utils.i18n import Language, set_language


def fake_ollama(monkeypatch, models=None, reachable=True):
    """Replace the HTTP call to Ollama's /api/tags."""
    def urlopen(url, timeout):
        if not reachable:
            raise urllib.error.URLError("connection refused")
        body = json.dumps({"models": [{"name": name} for name in models or []]})
        return io.BytesIO(body.encode())
    monkeypatch.setattr(config.urllib.request, "urlopen", urlopen)


class TestAnthropic:
    def test_needs_an_api_key(self):
        with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
            build_model(Provider.anthropic)

    def test_blank_api_key_counts_as_missing(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
        with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
            build_model(Provider.anthropic)

    def test_default_model(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        model = build_model(Provider.anthropic)
        assert isinstance(model, AnthropicModel)
        assert model.name == config.DEFAULT_ANTHROPIC_MODEL

    def test_model_from_environment(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        monkeypatch.setenv("ANTHROPIC_MODEL_NAME", "claude-sonnet-5-5")
        assert build_model(Provider.anthropic).name == "claude-sonnet-5-5"


class TestOpenAI:
    def test_needs_an_api_key(self):
        with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
            build_model(Provider.openai)

    def test_with_api_key(self, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        assert isinstance(build_model(Provider.openai), OpenAIModel)


class TestOllama:
    def test_needs_a_model_name(self):
        with pytest.raises(ConfigError, match="OLLAMA_MODEL_NAME"):
            build_model(Provider.ollama)

    def test_server_not_running(self, monkeypatch):
        monkeypatch.setenv("OLLAMA_MODEL_NAME", "llama3.2")
        fake_ollama(monkeypatch, reachable=False)
        with pytest.raises(ConfigError, match="ollama serve"):
            build_model(Provider.ollama)

    def test_model_not_downloaded(self, monkeypatch):
        monkeypatch.setenv("OLLAMA_MODEL_NAME", "llama3.2")
        fake_ollama(monkeypatch, models=["qwen3:4b"])
        with pytest.raises(ConfigError, match="ollama pull llama3.2"):
            build_model(Provider.ollama)

    @pytest.mark.parametrize("installed", ["llama3.2", "llama3.2:latest"])
    def test_model_downloaded(self, monkeypatch, installed):
        monkeypatch.setenv("OLLAMA_MODEL_NAME", "llama3.2")
        fake_ollama(monkeypatch, models=[installed])
        model = build_model(Provider.ollama)
        assert isinstance(model, OllamaModel)
        assert model.base_url == config.DEFAULT_OLLAMA_BASE_URL

    def test_custom_base_url(self, monkeypatch):
        monkeypatch.setenv("OLLAMA_MODEL_NAME", "llama3.2")
        monkeypatch.setenv("OLLAMA_BASE_URL", "http://otro-pc:11434/")
        fake_ollama(monkeypatch, models=["llama3.2"])
        assert build_model(Provider.ollama).base_url == "http://otro-pc:11434"


def test_error_messages_in_spanish():
    set_language(Language.es)
    with pytest.raises(ConfigError, match="no está configurada"):
        build_model(Provider.openai)
