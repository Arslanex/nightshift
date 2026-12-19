"""
Worker girişi: kuyruktan iş alır, KINDS tablosundan servisi bulur, RUNTIME zinciriyle sarar.
Zincir dosyaları runtime/<ad>.py: wrap(işleyici) -> işleyici (ör. retry, timeout, tenant bağlamı).
done yalnız başarıda; istisnada kaydet ve queue.fail yoksa yeniden fırlat.
SIGTERM: yeni iş alınmaz, eldeki iş biter (main.py worker döngüsü).
"""

import logging

from .kinds import KINDS
from .runtime import tenant

log = logging.getLogger(__name__)

RUNTIME: list = [
    tenant,
]


def handler_for(kind: str):
    fn = KINDS[kind]
    for layer in reversed(RUNTIME):
        fn = layer.wrap(fn)
    return fn


def drain(container) -> int:
    """Kuyruk boşalana kadar iş koşar; done yalnız başarıda."""
    queue = container.queue
    n = 0
    while (job := queue.claim()) is not None:
        try:
            handler_for(job["kind"])(container, job)
        except Exception:
            log.exception("iş %s kaldı", job.get("id"))
            fail = getattr(queue, "fail", None)
            if fail is None:
                raise
            fail(job["id"])
        else:
            queue.done(job["id"])
        n += 1
    return n
