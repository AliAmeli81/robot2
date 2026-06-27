"""ارسال ایمیل هشدار از طریق SMTP.

برای جیمیل حتماً از App Password استفاده کنید (نه رمز اصلی حساب).
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from .config import SmtpConfig


def send_alert(smtp_cfg: SmtpConfig, subject: str, body: str) -> bool:
    """یک ایمیل هشدار می‌فرستد.

    Args:
        smtp_cfg: تنظیمات SMTP.
        subject: موضوع ایمیل.
        body: متن ایمیل (می‌تواند چندخطی باشد).

    Returns:
        True در صورت موفقیت، False در صورت بروز خطا.
    """

    logger = logging.getLogger("samad_bot")

    # اگر SMTP تنظیم نشده، فقط لاگ می‌گیریم و برمی‌گردیم.
    if not smtp_cfg.user or not smtp_cfg.password:
        logger.warning(
            "اطلاعات SMTP تنظیم نشده؛ ارسال ایمیل نادیده گرفته شد. "
            "موضوع هشدار: %s", subject
        )
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_cfg.user
    msg["To"] = smtp_cfg.notify_email
    msg.set_content(body)

    try:
        # STARTTLS روی پورت 587 رایج است؛ برای 465 از SMTP_SSL استفاده می‌شود.
        if smtp_cfg.port == 465:
            with smtplib.SMTP_SSL(smtp_cfg.host, smtp_cfg.port, timeout=30) as server:
                server.login(smtp_cfg.user, smtp_cfg.password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_cfg.host, smtp_cfg.port, timeout=30) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_cfg.user, smtp_cfg.password)
                server.send_message(msg)

        logger.info("ایمیل هشدار با موفقیت ارسال شد به: %s", smtp_cfg.notify_email)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("ارسال ایمیل ناموفق بود: %s", exc, exc_info=True)
        return False
