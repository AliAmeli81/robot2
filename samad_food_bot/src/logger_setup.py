"""راه‌اندازی سیستم لاگ‌گذاری.

هم در کنسول و هم در فایل (با تاریخ روز) لاگ می‌گیرد.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path


def setup_logger(log_dir: Path, name: str = "samad_bot") -> logging.Logger:
    """یک لاگر با دو خروجی (فایل + کنسول) می‌سازد.

    Args:
        log_dir: پوشه‌ی ذخیره‌ی فایل لاگ (اگر نباشد ساخته می‌شود).
        name: نام لاگر.

    Returns:
        نمونه‌ی logging.Logger آماده‌ی استفاده.
    """

    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"samad_bot_{datetime.now():%Y-%m-%d}.log"

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    # جلوگیری از افزودن چندباره‌ی handler در اجراهای مکرر
    if logger.handlers:
        return logger

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(fmt)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger
