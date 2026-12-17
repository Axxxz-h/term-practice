from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    app_name: str = "期末练场 API"
    environment: str = "development"
    web_origin: str = "http://localhost:3000"
    database_url: str = "postgresql+psycopg://practice:local-change-me@localhost:5432/practice"
    redis_url: str = "redis://localhost:6379/0"
    object_store_endpoint: str = "http://localhost:9090"
    object_store_bucket: str = "term-practice"
    object_store_access_key: str = "local-access-key"
    object_store_secret_key: str = "local-secret-key"
    material_max_file_bytes: int = 30 * 1024 * 1024
    course_max_material_count: int = 10
    course_max_material_bytes: int = 100 * 1024 * 1024
    material_parse_timeout_seconds: int = 600
    session_secret: str = "local-development-only-change-me"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_address: str = "no-reply@term-practice.local"
    smtp_use_tls: bool = False
    session_ttl_seconds: int = 43200
    email_verification_ttl_seconds: int = 86400
    password_reset_ttl_seconds: int = 1800

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    def validate_for_startup(self) -> None:
        if self.environment.strip().lower() in {"production", "prod"}:
            weak = {"local-development-only-change-me", "", "changeme"}
            secret = self.session_secret.strip()
            if secret.lower() in weak or len(secret) < 32:
                raise ValueError("SESSION_SECRET must be at least 32 characters in production")
