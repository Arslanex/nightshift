"""
CLI yüzeyinin tek girişi. Her dosya commands/<feature>.py: COMMANDS = {"feature.komut": lambda c, args: c.<feature>.<metot>(...)}.
python -m app.main cli <komut> '{"json": "argüman"}'
"""

import json

from app.bootstrap import Container

# commands/<feature>.py modülleri
HANDLERS: list = [   # her girdi kendi satırında (kayıt dosyası: yalnız satır eklenir)
]


async def run(c: Container, argv: list[str]):
    if not argv:
        return sorted(name for h in HANDLERS for name in h.COMMANDS)
    fn = next((h.COMMANDS[argv[0]] for h in HANDLERS if argv[0] in h.COMMANDS), None)
    if fn is None:
        raise SystemExit(f"komut yok: {argv[0]}")
    return await fn(c, json.loads(argv[1]) if len(argv) > 1 else {})
