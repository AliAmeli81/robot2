"""نقطه‌ی ورود ربات اتوماسیون رزرو غذای سماد (نسخه‌ی تعاملی).

جریان اصلی:
  1) راه‌اندازی لاگر
  2) دریافت اطلاعات از کاربر (CLI) — یا بارگذاری از .env با فلگ --no-input
  3) ساخت config.yaml برای اجراهای بعدی (اختیاری)
  4) اجرای رزرو
  5) تولید گزارش نهایی (متنی + HTML) و ایمیل هشدار در صورت نیاز

استفاده:
    python main.py                # حالت تعاملی: اطلاعات را می‌پرسد
    python main.py --no-input     # حالت خودکار: از .env و config.yaml می‌خواند
    python main.py --no-save      # config.yaml را بازنویسی نکند
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.config import PROJECT_ROOT, FullConfig, from_user_input, load_config
from src.config_builder import save_config_file
from src.input_handler import InputCancelledError, collect_user_input
from src.logger_setup import setup_logger
from src.reserver import FoodReserver


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """آرگومان‌های خط فرمان را پردازش می‌کند."""

    parser = argparse.ArgumentParser(
        description="ربات اتوماسیون رزرو غذای سماد",
    )
    parser.add_argument(
        "--no-input",
        action="store_true",
        help="حالت خودکار: از کاربر اطلاعاتی نپرسد و از .env و config.yaml بخواند.",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="فایل config.yaml را با اطلاعات واردشده بازنویسی نکند.",
    )
    return parser.parse_args(argv)


def _get_config_interactive() -> FullConfig:
    """حالت تعاملی: از کاربر اطلاعات می‌گیرد و FullConfig می‌سازد."""

    env_path = PROJECT_ROOT / ".env"
    usr = collect_user_input(env_path=str(env_path))
    return from_user_input(usr)


def _get_config_automatic() -> FullConfig:
    """حالت خودکار: از .env و config.yaml بارگذاری می‌کند."""

    return load_config()


def main(argv: list[str] | None = None) -> int:
    """تابع اصلی؛ کد خروج به‌صورت int برمی‌گردد."""

    args = _parse_args(argv)

    # برای حالت تعاملی، لاگر را زودتر راه‌اندازی می‌کنیم تا خطاهای
    # ورود را هم ثبت کند. برای حالت خودکار، load_config ممکن است
    # قبل از لاگر خطا بدهد پس آن را جدا مدیریت می‌کنیم.
    logger = setup_logger(PROJECT_ROOT / "logs")
    logger.info("=" * 50)
    logger.info("شروع ربات رزرو غذای سماد")

    # 1) دریافت/بارگذاری پیکربندی
    cfg: FullConfig
    try:
        if args.no_input:
            logger.info("حالت خودکار: بارگذاری از .env و config.yaml")
            cfg = _get_config_automatic()
        else:
            logger.info("حالت تعاملی: دریافت اطلاعات از کاربر")
            cfg = _get_config_interactive()
    except InputCancelledError as exc:
        logger.info("کاربر اجرا را لغو کرد: %s", exc)
        print(f"\nℹ️ اجرا لغو شد: {exc}")
        return 130  # کد خروج استاندارد برای لغو توسط کاربر
    except Exception as exc:  # noqa: BLE001
        logger.error("خطا در دریافت/بارگذاری پیکربندی: %s", exc, exc_info=True)
        print(f"\n❌ خطا: {exc}", file=sys.stderr)
        return 2

    # 2) ذخیره‌ی config.yaml برای اجراهای بعدی (در حالت تعاملی)
    if not args.no_input and not args.no_save:
        try:
            cfg_path = save_config_file_from_cfg(cfg)
            logger.info("فایل پیکربندی ذخیره شد: %s", cfg_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("ذخیره‌ی config.yaml ناموفق بود: %s", exc)

    # 3) اجرای رزرو
    logger.info("آدرس سامانه: %s", cfg.samad.url)
    logger.info("نام کاربری: %s", cfg.samad.username)
    logger.info("روزهای رزرو: %s", ", ".join(cfg.app.days))
    logger.info("وعده‌ها: %s", ", ".join(cfg.app.meals))

    reserver = FoodReserver(cfg)
    summary = reserver.run()

    # 4) کد خروج
    if summary.payment_done:
        return 0
    if summary.successful_count > 0:
        return 0  # حداقل برخی وعده‌ها رزرو شدند
    return 1


def save_config_file_from_cfg(cfg: FullConfig) -> Path:
    """از روی FullConfig یک config.yaml می‌سازد (برای اجراهای بعدی).

    این تابع UserInput را بازسازی نمی‌کند؛ در عوض مستقیماً از داده‌های
    cfg یک دیکشنری معتبر می‌سازد.
    """

    import yaml
    from datetime import datetime

    config_dict = {
        "general": {
            "days": cfg.app.days,
            "meals": cfg.app.meals,
            "headless": cfg.app.headless,
            "log_dir": "logs",
        },
        "timing": {
            "element_wait": cfg.app.timing.element_wait,
            "click_delay": cfg.app.timing.click_delay,
            "page_settle": cfg.app.timing.page_settle,
        },
        "days_mapping": cfg.app.days_mapping,
        "meals_mapping": cfg.app.meals_mapping,
        "virtual_keyboard": {
            "enabled": cfg.app.virtual_keyboard.enabled,
            "key_selector": cfg.app.virtual_keyboard.key_selector,
        },
        "food_priority": cfg.app.food_priority,
        "fallback": {
            "select_first_available": cfg.app.fallback_first,
        },
        "user_info": {
            "username": cfg.samad.username,
            "notify_email": cfg.smtp.notify_email,
            "reserve_range": cfg.app.reserve_range,
            "wallet_balance": cfg.app.wallet_balance_override,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
    }

    path = PROJECT_ROOT / "config.yaml"
    with path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(
            config_dict,
            fh,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
    return path


if __name__ == "__main__":
    raise SystemExit(main())
