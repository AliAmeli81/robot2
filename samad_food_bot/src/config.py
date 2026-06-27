"""بارگذاری و اعتبارسنجی تنظیمات و اطلاعات حساس.

این ماژول مسئول خواندن فایل‌های زیر است:
  - .env            : اطلاعات حساس (نام کاربری، رمز، SMTP)
  - config.yaml     : تنظیمات کلی و اولویت غذا
  - selectors.yaml  : سلکتورهای CSS سامانه سماد

همچنین موتور سلکتور چندکاندیدی را پیاده‌سازی می‌کند:
هر کلید سلکتور می‌تواند یک رشته یا لیستی از کاندیدها باشد و
ربات اولین کاندیدی که عنصری پیدا کند را برمی‌گرداند.

دو مسیر برای ساخت FullConfig:
  - load_config()        : از فایل‌های .env و config.yaml (حالت قبلی)
  - from_user_input()    : از ورودی تعاملی کاربر (حالت جدید)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Union

import yaml
from dotenv import load_dotenv

if TYPE_CHECKING:
    from .input_handler import UserInput

# مسیر ریشه‌ی پروژه (پوشه‌ای که src/ در آن قرار دارد)
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# یک سلکتور می‌تواند رشته یا لیست رشته باشد
SelectorLike = Union[str, list[str]]


@dataclass
class SamadCredentials:
    """اطلاعات ورود به سامانه سماد."""

    username: str
    password: str
    url: str


@dataclass
class SmtpConfig:
    """تنظیمات سرور ایمیل."""

    host: str
    port: int
    user: str
    password: str
    notify_email: str


@dataclass
class TimingConfig:
    """تایم‌اوت‌ها و تأخیرها به ثانیه."""

    element_wait: int = 20
    click_delay: float = 0.5
    page_settle: float = 1.5


@dataclass
class VirtualKeyboardConfig:
    """تنظیمات ورود با کیبورد مجازی."""

    enabled: bool = False
    key_selector: str = "div.key[data-value='{char}']"


@dataclass
class AppConfig:
    """تنظیمات کلی ربات."""

    days: list[str]
    meals: list[str]
    headless: bool
    log_dir: Path
    food_priority: dict[str, list[str]]
    fallback_first: str
    timing: TimingConfig
    days_mapping: dict[str, str]
    meals_mapping: dict[str, str]
    virtual_keyboard: VirtualKeyboardConfig
    # اگر کاربر موجودی را دستی وارد کرده باشد، اینجا ذخیره می‌شود
    # None یعنی از سایت خودکار خوانده شود.
    wallet_balance_override: Optional[int] = None
    # بازه‌ی رزرو (برای گزارش)
    reserve_range: str = ""


@dataclass
class FullConfig:
    """کنار هم قرار دادن همه‌ی بخش‌های پیکربندی."""

    samad: SamadCredentials
    smtp: SmtpConfig
    app: AppConfig
    selectors: dict


# ------------------------------------------------------------
# خطاهای پیکربندی
# ------------------------------------------------------------
class ConfigError(Exception):
    """خطای عمومی پیکربندی."""


class SelectorMissingError(ConfigError):
    """وقتی یک سلکتور ضروری تعریف نشده باشد."""


# ------------------------------------------------------------
# کمکی‌ها
# ------------------------------------------------------------
def _load_yaml(path: Path) -> dict:
    """یک فایل YAML را می‌خواند و خطای خوانا در صورت نبود فایل می‌دهد."""

    if not path.exists():
        raise ConfigError(f"فایل پیکربندی پیدا نشد: {path}")
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _as_list(value: SelectorLike) -> list[str]:
    """مقدار سلکتور را به لیست رشته تبدیل می‌کند."""

    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(v) for v in value if v]
    raise ConfigError(f"نوع سلکتور نامعتبر است: {type(value).__name__}")


# ------------------------------------------------------------
# موتور سلکتور چندکاندیدی
# ------------------------------------------------------------
class SelectorEngine:
    """خواندن و قالب‌بندی سلکتورها از دیکشنری selectors.

    پشتیبانی از:
      - رشته یا لیست کاندید (اولین منطبق برمی‌گردد)
      - پیشوند "text:"  → جستجو با متن قابل‌مشاهده
      - پیشوند "xpath:" → XPath
      - placeholderهایی مثل {day} و {meal} و {char}
    """

    TEXT_PREFIX = "text:"
    XPATH_PREFIX = "xpath:"

    def __init__(self, selectors: dict) -> None:
        self._data = selectors or {}

    def get(self, *path: str) -> list[str]:
        """مقدار سلکتور را با مسیر نقطه‌ای برمی‌گرداند (همیشه لیست).

        مثال: get("login", "username")
        اگر نباشد SelectorMissingError می‌دهد.
        """

        node = self._data
        walked: list[str] = []
        for key in path:
            walked.append(key)
            if not isinstance(node, dict) or key not in node:
                raise SelectorMissingError(
                    f"سلکتور پیدا نشد: {' -> '.join(walked)}. "
                    "selectors.yaml را بررسی کنید."
                )
            node = node[key]

        candidates = _as_list(node)
        if not candidates:
            raise SelectorMissingError(
                f"مقدار سلکتور خالی است: {' -> '.join(walked)}"
            )
        return candidates

    def get_optional(self, *path: str) -> list[str]:
        """مانند get ولی اگر نباشد لیست خالی برمی‌گرداند (نه خطا)."""

        try:
            return self.get(*path)
        except SelectorMissingError:
            return []

    def format(self, candidates: list[str], **kwargs) -> list[str]:
        """placeholderهای {x} را در همه‌ی کاندیدها پر می‌کند."""

        result = []
        for cand in candidates:
            try:
                result.append(cand.format(**kwargs))
            except KeyError as exc:
                raise SelectorMissingError(
                    f"placeholder در سلکتور پر نشد: {exc} (سلکتور: {cand!r})"
                ) from exc
        return result

    @staticmethod
    def parse(candidate: str) -> tuple[str, str]:
        """نوع و بدنه‌ی یک سلکتور را تشخیص می‌دهد.

        برمی‌گرداند: (locator_type, value)
        locator_type یکی از: "css", "text", "xpath"
        """

        if candidate.startswith(SelectorEngine.XPATH_PREFIX):
            return "xpath", candidate[len(SelectorEngine.XPATH_PREFIX):].strip()
        if candidate.startswith(SelectorEngine.TEXT_PREFIX):
            return "text", candidate[len(SelectorEngine.TEXT_PREFIX):].strip()
        return "css", candidate.strip()


# ------------------------------------------------------------
# خواندن selectors.yaml (مشترک بین دو مسیر)
# ------------------------------------------------------------
def load_selectors(selectors_path: Optional[Path] = None) -> dict:
    """فایل selectors.yaml را می‌خواند."""

    path = selectors_path or (PROJECT_ROOT / "selectors.yaml")
    return _load_yaml(path)


# ------------------------------------------------------------
# مسیر ۱: ساخت FullConfig از ورودی تعاملی کاربر (جدید)
# ------------------------------------------------------------
def from_user_input(usr: "UserInput", selectors: Optional[dict] = None) -> FullConfig:
    """از UserInput (ورودی تعاملی) یک FullConfig می‌سازد.

    Args:
        usr: نمونه‌ی UserInput از input_handler.collect_user_input().
        selectors: دیکشنری سلکتورها. اگر None باشد از selectors.yaml خوانده می‌شود.

    Returns:
        نمونه‌ی FullConfig آماده‌ی استفاده.
    """

    if selectors is None:
        selectors = load_selectors()

    log_dir = PROJECT_ROOT / "logs"

    return FullConfig(
        samad=SamadCredentials(
            username=usr.username,
            password=usr.password,
            url="http://stu.iust.ac.ir/",
        ),
        smtp=SmtpConfig(
            host="smtp.gmail.com",
            port=587,
            user=usr.smtp_user,
            password=usr.smtp_password,
            notify_email=usr.notify_email,
        ),
        app=AppConfig(
            days=usr.reserve_days,
            meals=["breakfast", "lunch", "dinner"],
            headless=usr.headless,
            log_dir=log_dir,
            food_priority=usr.food_priority,
            fallback_first="اولین گزینه موجود",
            timing=TimingConfig(),
            days_mapping={
                "sat": "شنبه", "sun": "یکشنبه", "mon": "دوشنبه",
                "tue": "سه‌شنبه", "wed": "چهارشنبه",
                "thu": "پنجشنبه", "fri": "جمعه",
            },
            meals_mapping={
                "breakfast": "صبحانه", "lunch": "ناهار", "dinner": "شام",
            },
            virtual_keyboard=VirtualKeyboardConfig(),
            wallet_balance_override=usr.wallet_balance,
            reserve_range=f"{usr.start_jalali_str} تا {usr.end_jalali_str}",
        ),
        selectors=selectors,
    )


# ------------------------------------------------------------
# مسیر ۲: بارگذاری کامل از فایل‌ها (حالت قبلی/پشتیبان)
# ------------------------------------------------------------
def load_config() -> FullConfig:
    """تمام تنظیمات را از فایل‌ها بارگذاری و اعتبارسنجی می‌کند.

    این مسیر برای اجرای بدون پرسش مجدد (وقتی .env و config.yaml موجودند)
    استفاده می‌شود.
    """

    # بارگذاری .env از ریشه‌ی پروژه
    load_dotenv(PROJECT_ROOT / ".env")

    username = os.getenv("SAMAD_USERNAME", "").strip()
    password = os.getenv("SAMAD_PASSWORD", "").strip()
    samad_url = os.getenv("SAMAD_URL", "http://stu.iust.ac.ir/").strip()

    if not username or not password:
        raise ConfigError(
            "نام کاربری یا رمز عبور در فایل .env تنظیم نشده است. "
            "فایل .env.example را به .env کپی کرده و مقداردهی کنید."
        )

    # تنظیمات SMTP
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASSWORD") or os.getenv("SMTP_PASS", "")
    smtp_pass = smtp_pass.strip()
    notify_email = os.getenv("NOTIFY_EMAIL", smtp_user).strip()

    # خواندن config.yaml
    raw_cfg = _load_yaml(PROJECT_ROOT / "config.yaml")
    general = raw_cfg.get("general", {})
    food_priority = raw_cfg.get("food_priority", {})
    fallback = raw_cfg.get("fallback", {})
    timing_raw = raw_cfg.get("timing", {})
    vk_raw = raw_cfg.get("virtual_keyboard", {})

    days = general.get("days", ["sat", "sun", "mon", "tue", "wed"])
    meals = general.get("meals", ["breakfast", "lunch", "dinner"])
    headless = bool(general.get("headless", False))
    log_dir_name = general.get("log_dir", "logs")
    fallback_first = fallback.get("select_first_available", "اولین گزینه موجود")

    timing = TimingConfig(
        element_wait=int(timing_raw.get("element_wait", 20)),
        click_delay=float(timing_raw.get("click_delay", 0.5)),
        page_settle=float(timing_raw.get("page_settle", 1.5)),
    )

    days_mapping = raw_cfg.get("days_mapping", {})
    meals_mapping = raw_cfg.get("meals_mapping", {})

    virtual_keyboard = VirtualKeyboardConfig(
        enabled=bool(vk_raw.get("enabled", False)),
        key_selector=vk_raw.get(
            "key_selector", "div.key[data-value='{char}']"
        ),
    )

    # خواندن selectors.yaml
    selectors = load_selectors()

    return FullConfig(
        samad=SamadCredentials(username=username, password=password, url=samad_url),
        smtp=SmtpConfig(
            host=smtp_host,
            port=smtp_port,
            user=smtp_user,
            password=smtp_pass,
            notify_email=notify_email,
        ),
        app=AppConfig(
            days=days,
            meals=meals,
            headless=headless,
            log_dir=(PROJECT_ROOT / log_dir_name),
            food_priority=food_priority,
            fallback_first=fallback_first,
            timing=timing,
            days_mapping=days_mapping,
            meals_mapping=meals_mapping,
            virtual_keyboard=virtual_keyboard,
            wallet_balance_override=None,
            reserve_range="",
        ),
        selectors=selectors,
    )
