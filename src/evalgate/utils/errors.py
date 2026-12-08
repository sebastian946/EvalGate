class EvalGateError(Exception):
    """A problem the user can fix. The CLI shows its message without a traceback."""


class ConfigError(EvalGateError):
    """Missing or wrong configuration (API keys, provider, Ollama, ...)."""
