"""Transactional verification mail via Resend SMTP or a local Mailpit inbox."""

import smtplib
import ssl
from email.message import EmailMessage
from uuid import uuid4

from app.config import get_settings


def send_code(email: str, purpose: str, code: str, locale: str) -> None:
    settings = get_settings()
    use_resend = settings.smtp_host.casefold() == "smtp.resend.com"
    if not settings.smtp_host or not settings.mail_from:
        raise OSError("SMTP is not configured")
    if use_resend and (settings.smtp_user != "resend" or not settings.smtp_password):
        raise OSError("Resend SMTP credentials are not configured")
    if not settings.smtp_starttls and settings.smtp_host not in {"127.0.0.1", "localhost", "::1"}:
        raise OSError("Remote SMTP requires STARTTLS")
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = email
    if use_resend:
        message["Resend-Idempotency-Key"] = f"lis-verification/{uuid4()}"
    if locale == "en":
        action = "Verify your email" if purpose == "register" else "Reset your password"
        message["Subject"] = f"{action} · LIS Frontier"
        message.set_content(f"{action}\n\n{code}\n\nThis code expires in 10 minutes.")
    else:
        action = "注册验证" if purpose == "register" else "重置密码"
        message["Subject"] = f"{action} · LIS 文献前沿"
        message.set_content(f"{action}验证码\n\n{code}\n\n此验证码 10 分钟内有效。")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)
