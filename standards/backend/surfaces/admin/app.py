"""Yüzeyin tek girişi: öneki, zinciri ve işleyicileri burada listelenir."""

from app.interface.http import Surface

PREFIX = "/admin"
# bu yüzeye özel, çekirdekten sonra koşar (ör. sso, role, audit, ip_allow): middleware/<ad>.py
MIDDLEWARE: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]
# routes/<feature>.py modülleri (her biri 'router' taşır)
HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]

surface = Surface("admin", PREFIX, [h.router for h in HANDLERS], MIDDLEWARE)
