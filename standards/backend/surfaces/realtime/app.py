"""Canlı yüzeyin tek girişi. Her kanal dosyası channels/<feature>.py: CHANNELS = {"kanal": lambda c, params: <async iterator>}."""
from fastapi import APIRouter, WebSocket

from app.interface.http import Surface

PREFIX = "/realtime"
MIDDLEWARE: list = []   # ör. handshake_auth, conn_limit: middleware/<ad>.py
HANDLERS: list = []     # channels/<feature>.py modülleri

router = APIRouter()


@router.websocket("/{channel}")
async def subscribe(ws: WebSocket, channel: str):
    stream = next((h.CHANNELS[channel] for h in HANDLERS if channel in h.CHANNELS), None)
    if stream is None:
        await ws.close(code=4404)
        return
    await ws.accept()
    async for message in stream(ws.app.state.container, dict(ws.query_params)):
        await ws.send_json(message)
    await ws.close()


surface = Surface("realtime", PREFIX, [router], MIDDLEWARE)
