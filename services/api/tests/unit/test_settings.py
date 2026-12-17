import pytest

from app.core.settings import Settings


def test_production_rejects_weak_session_secret_without_echoing_it() -> None:
    secret = "do-not-leak-this-secret"
    settings = Settings(environment="production", session_secret=secret)

    with pytest.raises(ValueError) as error:
        settings.validate_for_startup()

    assert "SESSION_SECRET" in str(error.value)
    assert secret not in str(error.value)


def test_production_accepts_a_long_session_secret() -> None:
    settings = Settings(
        environment="production",
        session_secret="safe-production-session-secret-32chars",
    )

    settings.validate_for_startup()


def test_production_rejects_a_whitespace_only_session_secret() -> None:
    settings = Settings(environment="production", session_secret=" " * 40)

    with pytest.raises(ValueError, match="SESSION_SECRET"):
        settings.validate_for_startup()
