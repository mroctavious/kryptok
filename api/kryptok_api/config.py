from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    environment: str = Field("dev", alias="ENVIRONMENT")
    log_level: str = Field("INFO", alias="LOG_LEVEL")

    couchbase_connstr: str = Field(..., alias="COUCHBASE_CONNSTR")
    couchbase_username: str = Field(..., alias="COUCHBASE_USERNAME")
    couchbase_password: str = Field(..., alias="COUCHBASE_PASSWORD")
    couchbase_bucket: str = Field("kryptok", alias="COUCHBASE_BUCKET")
    couchbase_scope: str = Field("app", alias="COUCHBASE_SCOPE")

    token_hash_salt: str = Field(..., alias="TOKEN_HASH_SALT")
    key_wrap_secret_b64: str = Field(..., alias="KEY_WRAP_SECRET_B64")

    max_file_bytes: int = Field(10 * 1024 * 1024, alias="MAX_FILE_BYTES")
    max_image_bytes: int = Field(4 * 1024 * 1024, alias="MAX_IMAGE_BYTES")
    default_ttl_seconds: int = Field(3600, alias="DEFAULT_TTL_SECONDS")
    max_ttl_seconds: int = Field(30 * 24 * 3600, alias="MAX_TTL_SECONDS")

    keycloak_jwks_url: str | None = Field(None, alias="KEYCLOAK_JWKS_URL")
    keycloak_issuer: str | None = Field(None, alias="KEYCLOAK_ISSUER")
    keycloak_audience: str | None = Field(None, alias="KEYCLOAK_AUDIENCE")
    allow_dev_auth: bool = Field(False, alias="ALLOW_DEV_AUTH")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()

