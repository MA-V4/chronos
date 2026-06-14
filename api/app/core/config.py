from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


# resolve api/.env regardless of which directory this is run from
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILE, env_file_encoding="utf-8")

    # --- General ---
    APP_NAME: str = "Chronos"
    ENV: str = "development"

    # --- Database (Postgres, self-hosted via Docker) ---
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "chronos"
    POSTGRES_USER: str = "chronos"
    POSTGRES_PASSWORD: str = "chronos"

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    # --- Redis (distributed locks, pub/sub, heartbeats) ---
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0

    @property
    def REDIS_URL(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    # --- Worker / heartbeat tuning ---
    WORKER_HEARTBEAT_INTERVAL_SECONDS: float = 5.0
    WORKER_HEARTBEAT_TIMEOUT_SECONDS: float = 15.0

    # --- Job claiming ---
    JOB_CLAIM_LOCK_TTL_SECONDS: int = 30

    # --- Retry policy defaults ---
    DEFAULT_MAX_RETRIES: int = 3
    DEFAULT_RETRY_BACKOFF_BASE_SECONDS: float = 2.0


settings = Settings()