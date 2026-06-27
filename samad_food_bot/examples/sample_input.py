"""نمونه‌ی کد: نحوه‌ی دادن اطلاعات به ربات بدون پرسش تعاملی.

این فایل نشان می‌دهد چطور می‌توان به‌جای ورودی تعاملی (CLI)، اطلاعات کاربر
را به‌صورت برنامه‌نویسی ساخت و مستقیماً به ربات داد. کاربرد اصلی:
  - اجرای خودکار از Task Scheduler
  - ادغام با برنامه‌ی دیگر
  - تست

نکته: این فقط یک نمونه است. اطلاعات حساس (رمز) را هرگز در کد ننویسید؛
بهتر است از فایل .env یا متغیرهای محیطی استفاده کنید (مانند نمونه‌ی
پایین که از os.environ می‌خواند).
"""

from __future__ import annotations

import os
import sys
from datetime import date

# اضافه کردن ریشه‌ی پروژه به مسیر ایمپورت‌ها
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import from_user_input
from src.input_handler import UserInput
from src.logger_setup import setup_logger
from src.reserver import FoodReserver


def build_sample_user_input() -> UserInput:
    """یک نمونه‌ی UserInput از متغیرهای محیطی می‌سازد.

    متغیرهای مورد نیاز:
        SAMAD_USERNAME, SAMAD_PASSWORD, SMTP_USER, SMTP_PASSWORD, NOTIFY_EMAIL

    تاریخ‌ها به‌صورت پیش‌فرض هفته‌ی آینده را پوشش می‌دهند.
    """

    username = os.environ.get("SAMAD_USERNAME", "")
    password = os.environ.get("SAMAD_PASSWORD", "")
    if not username or not password:
        raise SystemExit(
            "متغیرهای SAMAD_USERNAME و SAMAD_PASSWORD تنظیم نشده‌اند."
        )

    smtp_user = os.environ.get("SMTP_USER", "")
    smtp_password = os.environ.get("SMTP_PASSWORD", "")
    notify_email = os.environ.get("NOTIFY_EMAIL", smtp_user)

    # تاریخ شروع = شنبه‌ی هفته‌ی آینده؛ برای سادگی، از امروز + ۷ روز
    from datetime import timedelta
    start = date.today() + timedelta(days=7)
    end = start + timedelta(days=6)  # یک هفته کامل

    # روزهای رزرو: شنبه تا چهارشنبه (بدون پنجشنبه و جمعه)
    reserve_days = ["sat", "sun", "mon", "tue", "wed"]

    return UserInput(
        username=username,
        password=password,
        notify_email=notify_email,
        smtp_user=smtp_user,
        smtp_password=smtp_password,
        reserve_start=start,
        reserve_end=end,
        include_friday=False,
        food_priority={
            "breakfast": ["نان و پنیر و چای", "املت", "اولین گزینه موجود"],
            "lunch": ["چلو مرغ", "ماکارونی", "اولین گزینه موجود"],
            "dinner": ["خوراک مرغ", "اولین گزینه موجود"],
        },
        wallet_balance=None,  # خودکار از سایت خوانده شود
        headless=True,
        reserve_days=reserve_days,
        start_jalali_str=start.isoformat(),
        end_jalali_str=end.isoformat(),
    )


def main() -> int:
    """اجرای نمونه."""

    # راه‌اندازی لاگر
    logger = setup_logger()

    # ساخت UserInput نمونه
    usr = build_sample_user_input()
    logger.info("نمونه‌ی ورودی ساخته شد: کاربر=%s", usr.username)

    # تبدیل به FullConfig
    cfg = from_user_input(usr)

    # اجرای رزرو
    reserver = FoodReserver(cfg)
    summary = reserver.run()

    # کد خروج
    return 0 if (summary.payment_done or summary.successful_count > 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
