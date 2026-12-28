from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Tek ortam dosyası proje kökündedir: <proje>/.env
_ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"


class Settings(BaseSettings):
    """Ortam anahtarı = APP_ + alan adı (büyük harf): database_url ↔ APP_DATABASE_URL."""

    model_config = SettingsConfigDict(env_prefix="APP_", env_file=_ROOT_ENV, extra="ignore")

    database_url: str  # secret: varsayılanı yok
    editor_token: str  # secret: varsayılanı yok
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_ca_file: str = ""
    from_email: str = "bulten@example.com"
    site_url: str = "http://localhost:5173"
    log_level: str = "INFO"
