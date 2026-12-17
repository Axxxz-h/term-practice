import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.core.settings import Settings


class EmailService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _send(self, recipient: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self.settings.smtp_from_address
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)
        try:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=5) as smtp:
                if self.settings.smtp_use_tls:
                    smtp.starttls()
                if self.settings.smtp_username:
                    smtp.login(self.settings.smtp_username, self.settings.smtp_password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as error:
            raise EmailDeliveryError from error

    def send_verification(self, email: str, token: str) -> None:
        self._send(email, "验证你的期末练场邮箱", f"请在 24 小时内使用此验证码完成验证：\n\n{token}")

    def send_password_reset(self, email: str, token: str) -> None:
        self._send(email, "重置期末练场密码", f"请在 30 分钟内使用此验证码重置密码：\n\n{token}")


class EmailDeliveryError(Exception):
    """Raised when the configured mail server cannot accept a message."""


class Mailer(Protocol):
    def send_verification(self, email: str, token: str) -> None: ...

    def send_password_reset(self, email: str, token: str) -> None: ...
