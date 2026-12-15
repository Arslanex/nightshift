"""Worker girişi: kuyruktan iş alır, KINDS tablosundan servisi bulur, RUNTIME zinciriyle sarar."""

from app.bootstrap import Container

from .kinds import KINDS
from .runtime import isolate

# Her işe, dıştan içe bu sırayla (HTTP middleware'inin worker karşılığı).
RUNTIME = [isolate]


def _wrap(handler):
    for layer in reversed(RUNTIME):
        handler = layer.wrap(handler)
    return handler


async def drain(c: Container) -> int:
    """Kuyruk boşalana kadar iş koşar; koşulan iş sayısını döner."""
    n = 0
    while (job := await c.queue.claim()) is not None:
        await _wrap(KINDS[job["kind"]])(c, job["ref"])
        await c.queue.done(job["id"])
        n += 1
    return n
