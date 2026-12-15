"""
Worker girişi: kuyruktan iş alır, KINDS tablosundan servisi bulur, RUNTIME zinciriyle sarar.
Zincir dosyaları runtime/<ad>.py: wrap(işleyici) -> işleyici (ör. retry, timeout, tenant bağlamı).
"""

from .kinds import KINDS

RUNTIME: list = []


def handler_for(kind: str):
    fn = KINDS[kind]
    for layer in reversed(RUNTIME):
        fn = layer.wrap(fn)
    return fn
