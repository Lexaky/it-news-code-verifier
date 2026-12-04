import os
from functools import lru_cache


class Settings:
    def __init__(self) -> None:
        self.postgres_host = os.getenv("POSTGRES_HOST", "postgres")
        self.postgres_port = int(os.getenv("POSTGRES_PORT", "5432"))
        self.postgres_db = os.getenv("POSTGRES_DB", "codefact")
        self.postgres_user = os.getenv("POSTGRES_USER", "codefact")
        self.postgres_password = os.getenv("POSTGRES_PASSWORD", "codefact_pg_pass")

        self.redis_host = os.getenv("REDIS_HOST", "redis")
        self.redis_port = int(os.getenv("REDIS_PORT", "6379"))

        self.clickhouse_host = os.getenv("CLICKHOUSE_HOST", "clickhouse")
        self.clickhouse_port = int(os.getenv("CLICKHOUSE_PORT", "8123"))
        self.clickhouse_db = os.getenv("CLICKHOUSE_DB", "codefact_analytics")
        self.clickhouse_user = os.getenv("CLICKHOUSE_USER", "codefact")
        self.clickhouse_password = os.getenv("CLICKHOUSE_PASSWORD", "codefact_ch_pass")

        self.vector_url = os.getenv("VECTOR_URL", "http://vector:8686").rstrip("/")
        self.sandbox_url = os.getenv("SANDBOX_URL", "http://code-sandbox:8090").rstrip("/")

        self.admin_username = os.getenv("ADMIN_USERNAME", "admin")
        self.admin_password = os.getenv("ADMIN_PASSWORD", "admin123")
        self.jwt_secret = os.getenv("JWT_SECRET", "dev_jwt_secret_change_me_in_prod")
        self.grafana_public_port = os.getenv("GRAFANA_PUBLIC_PORT", "3001")

        self.deepseek_api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        self.deepseek_base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
        self.deepseek_model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.deepseek_daily_budget_usd = float(os.getenv("DEEPSEEK_DAILY_BUDGET_USD", "1.00"))
        self.deepseek_total_budget_usd = float(os.getenv("DEEPSEEK_TOTAL_BUDGET_USD", "5.00"))

        self.scrape_interval_seconds = int(os.getenv("SCRAPE_INTERVAL_SECONDS", "300"))
        self.generator_default_scenario = os.getenv("GENERATOR_DEFAULT_SCENARIO", "normal")
        self.generator_base_rate_per_min = float(os.getenv("GENERATOR_BASE_RATE_PER_MIN", "18"))

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def redis_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/0"

    @property
    def clickhouse_url(self) -> str:
        return f"http://{self.clickhouse_host}:{self.clickhouse_port}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
