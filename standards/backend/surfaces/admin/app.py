"""Yüzeyin tek girişi: öneki, zinciri ve işleyicileri burada listelenir."""
from app.interface.http import Surface

PREFIX = "/admin"
MIDDLEWARE: list = []   # bu yüzeye özel, çekirdekten sonra koşar (ör. sso, role, audit, ip_allow): middleware/<ad>.py
HANDLERS: list = []     # routes/<feature>.py modülleri (her biri 'router' taşır)

surface = Surface("admin", PREFIX, [h.router for h in HANDLERS], MIDDLEWARE)
