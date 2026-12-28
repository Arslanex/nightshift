import json
import logging

from app.core import log
from app.core.errors import AppError


def _line(message: str, *args, exc_info=None) -> dict:
    record = logging.getLogger("deneme").makeRecord("deneme", logging.INFO, "f", 1, message, args, exc_info)
    text = log.JsonFormatter().format(record)
    assert "\n" not in text
    return json.loads(text)


def test_satir_sonu_yeni_log_satiri_acamaz():
    log.reset(request_id="1")
    line = _line("ad: %s", 'Ada\n{"level":"ERROR","message":"sahte"}')
    assert line["request_id"] == "1" and line["level"] == "INFO" and "sahte" in line["message"]
    assert line["time"].endswith("+00:00")


async def test_istek_kimligi_nginxten_gelir_bozuksa_yenisi_verilir(client, monkeypatch):
    seen = []
    monkeypatch.setattr(log, "reset", lambda **values: seen.append(values["request_id"]))
    await client.get("/health", headers={"X-Request-Id": "a" * 32})
    await client.get("/health", headers={"X-Request-Id": "sahte kimlik"})
    assert seen[0] == "a" * 32 and seen[1] != "sahte kimlik" and len(seen[1]) == 32


async def test_reddedilen_istek_loga_duser(app, client, caplog):
    class Refused(AppError):
        kind = "unauthorized"

    async def route():
        raise Refused()

    app.add_api_route("/deneme", route)
    assert (await client.get("/deneme")).status_code == 401
    assert [m for m in caplog.messages if m.startswith("reddedildi: ") and m.endswith(" GET /deneme")]


def test_veritabani_hatasindaki_degerler_yazilmaz():
    try:
        raise ValueError("duplicate key\nDETAIL:  Key (email)=(ada@example.com) already exists.")
    except ValueError as exc:
        line = _line("hata", exc_info=(type(exc), exc, exc.__traceback__))
    assert "duplicate key" in line["error"] and "ada@example.com" not in line["error"]
