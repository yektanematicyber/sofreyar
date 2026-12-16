import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Protocol

logger = logging.getLogger("safreyar.email")

SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", SMTP_USER or "noreply@safreyar.com")
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "سفره‌یار (Safreyar)")
SMTP_TLS = os.getenv("SMTP_TLS", "true").lower() in ("true", "1", "yes")


class EmailSender(Protocol):
    """Protocol for sending transactional account-recovery emails."""

    def send_password_reset_email(self, to_email: str, reset_token: str) -> bool: ...

    def send_username_reminder_email(self, to_email: str, username: str) -> bool: ...


class FakeEmailSender:
    """In-memory email sender for automated tests and offline development.

    Captures sent messages in memory without printing or logging sensitive tokens.
    """

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, str]] = []

    def send_password_reset_email(self, to_email: str, reset_token: str) -> bool:
        self.sent_messages.append(
            {
                "kind": "password_reset",
                "to_email": to_email,
                "token": reset_token,
            }
        )
        return True

    def send_username_reminder_email(self, to_email: str, username: str) -> bool:
        self.sent_messages.append(
            {
                "kind": "username_reminder",
                "to_email": to_email,
                "username": username,
            }
        )
        return True

    def clear(self) -> None:
        self.sent_messages.clear()


class SMTPEmailSender:
    """Production SMTP email sender. Never logs reset tokens or credentials."""

    def _send_email(self, to_email: str, subject: str, text_content: str, html_content: str) -> bool:
        smtp_host = os.getenv("SMTP_HOST", SMTP_HOST or "")
        smtp_port = int(os.getenv("SMTP_PORT", str(SMTP_PORT)))
        smtp_user = os.getenv("SMTP_USER", SMTP_USER or "")
        smtp_password = os.getenv("SMTP_PASSWORD", SMTP_PASSWORD or "")
        from_email = os.getenv("SMTP_FROM_EMAIL", smtp_user or SMTP_FROM_EMAIL)
        from_name = os.getenv("SMTP_FROM_NAME", SMTP_FROM_NAME)
        use_tls = os.getenv("SMTP_TLS", "true" if SMTP_TLS else "false").lower() in ("true", "1", "yes")

        if not smtp_host or not smtp_user or not smtp_password:
            logger.warning("[EMAIL SERVICE] SMTP is not configured; email delivery skipped.")
            return False

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_email}>"
        msg["To"] = to_email

        msg.attach(MIMEText(text_content, "plain", "utf-8"))
        msg.attach(MIMEText(html_content, "html", "utf-8"))

        try:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
                if use_tls:
                    server.starttls()
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
            logger.info("[EMAIL SERVICE] Account recovery email dispatched.")
            return True
        except Exception as err:
            logger.error("[EMAIL SERVICE] SMTP delivery failed: %s", type(err).__name__)
            return False

    def send_password_reset_email(self, to_email: str, reset_token: str) -> bool:
        subject = "بازیابی رمز عبور سفره‌یار"
        html_content = f"""
        <!DOCTYPE html>
        <html lang="fa" dir="rtl">
        <head><meta charset="UTF-8"></head>
        <body style="font-family: Tahoma, Arial, sans-serif;">
            <h2>سفره‌یار</h2>
            <p>درخواستی برای بازیابی رمز عبور حساب شما ثبت شده است.</p>
            <p>کد بازیابی شما (معتبر تا ۳۰ دقیقه و یک‌بارمصرف):</p>
            <p style="font-family: monospace; font-weight: bold;">{reset_token}</p>
            <p>اگر شما این درخواست را ثبت نکرده‌اید، این ایمیل را نادیده بگیرید.</p>
        </body>
        </html>
        """
        text_content = (
            "سلام،\n\n"
            f"کد بازیابی رمز عبور شما در سفره‌یار:\n{reset_token}\n\n"
            "این کد تا ۳۰ دقیقه آینده و فقط یک بار معتبر است.\n"
            "اگر شما این درخواست را نداده‌اید، این پیام را نادیده بگیرید."
        )
        return self._send_email(to_email, subject, text_content, html_content)

    def send_username_reminder_email(self, to_email: str, username: str) -> bool:
        subject = "یادآوری نام کاربری (آیدی) سفره‌یار"
        html_content = f"""
        <!DOCTYPE html>
        <html lang="fa" dir="rtl">
        <head><meta charset="UTF-8"></head>
        <body style="font-family: Tahoma, Arial, sans-serif;">
            <h2>سفره‌یار</h2>
            <p>درخواستی برای یادآوری نام کاربری (آیدی) حساب شما ثبت شده است.</p>
            <p>نام کاربری شما: <strong>{username}</strong></p>
        </body>
        </html>
        """
        text_content = (
            "سلام،\n\n"
            f"نام کاربری (آیدی) حساب شما در سفره‌یار:\n{username}\n"
        )
        return self._send_email(to_email, subject, text_content, html_content)


_default_smtp_sender = SMTPEmailSender()
_default_fake_sender = FakeEmailSender()


def get_email_sender() -> EmailSender:
    """FastAPI dependency returning FakeEmailSender in fake mode, otherwise SMTPEmailSender."""
    mode = os.getenv("EMAIL_MODE", "smtp").strip().lower()
    if mode == "fake":
        return _default_fake_sender
    return _default_smtp_sender


def send_password_reset_email(to_email: str, reset_token: str) -> bool:
    """Backward-compatible helper delegating to the configured SMTP sender."""
    return _default_smtp_sender.send_password_reset_email(to_email, reset_token)
