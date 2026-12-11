from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AliasChoices, Field, SecretStr, field_validator

class Settings(BaseSettings):
    openai_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None

    # "development" (default) or "production". Production hides /test-env.
    environment: str = "development"

    # Input size limits (Issue #13) — single source of truth
    max_body_bytes: int = 1 * 1024 * 1024  # 1 MB: max body size for any request
    max_ai_json_bytes: int = 5000          # max size of the JSON sent to the AI (/explain)
    max_ai_json_chars: int = 10000

    # Rate limits for /explain (Issue #27), the only endpoint that costs money.
    # Rolling windows, counted in memory (one instance). 0 disables a limit.
    explain_rate_per_minute: int = 4    # per client IP
    explain_rate_per_day: int = 40      # per client IP
    explain_global_per_day: int = 500   # all clients together: caps the Groq budget

    # Where the rate-limit counters live (Issue #30). Set (Vercel injects it
    # from the Upstash integration) -> shared Redis, required when the API runs
    # on several instances. Unset or empty -> process memory (local, Docker, tests).
    redis_url: SecretStr | None = None

    # Upstash REST API (HTTPS), preferred over redis_url when both are set.
    # Vercel functions could not open the TCP connection to Upstash ("Error 16
    # ... Device or resource busy"); plain HTTPS works there. The Vercel
    # Upstash integration names them KV_REST_API_*; Upstash's own docs use
    # UPSTASH_REDIS_REST_*. Either is accepted.
    upstash_rest_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("KV_REST_API_URL", "UPSTASH_REDIS_REST_URL"),
    )
    upstash_rest_token: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("KV_REST_API_TOKEN", "UPSTASH_REDIS_REST_TOKEN"),
    )

    # Vercel sets VERCEL=1 in its functions (Issue #28). There the filesystem is
    # read-only (logs go to stdout only) and the proxy overwrites X-Real-IP /
    # X-Forwarded-For, so those headers can be trusted for the client IP.
    vercel: bool = False

    model_config = SettingsConfigDict(
        env_file=".env", 
        env_file_encoding="utf-8", 
        extra="ignore"
    )

    @property
    def upstash_rest_configured(self) -> bool:
        return bool(
            self.upstash_rest_url and self.upstash_rest_url.strip()
            and self.upstash_rest_token and self.upstash_rest_token.get_secret_value().strip()
        )

    @property
    def redis_configured(self) -> bool:
        return bool(self.redis_url and self.redis_url.get_secret_value().strip())

    @property
    def is_production(self) -> bool:
        # Every Vercel deployment (production or preview) is publicly reachable.
        return self.vercel or self.environment.strip().lower() == "production"


settings = Settings()