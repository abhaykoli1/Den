"""Application configuration via pydantic-settings (reads backend/.env)."""
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "rowdys_den"
    cors_origins: str = "http://localhost:5173"

    host: str = "0.0.0.0"
    port: int = 8000

    google_client_id: str = ""

    jwt_secret: str = "dev-only-insecure-secret-change-me"
    jwt_expire_days: int = 14
    jwt_issuer: str = "rowdys-den-api"

    master_admin_emails: str = ""

    auth_disabled: bool = False
    auth_dev_mode: bool = False
    trial_days: int = 14

    max_logo_bytes: int = 1_500_000

    # ---- outbound email (optional) ----
    # Without SMTP_HOST every email is still RECORDED in the `mailouts`
    # collection (visible in Master Admin) but nothing leaves the server.
    # Gmail app-password style: smtp.gmail.com:587, user@gmail.com + app password.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    # Display From; falls back to smtp_user, then a no-reply address.
    mail_from: str = ""

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def master_email_list(self) -> List[str]:
        return [e.strip().lower() for e in self.master_admin_emails.split(",") if e.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
