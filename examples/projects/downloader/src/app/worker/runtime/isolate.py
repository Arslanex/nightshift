"""Bir işin hatası kuyruğu durdurmaz: hata kaydı feature'ın işidir (ör. downloads.run failed dalı), iş yine düşer."""


def wrap(handler):
    async def run(c, ref):
        try:
            await handler(c, ref)
        except Exception:  # noqa: BLE001 — hata kaydı feature'ın işidir (downloads.run failed dalı); işçi kuyruğu durmaz
            pass

    return run
