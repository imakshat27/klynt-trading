from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 15432
    postgres_db: str = "klynt"
    postgres_user: str = "klynt"
    postgres_password: SecretStr = SecretStr("klynt-dev")
    # Overrides the Postgres settings above, e.g. sqlite:///./klynt.db for a quick local run.
    klynt_database_url: str | None = None
    redis_url: str = "redis://127.0.0.1:6379"
    celery_broker_url: str = "redis://127.0.0.1:6379/1"
    otlp_traces_endpoint: str | None = None

    # Encrypts broker and AI-provider credentials at rest. Must be changed for any real deployment.
    klynt_secret_key: SecretStr = SecretStr("klynt-dev-insecure-secret-change-me")
    session_ttl_hours: int = 24 * 7
    # Set true whenever Klynt is served over HTTPS so the session cookie is never sent over HTTP.
    cookie_secure: bool = False
    # Required to complete first-run setup when set. Always set it on an internet-facing server.
    klynt_setup_token: SecretStr | None = None
    login_max_failures: int = 5
    login_window_seconds: int = 900
    # Runs the simulated market feed and paper-broker matching loop inside the API process.
    simulated_market: bool = True
    market_tick_seconds: float = 1.0
    # Extra page origins allowed to open the live stream, e.g. ["http://localhost:3000"] when the
    # web dev server and API run on different ports. Same-host pages are always allowed.
    stream_allowed_origins: list[str] = []
    # Public address of this Klynt, e.g. https://klynt.example.com. Used to build the FYERS
    # redirect URL; when unset it is worked out from the request (works behind Caddy).
    public_url: str | None = None

    @property
    def database_url(self) -> URL:
        if self.klynt_database_url:
            return make_url(self.klynt_database_url)
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


settings = Settings()
