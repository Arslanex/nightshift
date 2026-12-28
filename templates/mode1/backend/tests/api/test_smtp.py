import smtplib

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
