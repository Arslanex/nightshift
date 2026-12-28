import asyncio
import smtplib
from email.message import EmailMessage

from app.ports import Mailer


class SmtpMailer(Mailer):
    def __init__(self, host: str, port: int, user: str, password: str, from_email: str) -> None:
        self._host, self._port, self._user, self._password = host, port, user, password
        self._from = from_email

    async def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._from, to, " ".join(subject.split())  # başlık satır sonu kabul etmez
        message.set_content(body)
        await asyncio.to_thread(self._send, message)  # smtplib senkron; olay döngüsünü bloklamaz

    def _send(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self._host, self._port, timeout=10) as smtp:
            if self._user:
                smtp.starttls()
                smtp.login(self._user, self._password)
            smtp.send_message(message)
