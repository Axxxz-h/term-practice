from hashlib import sha256
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[4]
MODEL_PROCESSING_NOTICE_VERSION = "model-processing-v1"


class Settings(BaseSettings):
    app_name: str = "期末练场"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 3000
    open_browser: bool = True
    web_origin: str = "http://localhost:3000,http://127.0.0.1:3000"
    data_dir: str = str(PROJECT_ROOT / "data")
    # Explicit override for tests or advanced deployments. Empty means SQLite under DATA_DIR.
    database_url: str = ""
    background_jobs: bool = True
    serve_static: bool = True
    material_max_file_bytes: int = 30 * 1024 * 1024
    course_max_material_count: int = 20
    course_max_material_bytes: int = 300 * 1024 * 1024
    material_parse_timeout_seconds: int = 600
    model_provider: Literal["fake", "unavailable", "openai-compatible"] = "fake"
    model_base_url: str = "https://api.openai.com/v1"
    model_proxy_url: str = ""
    model_api_key: str = ""
    model_name: str = ""
    model_provider_label: str = "管理员配置的模型服务"
    model_data_external: bool = True
    model_timeout_seconds: float = 120
    model_connect_timeout_seconds: float = 10

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def web_origins(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.web_origin.split(",") if origin.strip()]

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir).expanduser().resolve()

    @property
    def resolved_database_url(self) -> str:
        if self.database_url.strip():
            return self.database_url.strip()
        return f"sqlite+pysqlite:///{(self.data_path / 'practice.db').as_posix()}"

    @property
    def uploads_dir(self) -> Path:
        return self.data_path / "uploads"

    def validate_for_startup(self) -> None:
        if self.model_timeout_seconds <= 0 or self.model_timeout_seconds > 120:
            raise ValueError("MODEL_TIMEOUT_SECONDS must be between 0 and 120")
        if self.model_connect_timeout_seconds <= 0 or self.model_connect_timeout_seconds > 10:
            raise ValueError("MODEL_CONNECT_TIMEOUT_SECONDS must be between 0 and 10")
        if self.model_provider == "openai-compatible":
            self._validate_model_endpoint()
            self._validate_model_proxy()
            if self.model_data_external and not self.model_provider_label.strip():
                raise ValueError("MODEL_PROVIDER_LABEL is required when model excerpts leave this service")
        if self.environment.strip().lower() in {"production", "prod"}:
            if self.model_provider != "openai-compatible":
                raise ValueError("MODEL_PROVIDER must be openai-compatible in production")
            if not self.model_api_key.strip():
                raise ValueError("MODEL_API_KEY is required for the production model provider")
            if not self.model_name.strip():
                raise ValueError("MODEL_NAME is required for the production model provider")

    def _validate_model_endpoint(self) -> None:
        endpoint = self.model_base_url.strip()
        try:
            parts = urlsplit(endpoint)
            valid = (
                parts.scheme in {"https", "http"}
                and bool(parts.hostname)
                and not parts.username
                and not parts.password
                and not parts.query
                and not parts.fragment
            )
            local_http = parts.scheme == "http" and parts.hostname in {
                "localhost",
                "127.0.0.1",
                "::1",
            }
        except ValueError:
            valid = False
            local_http = False
        if not valid or (parts.scheme != "https" and not local_http):
            raise ValueError("MODEL_BASE_URL must use HTTPS; HTTP is allowed only for localhost")

    def _validate_model_proxy(self) -> None:
        proxy = self.model_proxy_url.strip()
        if not proxy:
            return
        try:
            parts = urlsplit(proxy)
            valid = (
                parts.scheme in {"http", "https"}
                and bool(parts.hostname)
                and not parts.username
                and not parts.password
                and not parts.query
                and not parts.fragment
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("MODEL_PROXY_URL must be an http or https proxy URL without credentials")


def current_model_processing_notice_version(settings: Settings) -> str:
    """Return an opaque token bound to the disclosed model recipient and terms revision."""
    policy_identity = "\0".join(
        (
            MODEL_PROCESSING_NOTICE_VERSION,
            settings.model_provider,
            settings.model_provider_label.strip(),
            settings.model_base_url.strip().rstrip("/"),
            settings.model_name.strip(),
        )
    )
    fingerprint = sha256(policy_identity.encode("utf-8")).hexdigest()[:20]
    return f"{MODEL_PROCESSING_NOTICE_VERSION}-{fingerprint}"