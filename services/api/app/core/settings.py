from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "期末练场 API"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://practice:local-change-me@localhost:5432/practice"
    redis_url: str = "redis://localhost:6379/0"
    object_store_endpoint: str = "http://localhost:9090"
    object_store_bucket: str = "term-practice"
    object_store_access_key: str = "local-access-key"
    object_store_secret_key: str = "local-secret-key"
    session_secret: str = "local-development-only-change-me"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    def validate_for_startup(self) -> None:
        if self.environment.strip().lower() in {"production", "prod"}:
            weak = {"local-development-only-change-me", "", "changeme"}
            secret = self.session_secret.strip()
            if secret.lower() in weak or len(secret) < 32:
                raise ValueError("SESSION_SECRET must be at least 32 characters in production")
