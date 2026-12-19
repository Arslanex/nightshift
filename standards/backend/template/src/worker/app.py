"""
Worker girişi: kuyruktan iş alır, KINDS tablosundan servisi bulur, RUNTIME zinciriyle sarar.
Zincir dosyaları runtime/<ad>.py: wrap(işleyici) -> işleyici (ör. retry, timeout, tenant bağlamı).
done yalnız başarıda; istisnada kaydet ve queue.fail yoksa yeniden fırlat.
"""

import logging

from .kinds import KINDS

log = logging.getLogger(__name__)

RUNTIME: list = []


def handler_for(kind: str):
    fn = KINDS[kind]
    for layer in reversed(RUNTIME):
        fn = layer.wrap(fn)
    return fn


async def drain(queue) -> int:
    """Kuyruk boşalana kadar iş koşar; done yalnız başarıda."""
    n = 0
    while (job := await queue.claim()) is not None:
        try:
            await handler_for(job["kind"])(job)
        except Exception:
            log.exception("iş %s kaldı", job.get("id"))
            fail = getattr(queue, "fail", None)
            if fail is None:
                raise
            await fail(job["id"])
        else:
            await queue.done(job["id"])
        n += 1
    return n
