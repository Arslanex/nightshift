"""Yüzeyin tek girişi: öneki, zinciri ve işleyicileri burada listelenir."""

from app.interface.http import Surface

from .routes import identity

PREFIX = "/v1"
# bu yüzeye özel, çekirdekten sonra koşar (ör. cors, auth, tenant): middleware/<ad>.py. Her girdi kendi satırında.
MIDDLEWARE: list = [
]
HANDLERS = [   # routes/<feature>.py modülleri
    identity,
]

surface = Surface("api", PREFIX, [h.router for h in HANDLERS], MIDDLEWARE)
