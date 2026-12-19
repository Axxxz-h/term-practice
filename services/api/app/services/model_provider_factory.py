from app.core.settings import Settings
from app.services.model_provider import FakeModelProvider, ModelProvider, UnavailableModelProvider
from app.services.openai_compatible_provider import OpenAICompatibleModelProvider


def create_model_provider(settings: Settings) -> ModelProvider:
    if settings.model_provider == "fake":
        return FakeModelProvider()
    if settings.model_provider == "unavailable":
        return UnavailableModelProvider()
    if settings.model_provider == "openai-compatible":
        if not settings.model_api_key.strip() or not settings.model_name.strip():
            raise ValueError("MODEL_API_KEY and MODEL_NAME are required for the model provider")
        return OpenAICompatibleModelProvider(
            base_url=settings.model_base_url,
            api_key=settings.model_api_key,
            model=settings.model_name,
            timeout_seconds=settings.model_timeout_seconds,
            connect_timeout_seconds=settings.model_connect_timeout_seconds,
            proxy_url=settings.model_proxy_url,
        )
    raise ValueError("Unsupported MODEL_PROVIDER")
