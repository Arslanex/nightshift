from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Tek ortam dosyası proje kökündedir: <proje>/.env
_ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"


class Settings(BaseSettings):
    """Ortam anahtarı = APP_ + alan adı (büyük harf): database_url ↔ APP_DATABASE_URL."""

    model_config = SettingsConfigDict(env_prefix="APP_", env_file=_ROOT_ENV, extra="ignore")

    database_url: str  # secret: varsayılanı yok. Yalnız satır okuyup yazan rol; tabloların sahibi değil
    session_hours: int = 12
    cookie_secure: bool = True  # yalnız HTTPS olmayan iç ağ kurulumunda kapatılır
    site_url: str = "http://localhost:5173"  # e-postadaki bağlantıların başı
    worker_poll_seconds: float = 2
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_ca_file: str = ""
    from_email: str = "uygulama@example.com"
    log_level: str = "INFO"
