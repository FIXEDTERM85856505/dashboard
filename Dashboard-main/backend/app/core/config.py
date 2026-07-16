from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: Literal["development", "test", "staging", "production"] = "development"
    database_url: str = (
        "postgresql+psycopg://spl_app:change-me-local-only@localhost:5432/spl_dashboard"
    )
    cors_origins: str = "http://localhost:5173"
    excel_max_file_bytes: int = 5 * 1024 * 1024
    excel_max_rows: int = 5000
    excel_max_cell_length: int = 2000
    excel_preview_ttl_minutes: int = 15
    allow_development_auth: bool = True
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_jwks_url: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @field_validator("app_env", mode="before")
    @classmethod
    def normalize_app_env(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_auth_environment(self) -> "Settings":
        if self.app_env != "development" and self.allow_development_auth:
            raise ValueError("非 development 环境必须禁用本地开发身份。")
        if self.app_env in {"staging", "production"}:
            if not all(
                (
                    self.oidc_issuer.strip(),
                    self.oidc_audience.strip(),
                    self.oidc_jwks_url.strip(),
                )
            ):
                raise ValueError(
                    "staging 和 production 必须配置 OIDC issuer、audience 和 JWKS URL。"
                )
            for name, value in (
                ("OIDC issuer", self.oidc_issuer),
                ("OIDC JWKS URL", self.oidc_jwks_url),
            ):
                parsed = urlparse(value.strip())
                if parsed.scheme.lower() != "https" or not parsed.hostname:
                    raise ValueError(f"staging 和 production 的 {name} 必须使用 HTTPS。")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
