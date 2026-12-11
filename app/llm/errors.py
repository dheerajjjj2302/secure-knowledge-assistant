"""LLM provider errors."""


class LLMError(Exception):
    """Base LLM failure (no secret details in message)."""


class LLMConfigurationError(LLMError):
    """Missing or invalid LLM configuration."""


class LLMProviderError(LLMError):
    """Remote provider call failed."""


class LLMOutputError(LLMError):
    """Model output was malformed or failed validation."""