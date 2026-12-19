"""Worker girişi: kuyruktan iş alır, KINDS tablosundan servisi bulur, RUNTIME zinciriyle sarar."""

import logging

from app.bootstrap import Container

from .kinds import KINDS
from .runtime import isolate

log = logging.getLogger(__name__)

# Her işe, dıştan içe bu sırayla (HTTP middleware'inin worker karşılığı).
RUNTIME = [isolate]


def _wrap(handler):
    for layer in reversed(RUNTIME):
        handler = layer.wrap(handler)
    return handler


async def drain(c: Container) -> int:
    """Kuyruk boşalana kadar iş koşar; koşulan iş sayısını döner. done yalnız başarıda."""
    n = 0
    while (job := await c.queue.claim()) is not None:
        try:
            await _wrap(KINDS[job["kind"]])(c, job["ref"])
        except Exception:
            log.exception("iş %s kaldı", job["id"])
            fail = getattr(c.queue, "fail", None)
            if fail is None:
                raise
            await fail(job["id"])
        else:
            await c.queue.done(job["id"])
        n += 1
    return n
