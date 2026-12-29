import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from app.ports import Mailer


class SmtpMailer(Mailer):
    def __init__(self, host: str, port: int, user: str, password: str, from_email: str, ca_file: str = "") -> None:
        self._host, self._port, self._user, self._password = host, port, user, password
        self._from, self._ca_file = from_email, ca_file

    async def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._from, to, " ".join(subject.split())  # başlık satır sonu kabul etmez
        message.set_content(body)
        await asyncio.to_thread(self._send, message)  # smtplib senkron; olay döngüsünü bloklamaz

    def _send(self, message: EmailMessage) -> None:
        # Sertifika doğrulanır; doğrulanamayan sunucuya parola gönderilmez. (Kurum içi imza: APP_SMTP_CA_FILE)
        tls = ssl.create_default_context()
        if self._ca_file:
            tls.load_verify_locations(self._ca_file)
        if self._port == 465:  # bağlantı baştan şifrelidir
            server = smtplib.SMTP_SSL(self._host, self._port, timeout=10, context=tls)
        else:
            server = smtplib.SMTP(self._host, self._port, timeout=10)
        with server as smtp:
            if self._user:
                if self._port != 465:
                    smtp.starttls(context=tls)
                smtp.login(self._user, self._password)
            smtp.send_message(message)
