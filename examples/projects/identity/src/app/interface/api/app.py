"""Yüzeyin tek girişi: öneki, zinciri ve işleyicileri burada listelenir."""
from app.interface.http import Surface

from .routes import identity

PREFIX = "/v1"
MIDDLEWARE: list = []   # bu yüzeye özel, çekirdekten sonra koşar (ör. cors, auth, tenant, rate_limit, idempotency): middleware/<ad>.py
HANDLERS = [identity]    # routes/<feature>.py modülleri (her biri 'router' taşır)

surface = Surface("api", PREFIX, [h.router for h in HANDLERS], MIDDLEWARE)
