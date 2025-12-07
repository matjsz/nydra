import os
import smtplib
from email.mime.text import MIMEText
from loguru import logger


def send_email(to_email: str, subject: str, body: str):
    host = os.getenv("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    use_tls = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
    from_email = os.getenv("SMTP_FROM", user)

    if not host or not user or not password or not from_email:
        logger.warning("[email] SMTP not configured; skipping email.")
        return

    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = from_email
    msg["To"] = to_email

    try:
        with smtplib.SMTP(host, port, timeout=10) as server:
            if use_tls:
                server.starttls()
            server.login(user, password)
            server.sendmail(from_email, [to_email], msg.as_string())
        logger.info(f"[email] Sent notification to {to_email}")
    except Exception as e:
        logger.warning(f"[email] Failed to send email to {to_email}: {e}")
