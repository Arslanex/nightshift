"""Yüzeyin tek girişi: öneki, zinciri ve işleyicileri burada listelenir."""

from app.interface.http import Surface

from .routes import identity

PREFIX = "/v1"
# bu yüzeye özel, çekirdekten sonra koşar (ör. cors, auth, tenant, rate_limit, idempotency): middleware/<ad>.py
MIDDLEWARE: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]
# routes/<feature>.py modülleri (her biri 'router' taşır)
HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
    identity,
]

surface = Surface("api", PREFIX, [h.router for h in HANDLERS], MIDDLEWARE)
