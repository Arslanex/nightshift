"""
Süreç girişleri: hangi yüzeyler hangi süreçte. Küçükken tek HTTP süreci + worker; büyüyünce yüzey başına süreç.

    python -m app.main http            bütün HTTP yüzeyleri
    python -m app.main http api        yalnız api
    python -m app.main worker          kuyruk, outbox yayını, SIGTERM'de yeni iş yok
"""

import signal
import sys
import threading

from app.bootstrap import start
from app.interface.http import api
from app.interface.http import build as build_http
from app.worker.app import drain

SURFACES = {   # yüzey eklenince buraya, her biri kendi satırında (kayıt dosyası: yalnız satır eklenir)
    "api": api.surface,
}


def http_app(names: list[str] | None = None):
    return build_http(start(), [SURFACES[n] for n in (names or list(SURFACES))])


def worker_loop() -> int:
    """SIGTERM/SIGINT: yeni iş alma; eldeki drain turu biter. Boş kuyrukta kısa bekler."""
    stop = threading.Event()

    def _stop(*_args) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    container = start()
    while not stop.is_set():
        container.outbox.publish() if hasattr(container.outbox, "publish") else None
        if drain(container) == 0:
            stop.wait(1)
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["http"]:
        import uvicorn
        uvicorn.run(http_app(argv[1:] or None), host="127.0.0.1", port=8000, log_config=None)   # kayıt bootstrap'ta: JSON
        return 0
    if argv[:1] == ["worker"]:
        return worker_loop()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
