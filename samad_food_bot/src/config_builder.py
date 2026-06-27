"""ساخت فایل config.yaml از اطلاعات واردشده‌ی کاربر.

این ماژول UserInput (از input_handler) را می‌گیرد و یک دیکشنری
مطابق ساختار config.yaml می‌سازد که می‌توان آن را:
  - در فایل config.yaml نوشت (برای اجرای مجدد بدون پرسش مجدد)، یا
  - مستقیماً به‌عنوان داده‌ی پیکربندی در حافظه استفاده کرد.
"""

from __future__ import annotations

from pathlib import Path
from typing import Union

import yaml

from .input_handler import DAY_NAMES_FA, MEAL_NAMES_FA, UserInput


def build_config_dict(usr: UserInput) -> dict:
    """از UserInput یک دیکشنری کامل config می‌سازد.

    برمی‌گرداند: دیکشنری مطابق ساختار config.yaml.
    """

    return {
        "general": {
            "days": usr.reserve_days,
            "meals": ["breakfast", "lunch", "dinner"],
            "headless": usr.headless,
            "log_dir": "logs",
        },
        "timing": {
            "element_wait": 20,
            "click_delay": 0.5,
            "page_settle": 1.5,
        },
        "days_mapping": DAY_NAMES_FA,
        "meals_mapping": MEAL_NAMES_FA,
        "virtual_keyboard": {
            "enabled": False,
            "key_selector": "div.key[data-value='{char}']",
        },
        "food_priority": usr.food_priority,
        "fallback": {
            "select_first_available": "اولین گزینه موجود",
        },
        # اطلاعات کاربر برای ردیابی (رمز هرگز ذخیره نمی‌شود)
        "user_info": {
            "username": usr.username,
            "notify_email": usr.notify_email,
            "reserve_start": usr.start_jalali_str,
            "reserve_end": usr.end_jalali_str,
            "include_friday": usr.include_friday,
            "wallet_balance": usr.wallet_balance,  # می‌تواند None باشد
        },
    }


def save_config_file(usr: UserInput, path: Union[str, Path]) -> Path:
    """config.yaml را از اطلاعات کاربر در مسیر داده‌شده می‌نویسد.

    Returns:
        مسیر فایل نوشته‌شده.
    """

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    config_dict = build_config_dict(usr)
    with path.open("w", encoding="utf-8") as fh:
        # allow_unicode=True برای ذخیره‌ی صحیح متن فارسی
        yaml.safe_dump(
            config_dict,
            fh,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
    return path


def build_env_dict(usr: UserInput) -> dict:
    """یک دیکشنری برای محتویات فایل .env از اطلاعات کاربر می‌سازد.

    نکته: این تابع فقط در صورت درخواست صریح کاربر (در main.py) استفاده
    می‌شود تا برای اجراهای بعدی دوباره رمز را نپرسد. رمز عبور در این
    فایل ذخیره می‌شود — هرگز در ریپو قرار نگیرید (.gitignore).
    """

    return {
        "SAMAD_URL": "http://stu.iust.ac.ir/",
        "SAMAD_USERNAME": usr.username,
        "SAMAD_PASSWORD": usr.password,
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": "587",
        "SMTP_USER": usr.smtp_user,
        "SMTP_PASSWORD": usr.smtp_password,
        "NOTIFY_EMAIL": usr.notify_email,
        "RESERVE_START_DAY": usr.start_jalali_str,
        "RESERVE_END_DAY": usr.end_jalali_str,
    }


def save_env_file(usr: UserInput, path: Union[str, Path]) -> Path:
    """فایل .env را از اطلاعات کاربر می‌نویسد (برای اجراهای بعدی).

    هشدار: این فایل حاوی رمز عبور است و هرگز نباید کامیت شود.
    """

    path = Path(path)
    env_dict = build_env_dict(usr)
    lines = []
    for key, value in env_dict.items():
        lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
