from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 15432
    postgres_db: str = "klynt"
    postgres_user: str = "klynt"
    postgres_password: SecretStr = SecretStr("klynt-dev")
    redis_url: str = "redis://127.0.0.1:6379"
    celery_broker_url: str = "redis://127.0.0.1:6379/1"
    otlp_traces_endpoint: str | None = None

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


settings = Settings()
