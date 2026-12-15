"""
Olay yüzeyinin tek girişi. Her dosya topics/<feature>.py: TOPICS = {"konu": lambda c, yük: c.<feature>.<metot>(yük)}.
Zincir dosyaları middleware/<ad>.py: wrap(işleyici) -> işleyici (ör. dedupe, tenant bağlamı).
"""

from app.bootstrap import Container

MIDDLEWARE: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]
# topics/<feature>.py modülleri
HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]


async def dispatch(c: Container, topic: str, payload: dict) -> int:
    """Konuyu dinleyen her işleyiciyi koşar; koşan sayısını döner (tüketici döngüsü main.py'de)."""
    n = 0
    for h in HANDLERS:
        fn = h.TOPICS.get(topic)
        if fn is None:
            continue
        for layer in reversed(MIDDLEWARE):
            fn = layer.wrap(fn)
        await fn(c, payload)
        n += 1
    return n
