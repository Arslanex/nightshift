"""Log kurulumu. Her satır tek JSON nesnesidir ve isteği, kullanıcıyı, kurumu taşır.

Satır sonu JSON içinde kaçışlıdır: kullanıcının yazdığı metin sahte log satırı açamaz.
Parola, belirteç ve e-posta adresi loga yazılmaz. Bağlam yalnız log içindir; yetki buradan okunmaz.
"""

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime

_context: ContextVar[dict[str, str]] = ContextVar("log", default={})


def bind(**values: str) -> None:
    _context.set({**_context.get(), **values})


def reset(**values: str) -> None:
    _context.set(values)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname, "logger": record.name, **_context.get(), "message": record.getMessage(),
        }
        if record.exc_info:
            # Postgres hatanın DETAIL satırına kaydın değerlerini (e-posta gibi) koyar.
            line["error"] = re.sub(r"DETAIL:.*", "DETAIL: (yazılmadı)", self.formatException(record.exc_info))
        return json.dumps(line, ensure_ascii=False)


def setup(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler])
    server = logging.getLogger("uvicorn")  # sunucunun kendi satırları da aynı biçimde yazılır
    server.handlers.clear()
    server.propagate = True
