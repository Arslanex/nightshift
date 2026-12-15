"""
Ajan araç yüzeyinin (MCP) tek girişi. Her dosya handlers/<feature>.py: TOOLS = {"araç": lambda c, args: c.<feature>.<metot>(...)}.
Yazma yapan aracın akışı writes: ile işaretlidir.
"""

from fastapi import APIRouter, Depends, HTTPException

from app.bootstrap import Container
from app.interface.http import Surface
from app.interface.http.deps import container

PREFIX = "/mcp"
# ör. agent_key, scope, budget, audit: middleware/<ad>.py
MIDDLEWARE: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]
# handlers/<feature>.py modülleri
HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]

router = APIRouter()


@router.get("/")
async def catalog():
    return sorted(name for h in HANDLERS for name in h.TOOLS)


@router.post("/{tool}")
async def call(tool: str, args: dict, c: Container = Depends(container)):
    fn = next((h.TOOLS[tool] for h in HANDLERS if tool in h.TOOLS), None)
    if fn is None:
        raise HTTPException(404)
    return await fn(c, args)


surface = Surface("mcp", PREFIX, [router], MIDDLEWARE)
