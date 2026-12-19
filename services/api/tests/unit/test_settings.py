import pytest

from app.core.settings import Settings, current_model_processing_notice_version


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
        model_provider="openai-compatible",
        model_api_key="provider-token-for-test-only",
        model_name="test-model",
    )

    settings.validate_for_startup()


def test_production_rejects_a_whitespace_only_session_secret() -> None:
    settings = Settings(environment="production", session_secret=" " * 40)

    with pytest.raises(ValueError, match="SESSION_SECRET"):
        settings.validate_for_startup()


def test_production_requires_an_explicit_live_model_provider() -> None:
    settings = Settings(
        environment="production",
        session_secret="safe-production-session-secret-32chars",
    )

    with pytest.raises(ValueError, match="MODEL_PROVIDER"):
        settings.validate_for_startup()


def test_external_model_provider_requires_key_and_model_in_production() -> None:
    settings = Settings(
        environment="production",
        session_secret="safe-production-session-secret-32chars",
        model_provider="openai-compatible",
        model_name="test-model",
    )

    with pytest.raises(ValueError, match="MODEL_API_KEY") as error:
        settings.validate_for_startup()

    assert "provider-token" not in str(error.value)


def test_model_endpoint_requires_https_except_for_localhost() -> None:
    remote_http = Settings(
        model_provider="openai-compatible",
        model_base_url="http://model.example/v1",
        model_api_key="dev-token",
        model_name="test-model",
    )
    local_http = Settings(
        model_provider="openai-compatible",
        model_base_url="http://localhost:11434/v1",
        model_api_key="local-token",
        model_name="local-model",
    )

    with pytest.raises(ValueError, match="HTTPS"):
        remote_http.validate_for_startup()
    local_http.validate_for_startup()


def test_model_proxy_url_is_optional_and_rejects_insecure_or_credentialed_urls() -> None:
    original = Settings(
        model_provider="openai-compatible",
        model_base_url="https://provider.example/v1",
        model_api_key="dev-token",
        model_name="test-model",
        model_proxy_url="http://127.0.0.1:7897",
    )
    original.validate_for_startup()

    for value in ("socks5://127.0.0.1:7897", "http://user:pass@127.0.0.1:7897", "ftp://127.0.0.1:7897"):
        with pytest.raises(ValueError, match="MODEL_PROXY_URL"):
            Settings(
                model_provider="openai-compatible",
                model_base_url="https://provider.example/v1",
                model_api_key="dev-token",
                model_name="test-model",
                model_proxy_url=value,
            ).validate_for_startup()


def test_model_processing_notice_version_tracks_displayed_recipient_and_model_target() -> None:
    original = Settings(
        model_provider="openai-compatible",
        model_base_url="https://provider.example/v1",
        model_name="exam-model-v1",
        model_provider_label="校方配置的模型服务",
    )
    original_version = current_model_processing_notice_version(original)

    assert current_model_processing_notice_version(original) == original_version
    assert current_model_processing_notice_version(
        original.model_copy(update={"model_provider_label": "新服务商"})
    ) != original_version
    assert current_model_processing_notice_version(
        original.model_copy(update={"model_base_url": "https://other.example/v1"})
    ) != original_version
    assert current_model_processing_notice_version(
        original.model_copy(update={"model_name": "exam-model-v2"})
    ) != original_version
