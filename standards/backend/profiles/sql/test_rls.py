"""
Bütünleşik: uygulama rolüyle RLS ön koşulları (iskelet; nightshift layout init yazar).
DATABASE_URL uygulama rolünün adresidir (sahip, superuser ya da BYPASSRLS değil). Adres yoksa test atlanır; faz çıkışında
atlanan test hatadır: ortam kapısı (arch/architecture.yaml tests.env) testleri bu adresle koşar.
Bütün denetimler koşar: iki rol doğru kuruluysa uygulama rolü tablo sahibi değildir, tek kiracılıda kiracı sütunu yoktur;
ikisi de kiracı modelinden bağımsız boş döner.
"""

import os

import pytest
from sqlalchemy import create_engine

from __PKG__.infra.database import rls_problems

IGNORE: tuple[str, ...] = ()   # bilerek politikasız bırakılan tablolar (gerekçesiyle)


def test_app_role_does_not_bypass_rls():
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL yok: veritabanıyla koşan bütünleşik test (ortam kapısı adresi verir)")
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            assert rls_problems(conn, ignore=IGNORE) == []
    finally:
        engine.dispose()
