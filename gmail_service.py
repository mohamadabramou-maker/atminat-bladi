import os
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

LOG_DIR = Path("logs")
OUTBOX_LOG = LOG_DIR / "gmail_outbox.log"


def _clean_env(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().replace("\u200b", "")


def _log_fallback(to_email: str, subject: str, body: str, error_reason: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = (
        f"\n{'=' * 50}\n"
        f"[{timestamp}] FALLBACK OTP LOG\n"
        f"TO: {to_email}\n"
        f"SUBJECT: {subject}\n"
        f"ERROR: {error_reason}\n"
        f"BODY:\n{body}\n"
        f"{'=' * 50}\n"
    )
    with OUTBOX_LOG.open("a", encoding="utf-8") as f:
        f.write(entry)


def send_otp_email(to_email: str, otp_code: str, app_name: str = "أثمنة بلادي") -> tuple[bool, str]:
    """
    كيصيفط كود OTP لـ Gmail عبر 465 SSL ثم 587 STARTTLS.
    إلا فشل الإرسال، كيسجل الكود فـ logs/gmail_outbox.log باش تقدر تدخل فوراً.
    """
    sender = _clean_env(os.getenv("GMAIL_SENDER"))
    app_password = _clean_env(os.getenv("GMAIL_APP_PASSWORD")).replace(" ", "")
    to_email = _clean_env(to_email)

    subject = f"رمز التحقق الخاص بك - {app_name}"
    body = (
        f"مرحباً،\n\n"
        f"رمز التحقق (OTP) الخاص بك هو:\n"
        f"{otp_code}\n\n"
        f"صالح لمدة محدودة. لا تشارك هذا الرمز مع أي شخص."
    )

    if not sender or not app_password:
        err = "GMAIL_SENDER أو GMAIL_APP_PASSWORD ما مضبوطينش في التيرمينال."
        print(f"[GMAIL ERROR] {err}")
        _log_fallback(to_email, subject, body, err)
        return False, err

    msg = EmailMessage()
    msg["From"] = f"{app_name} <{sender}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    context = ssl.create_default_context()
    errors: list[str] = []

    # المحاولة 1: 465 SSL
    try:
        print(f"[GMAIL] Trying 465 SSL -> {to_email}")
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20, context=context) as server:
            server.ehlo()
            server.login(sender, app_password)
            server.send_message(msg)
        print("[GMAIL] Sent successfully via 465 SSL")
        return True, "465_SSL"
    except Exception as e:
        err_msg = f"465_SSL failed: {type(e).__name__}: {e}"
        print(f"[GMAIL] {err_msg}")
        errors.append(err_msg)

    # المحاولة 2: 587 STARTTLS
    try:
        print(f"[GMAIL] Trying 587 STARTTLS -> {to_email}")
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(sender, app_password)
            server.send_message(msg)
        print("[GMAIL] Sent successfully via 587 STARTTLS")
        return True, "587_STARTTLS"
    except Exception as e:
        err_msg = f"587_STARTTLS failed: {type(e).__name__}: {e}"
        print(f"[GMAIL] {err_msg}")
        errors.append(err_msg)

    joined = " | ".join(errors)
    _log_fallback(to_email, subject, body, joined)
    return False, joined
