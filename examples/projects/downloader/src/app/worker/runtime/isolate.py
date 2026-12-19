"""Bir işin hatası kuyruğu durdurmaz: hata kaydı feature'ın işidir (ör. downloads.run failed dalı). Yutmak yasaktır."""


def wrap(handler):
    return handler
