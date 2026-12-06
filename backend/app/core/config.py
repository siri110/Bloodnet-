from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "BloodNet"
    secret_key: str = "dev-only-change-me"
    access_token_expire_minutes: int = 480
    database_url: str = "sqlite:///./bloodnet.db"
    cors_origins: str = "http://localhost:3000"
    demo_password: str = "BloodNet#Demo1"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
