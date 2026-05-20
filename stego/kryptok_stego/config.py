from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    couchbase_connstr: str = Field(..., alias="COUCHBASE_CONNSTR")
    couchbase_username: str = Field(..., alias="COUCHBASE_USERNAME")
    couchbase_password: str = Field(..., alias="COUCHBASE_PASSWORD")
    couchbase_bucket: str = Field("kryptok", alias="COUCHBASE_BUCKET")
    couchbase_scope: str = Field("app", alias="COUCHBASE_SCOPE")
    couchbase_query_url: str | None = Field(None, alias="COUCHBASE_QUERY_URL")

    poll_interval_ms: int = Field(1000, alias="POLL_INTERVAL_MS")
    max_image_bytes: int = Field(4 * 1024 * 1024, alias="MAX_IMAGE_BYTES")
    api_ninjas_key: str | None = Field(None, alias="API_NINJAS_KEY")
    random_image_url: str = Field("https://api.api-ninjas.com/v1/randomimage", alias="RANDOM_IMAGE_URL")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()

