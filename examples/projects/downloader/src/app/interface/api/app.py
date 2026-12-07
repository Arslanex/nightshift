"""API yüzeyinin tek girişi: öneki, zinciri ve işleyicileri burada listelenir."""
from app.interface.http import Surface

from .routes import downloads, library

PREFIX = "/v1"
MIDDLEWARE: list = []          # bu yüzeye özel (ör. cors, auth, rate_limit); çekirdek zincirinden sonra koşar
HANDLERS = [downloads, library]

surface = Surface("api", PREFIX, [h.router for h in HANDLERS], MIDDLEWARE)
