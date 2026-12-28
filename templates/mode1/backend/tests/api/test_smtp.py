import smtplib
import ssl

from app.infra.email.smtp import SmtpMailer


async def test_konudaki_satir_sonu_basliga_gecmez(monkeypatch):
    """Konu kullanıcının yazdığı bir adı taşıyabilir; satır sonu ne hata verir ne de yeni başlık açar."""
    sent = []

    class Server:
        def __init__(self, *_, **__): ...
        def __enter__(self): return self
        def __exit__(self, *_): ...
        def send_message(self, message): sent.append(message)

    monkeypatch.setattr(smtplib, "SMTP", Server)
    await SmtpMailer("x", 25, "", "", "site@example.com").send("ada@example.com", "Ada\nBcc: x@example.com", "gövde")
    assert sent[0]["Subject"] == "Ada Bcc: x@example.com" and sent[0]["Bcc"] is None


async def test_parola_yalniz_sertifikasi_dogrulanan_sunucuya_gider(monkeypatch):
    calls = []

    class Server:
        def __init__(self, *_, context=None, **__): self.context = context
        def __enter__(self): return self
        def __exit__(self, *_): ...
        def starttls(self, context): calls.append(("tls", context.verify_mode, context.check_hostname))
        def login(self, *_): calls.append(("login",))
        def send_message(self, _): calls.append(("send",))

    class Encrypted(Server):
        def __init__(self, *_, context, **__): calls.append(("tls", context.verify_mode, context.check_hostname))

    monkeypatch.setattr(smtplib, "SMTP", Server)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Encrypted)
    for port in (587, 465):
        calls.clear()
        await SmtpMailer("x", port, "kullanici", "gizli", "site@example.com").send("ada@example.com", "k", "g")
        assert calls == [("tls", ssl.CERT_REQUIRED, True), ("login",), ("send",)], port
