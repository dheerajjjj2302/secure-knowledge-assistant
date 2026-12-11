"""Authentication errors (framework-agnostic)."""


class AuthenticationError(Exception):
    """Raised when an API key is missing, unknown, or revoked."""

    def __init__(self, message: str = "Invalid or revoked API key") -> None:
        super().__init__(message)