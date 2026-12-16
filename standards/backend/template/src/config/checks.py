"""
Üretim açılış denetimi: production'da zayıf ya da geliştirme değeri taşıyan sır varsa süreç açılmaz.
Yalnız ayar (ortam değişkeni) adı yazılır, değer asla yazılmaz. Ayrıntı: docs/backend/core.md "config".
"""

import logging
import re
from dataclasses import MISSING, fields

from app.config.settings import Settings, SettingsError

SECRET_NAME = re.compile(r"(_secret|_key|_keys|_token|_password)$")   # sır alanı: adı bununla biter
PLACEHOLDER = re.compile(r"change-?me|changeit|example|dummy|placeholder|x{6,}|^(dev|local|insecure)[-_]", re.IGNORECASE)
MIN_LENGTH = 32   # rastgele üretilmiş bir sır bundan kısa olmaz (openssl rand -hex 32 = 64 karakter)
ENVS = ("development", "staging", "production")


def environment(settings: Settings) -> str:
    """Ortam adı: küçük harf, boşluksuz (Production → production)."""
    return str(settings.app_env).strip().lower()


def production_problems(settings: Settings, only: set[str] | None = None) -> list[str]:
    """
    Sır alanlarının (adı SECRET_NAME ile biten) üretimde kabul edilmeyen durumları; her satır yalnız ayarın adını taşır.
    `only` verilirse yalnız o sır alanları denetlenir (süreç kaydındaki `secrets` listesi). `debug` sır değildir ve `only` onu atlamaz.
    Sır alanı sırrı yazdırmamak için
    `field(default=..., repr=False)` ile tanımlanır. development'ta hiçbir şey denetlenmez; bilinmeyen ortam adı da sorundur
    (yazım hatası kapıyı sessizce kapatmasın).
    """
    env = environment(settings)
    if env not in ENVS:
        return [f"APP_ENV: bilinmeyen ortam, {'/'.join(ENVS)} olmalı"]
    if env == "development":
        return []
    problems: list[str] = []
    debug = getattr(settings, "debug", False)
    if debug is True or (isinstance(debug, str) and debug.strip().lower() in {"1", "true", "yes", "on"}):
        problems.append("DEBUG: production'da kapalı olmalı")
    owners: dict[str, list[str]] = {}
    for f in fields(settings):
        if not SECRET_NAME.search(f.name) or (only is not None and f.name not in only):
            continue
        key, value = f.name.upper(), getattr(settings, f.name)
        if not isinstance(value, str) or value == "":   # None ve str olmayan değer de sırsız sayılır
            problems.append(f"{key}: boş")
        elif f.default is not MISSING and value == f.default:
            problems.append(f"{key}: geliştirme varsayılanı değişmemiş")
        elif len(value) < MIN_LENGTH:
            problems.append(f"{key}: {MIN_LENGTH} karakterden kısa")
        elif PLACEHOLDER.search(value):
            problems.append(f"{key}: yer tutucu ya da tahmin edilebilir değer")
        if isinstance(value, str) and value:
            owners.setdefault(value, []).append(key)
    problems += [f"{', '.join(keys)}: aynı değer (her sır ayrı üretilir)" for keys in owners.values() if len(keys) > 1]
    return problems


def ensure_production(settings: Settings, only: set[str] | None = None) -> None:
    """Süreç başında bir kez çağrılır (bootstrap.start). `only` bu sürecin sır alanlarıdır. staging: uyarı kaydı; production ve bilinmeyen ortam: SettingsError."""
    problems = production_problems(settings, only)
    if not problems:
        return
    if environment(settings) == "staging":
        logging.getLogger("app.config").warning("staging ayarları production'a uygun değil: %s", "; ".join(problems))
        return
    raise SettingsError("production ayarları güvenli değil: " + "; ".join(problems))
