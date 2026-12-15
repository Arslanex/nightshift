"""API yüzeyinin tek girişi: öneki, zinciri ve işleyicileri burada listelenir."""

from app.interface.http import Surface

from .routes import downloads
from .routes import library

PREFIX = "/v1"
# bu yüzeye özel (ör. cors, auth, rate_limit); çekirdek zincirinden sonra koşar. Her girdi kendi satırında: yalnız satır eklenir.
MIDDLEWARE: list = [
]
HANDLERS = [
    downloads,
    library,
]

surface = Surface("api", PREFIX, [h.router for h in HANDLERS], MIDDLEWARE)
