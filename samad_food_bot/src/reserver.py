"""ماژول رزروکننده: اجرای کامل جریان رزرو با اطلاعات کاربر.

این ماژول کلاس FoodReservationBot را wrap می‌کند و:
  - رزرو را اجرا می‌کند
  - موجودی کیف پول را (دستی یا خودکار) اعتبارسنجی می‌کند
  - در صورت موجودی ناکافی یا خطا، ایمیل هشدار می‌فرستد
  - گزارش نهایی متنی + HTML تولید می‌کند
  - لاگ کامل می‌نویسد
"""

from __future__ import annotations

import logging
from pathlib import Path

from .advanced_logger import AdvancedReporter
from .config import FullConfig
from .food_bot import FoodReservationBot, ReservationSummary
from .notifier import send_alert
from .input_handler import DAY_NAMES_FA, MEAL_NAMES_FA

# مسیر ریشه‌ی پروژه (پوشه‌ای که src/ در آن قرار دارد)
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class FoodReserver:
    """هماهنگ‌کننده‌ی کامل جریان رزرو."""

    def __init__(self, cfg: FullConfig) -> None:
        """
        Args:
            cfg: نمونه‌ی FullConfig (از from_user_input یا load_config).
        """

        self.cfg = cfg
        self.logger = logging.getLogger("samad_bot")
        self.reporter = AdvancedReporter(PROJECT_ROOT / "reports")
        self.summary: ReservationSummary | None = None

    def run(self) -> ReservationSummary:
        """اجرای رزرو و بازگرداندن خلاصه‌ی نهایی."""

        self.logger.info("=" * 50)
        self.logger.info("شروع جریان رزرو با اطلاعات کاربر")
        if self.cfg.app.reserve_range:
            self.logger.info("بازه‌ی رزرو: %s", self.cfg.app.reserve_range)

        # اجرای ربات
        bot = FoodReservationBot(self.cfg)
        self.summary = bot.run()

        # ارسال ایمیل هشدار در صورت نیاز
        self._maybe_send_alert()

        # تولید گزارش‌ها
        self._generate_reports()

        return self.summary

    # ----------------------------------------------------------
    # ایمیل هشدار
    # ----------------------------------------------------------
    def _maybe_send_alert(self) -> None:
        """در صورت خطا یا موجودی ناکافی، ایمیل هشدار می‌فرستد."""

        if self.summary is None:
            return

        needs_alert = (
            self.summary.error
            or not self.summary.login_ok
            or self.summary.successful_count == 0
            or self.summary.insufficient_balance
            or not self.summary.payment_done
        )

        if not needs_alert:
            self.logger.info("همه چیز موفق بود؛ نیازی به ایمیل هشدار نیست.")
            return

        subject, body = self._build_alert_message()
        self.logger.warning("ارسال ایمیل هشدار: %s", subject)
        send_alert(self.cfg.smtp, subject, body)

    def _build_alert_message(self) -> tuple[str, str]:
        """موضوع و متن ایمیل هشدار را می‌سازد."""

        assert self.summary is not None
        s = self.summary

        lines = [
            "گزارش اجرای ربات رزرو غذای سماد",
            "=" * 40,
            "",
            f"کاربر: {self.cfg.samad.username}",
        ]
        if self.cfg.app.reserve_range:
            lines.append(f"بازه‌ی رزرو: {self.cfg.app.reserve_range}")
        lines.append("")

        if s.error:
            lines.append(f"⚠️ خطا: {s.error}")
            lines.append("")

        lines.append(f"ورود موفق: {'بله' if s.login_ok else 'خیر'}")
        lines.append(f"تعداد وعده‌های موفق: {s.successful_count} از {len(s.meals)}")
        lines.append("")

        if s.meals:
            lines.append("جزئیات وعده‌ها:")
            for m in s.meals:
                mark = "✓" if m.success else "✗"
                day_fa = DAY_NAMES_FA.get(m.day, m.day)
                meal_fa = MEAL_NAMES_FA.get(m.meal, m.meal)
                detail = (
                    f"  {mark} {day_fa} / {meal_fa}: "
                    f"{m.food_name or m.error}"
                )
                lines.append(detail)
            lines.append("")

        lines.append(f"موجودی کیف پول: {s.wallet_balance}")
        lines.append(f"مجموع قابل پرداخت: {s.total_cost}")
        lines.append(f"پرداخت انجام شد: {'بله' if s.payment_done else 'خیر'}")

        # تعیین موضوع
        if not s.login_ok:
            subject = "[سماد] ⚠️ خطا در ورود به سامانه"
        elif s.successful_count == 0:
            subject = "[سماد] ⚠️ هیچ وعده‌ای رزرو نشد"
        elif s.insufficient_balance:
            subject = "[سماد] ⚠️ موجودی کیف پول کافی نیست - نیاز به شارژ"
        elif not s.payment_done:
            subject = "[سماد] ⚠️ پرداخت انجام نشد"
        else:
            subject = "[سماد] ✓ رزرو غذا با موفقیت انجام شد"

        return subject, "\n".join(lines)

    # ----------------------------------------------------------
    # گزارش‌ها
    # ----------------------------------------------------------
    def _generate_reports(self) -> None:
        """گزارش HTML و چاپ خلاصه‌ی نهایی در کنسول/لاگ."""

        if self.summary is None:
            return

        # گزارش HTML
        try:
            report_path = self.reporter.generate(
                self.summary,
                username=self.cfg.samad.username,
                reserve_range=self.cfg.app.reserve_range,
            )
            print(f"\n📄 گزارش HTML ذخیره شد: {report_path}")
        except Exception as exc:  # noqa: BLE001
            self.logger.error("تولید گزارش HTML ناموفق بود: %s", exc, exc_info=True)

        # خلاصه‌ی متنی در کنسول
        self._print_console_summary()

    def _print_console_summary(self) -> None:
        """خلاصه‌ی نهایی رزرو را در کنسول چاپ می‌کند."""

        assert self.summary is not None
        s = self.summary

        print("\n" + "=" * 50)
        print("📊 خلاصه‌ی نهایی رزرو")
        print("=" * 50)

        if s.error:
            print(f"⚠️ خطا: {s.error}")
        print(f"ورود به سامانه: {'✓ موفق' if s.login_ok else '✗ ناموفق'}")
        print(
            f"وعده‌های موفق: {s.successful_count} از {len(s.meals)}"
        )
        print()

        for m in s.meals:
            mark = "✓" if m.success else "✗"
            day_fa = DAY_NAMES_FA.get(m.day, m.day)
            meal_fa = MEAL_NAMES_FA.get(m.meal, m.meal)
            if m.success:
                print(f"  {mark} {meal_fa} {day_fa}: {m.food_name}")
            else:
                print(f"  {mark} {meal_fa} {day_fa}: {m.error}")

        print()
        print(f"موجودی کیف پول:     {s.wallet_balance}")
        print(f"مجموع قابل پرداخت:  {s.total_cost}")
        print(
            f"پرداخت نهایی:       "
            f"{'✓ انجام شد' if s.payment_done else '✗ انجام نشد'}"
        )

        if s.insufficient_balance:
            print()
            print("⚠️ موجودی کیف پول کافی نیست! کیف پول را شارژ کنید.")

        print("=" * 50)
