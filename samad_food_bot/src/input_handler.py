"""دریافت تعاملی اطلاعات از کاربر در خط فرمان (CLI).

این ماژول همه‌ی اطلاعات لازم برای رزرو را از کاربر می‌گیرد:
  - نام کاربری سماد
  - رمز عبور (با getpass، بدون نمایش)
  - ایمیل هشدار (با اعتبارسنجی regex)
  - تاریخ شروع و پایان رزرو (شمسی، مثل 1405/04/06)
  - آیا جمعه هم رزرو شود؟
  - اولویت غذا برای هر وعده
  - موجودی کیف پول (یا خودکار)
  - حالت اجرا (headless / دیباگ)

اگر کاربر ورودی اشتباه بدهد، خطای واضح نشان داده و دوباره می‌پرسد.
همچنین اگر فایل .env موجود باشد و مقداری داشته باشد، به‌عنوان مقدار
پیش‌فرض (default) به کاربر نشان داده می‌شود تا فقط Enter بزند.
"""

from __future__ import annotations

import getpass
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Optional

try:
    import jdatetime
    _HAS_JDATETIME = True
except ImportError:  # اگر نصب نبود، باز هم کار می‌کند ولی تاریخ شمسی محدود
    _HAS_JDATETIME = False
    jdatetime = None  # type: ignore

from dotenv import load_dotenv


# ------------------------------------------------------------
# ثابت‌ها
# ------------------------------------------------------------
# الگوی ایمیل: شامل چیزی شبیه user@domain.tld
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

# الگوی تاریخ شمسی: YYYY/MM/DD یا YYYY-MM-DD
_JDATE_RE = re.compile(r"^(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})$")

# روزهای هفته به ترتیب فارسی → کلید انگلیسی
DAY_KEYS = ["sat", "sun", "mon", "tue", "wed", "thu", "fri"]
DAY_NAMES_FA = {
    "sat": "شنبه",
    "sun": "یکشنبه",
    "mon": "دوشنبه",
    "tue": "سه‌شنبه",
    "wed": "چهارشنبه",
    "thu": "پنجشنبه",
    "fri": "جمعه",
}

MEAL_KEYS = ["breakfast", "lunch", "dinner"]
MEAL_NAMES_FA = {
    "breakfast": "صبحانه",
    "lunch": "ناهار",
    "dinner": "شام",
}

FALLBACK_LABEL = "اولین گزینه موجود"


# ------------------------------------------------------------
# مدل ورودی کاربر
# ------------------------------------------------------------
@dataclass
class UserInput:
    """همه‌ی اطلاعاتی که از کاربر گرفته می‌شود."""

    username: str
    password: str
    notify_email: str
    smtp_user: str
    smtp_password: str
    reserve_start: date            # تاریخ میلادی شروع
    reserve_end: date              # تاریخ میلادی پایان
    include_friday: bool           # آیا جمعه هم رزرو شود؟
    food_priority: dict[str, list[str]] = field(default_factory=dict)
    wallet_balance: Optional[int] = None  # None یعنی خودکار از سایت خوانده شود
    headless: bool = True
    # لیست روزهای هفته (انگلیسی) که باید رزرو شوند
    reserve_days: list[str] = field(default_factory=list)
    # نمایش تاریخ شمسی برای گزارش
    start_jalali_str: str = ""
    end_jalali_str: str = ""


# ------------------------------------------------------------
# خطاها
# ------------------------------------------------------------
class InputCancelledError(Exception):
    """وقتی کاربر ورود را لغو کند (مثلاً خالی بگذارد)."""


# ------------------------------------------------------------
# کمکی‌های پرسش
# ------------------------------------------------------------
def _ask(
    prompt: str,
    default: Optional[str] = None,
    allow_empty: bool = False,
    validator: Optional[Callable[[str], str]] = None,
) -> str:
    """یک سوال متنی می‌پرسد و پاسخ را برمی‌گرداند.

    Args:
        prompt: متن سوال.
        default: مقدار پیش‌فرض (اگر کاربر Enter بزند، این مقدار استفاده می‌شود).
        allow_empty: آیا ورودی خالی مجاز است؟
        validator: تابعی که ورودی را اعتبارسنجی کرده و مقدار نهایی (یا خطا) برمی‌گرداند.
    """

    suffix = ""
    if default is not None and default != "":
        suffix = f" [پیش‌فرض: {default}]"
    while True:
        raw = input(f"{prompt}{suffix}: ").strip()
        if raw == "":
            if default is not None and default != "":
                raw = default
            elif not allow_empty:
                print("  ⚠️ ورودی نمی‌تواند خالی باشد. دوباره تلاش کنید.")
                continue
        if validator is not None:
            try:
                return validator(raw)
            except ValueError as exc:
                print(f"  ⚠️ {exc}")
                continue
        return raw


def _ask_password(prompt: str, allow_empty: bool = False) -> str:
    """رمز عبور را بدون نمایش می‌گیرد (getpass)."""

    while True:
        raw = getpass.getpass(f"{prompt}: ")
        if raw or allow_empty:
            return raw
        print("  ⚠️ ورودی نمی‌تواند خالی باشد. دوباره تلاش کنید.")


def _ask_yes_no(prompt: str, default: bool = False) -> bool:
    """سوال بله/خیر می‌پرسد."""

    hint = "Y/n" if default else "y/N"
    while True:
        raw = input(f"{prompt} ({hint}): ").strip().lower()
        if raw == "":
            return default
        if raw in ("y", "yes", "بله"):
            return True
        if raw in ("n", "no", "خیر"):
            return False
        print("  ⚠️ فقط y یا n وارد کنید.")


# ------------------------------------------------------------
# اعتبارسنجی‌ها
# ------------------------------------------------------------
def _validate_email(value: str) -> str:
    """ایمیل را با regex اعتبارسنجی می‌کند."""

    if not _EMAIL_RE.match(value):
        raise ValueError("فرمت ایمیل نامعتبر است. مثال صحیح: name@gmail.com")
    return value


def _parse_jalali_date(value: str) -> date:
    """یک تاریخ شمسی (مثل 1405/04/06) را به date میلادی تبدیل می‌کند."""

    m = _JDATE_RE.match(value)
    if not m:
        raise ValueError(
            "فرمت تاریخ اشتباه است. مثال صحیح: 1405/04/06 یا 1405-4-6"
        )
    jy, jm, jd = (int(x) for x in m.groups())
    if not _HAS_JDATETIME:
        raise ValueError(
            "کتابخانه jdatetime نصب نیست. با «pip install jdatetime» نصبش کنید."
        )
    try:
        jd_obj = jdatetime.date(year=jy, month=jm, day=jd)
    except ValueError as exc:
        raise ValueError(f"تاریخ شمسی نامعتبر است: {exc}") from exc
    return jd_obj.togregorian()


def _validate_wallet(value: str) -> str:
    """موجودی کیف پول را اعتبارسنجی می‌کند (اجازه‌ی عدد فارسی/جداکننده)."""

    persian = "۰۱۲۳۴۵۶۷۸۹"
    cleaned = value.strip()
    for i, ch in enumerate(persian):
        cleaned = cleaned.replace(ch, str(i))
    digits = "".join(c for c in cleaned if c.isdigit())
    if not digits:
        raise ValueError("موجودی باید یک عدد باشد (مثل 120000).")
    return digits  # به‌صورت رشته‌ی عددی برمی‌گردد تا در validator اصلی پردازش شود


# ------------------------------------------------------------
# انتخاب غذا
# ------------------------------------------------------------
def _ask_food_priority() -> dict[str, list[str]]:
    """برای هر وعده، لیست اولویت غذاها را می‌گیرد.

    کاربر می‌تواند نام غذاها را با کاما جدا کند، یا Enter بزند تا
    «اولین گزینه موجود» به‌عنوان فالبک استفاده شود.
    """

    print("\n--- اولویت انتخاب غذا برای هر وعده ---")
    print("نکته: نام غذاها را با کاما جدا کنید (مثلاً: چلو مرغ، ماکارونی).")
    print("اگر چیزی وارد نکنید، از «اولین گزینه موجود» استفاده می‌شود.\n")

    priority: dict[str, list[str]] = {}
    for meal_key in MEAL_KEYS:
        meal_fa = MEAL_NAMES_FA[meal_key]
        raw = input(f"  اولویت {meal_fa} (با کاما جدا کنید): ").strip()
        if raw:
            items = [s.strip() for s in raw.split(",") if s.strip()]
        else:
            items = []
        # همیشه فالبک را در انتها اضافه می‌کنیم
        if FALLBACK_LABEL not in items:
            items.append(FALLBACK_LABEL)
        priority[meal_key] = items
    return priority


# ------------------------------------------------------------
# محاسبه‌ی روزهای هفته بین دو تاریخ
# ------------------------------------------------------------
def _compute_reserve_days(
    start: date, end: date, include_friday: bool
) -> list[str]:
    """روزهای هفته‌ای که در بازه‌ی [start, end] قرار دارند را برمی‌گرداند.

    برمی‌گرداند: لیستی از کلیدهای روز (sat, sun, ...) که حداقل یک‌بار
    در بازه رخ می‌دهند. اگر include_friday=False باشد، جمعه حذف می‌شود.
    """

    if end < start:
        raise ValueError("تاریخ پایان نباید قبل از تاریخ شروع باشد.")

    # weekday() در پایتون: دوشنبه=0 ... یکشنبه=5 ... شنبه=??؟
    # پایتون: Monday=0, Tuesday=1, ..., Sunday=6
    # نگاشت به کلید ما: sat=شنبه
    #   شنبه = Saturday = weekday 5 در jdatetime؟ نه. در date میلادی:
    #   Monday=0 ... Sunday=6  ==>  Saturday=5, Sunday=6
    py_to_key = {
        5: "sat",   # Saturday
        6: "sun",   # Sunday
        0: "mon",   # Monday
        1: "tue",   # Tuesday
        2: "wed",   # Wednesday
        3: "thu",   # Thursday
        4: "fri",   # Friday
    }

    seen: set[str] = set()
    cur = start
    from datetime import timedelta
    while cur <= end:
        key = py_to_key[cur.weekday()]
        seen.add(key)
        cur += timedelta(days=1)

    # مرتب‌سازی بر اساس ترتیب هفته‌ی ما
    ordered = [k for k in DAY_KEYS if k in seen]
    if not include_friday and "fri" in ordered:
        ordered.remove("fri")
    return ordered


# ------------------------------------------------------------
# نمایش خلاصه‌ی ورودی
# ------------------------------------------------------------
def _confirm_input(usr: UserInput) -> bool:
    """خلاصه‌ای از اطلاعات واردشده را نشان داده و تأیید می‌گیرد."""

    print("\n" + "=" * 50)
    print("📋 خلاصه‌ی اطلاعات واردشده:")
    print("=" * 50)
    print(f"  نام کاربری:         {usr.username}")
    print(f"  رمز عبور:           {'*' * len(usr.password)}")
    print(f"  ایمیل هشدار:        {usr.notify_email}")
    print(f"  تاریخ شروع (شمسی):  {usr.start_jalali_str}")
    print(f"  تاریخ پایان (شمسی): {usr.end_jalali_str}")
    print(f"  روزهای رزرو:        {', '.join(DAY_NAMES_FA[d] for d in usr.reserve_days)}")
    print(f"  شامل جمعه:          {'بله' if usr.include_friday else 'خیر'}")
    print(f"  موجودی کیف پول:     {usr.wallet_balance if usr.wallet_balance is not None else 'خواندن خودکار از سایت'}")
    print(f"  حالت اجرا:          {'headless (پس‌زمینه)' if usr.headless else 'با پنجره (دیباگ)'}")
    print("  اولویت غذا:")
    for meal_key in MEAL_KEYS:
        items = usr.food_priority.get(meal_key, [])
        print(f"    {MEAL_NAMES_FA[meal_key]}: {', '.join(items) if items else '(فقط فالبک)'}")
    print("=" * 50)
    return _ask_yes_no("\nآیا اطلاعات بالا صحیح است و رزرو شروع شود؟", default=True)


# ------------------------------------------------------------
# تابع اصلی گرفتن ورودی
# ------------------------------------------------------------
def collect_user_input(env_path: Optional[str] = None) -> UserInput:
    """تمام اطلاعات لازم را از کاربر می‌گیرد.

    Args:
        env_path: مسیر فایل .env (برای خواندن مقادیر پیش‌فرض). اگر None
            باشد، از مسیر پیش‌فرض استفاده می‌شود.

    Returns:
        نمونه‌ی UserInput.

    Raises:
        InputCancelledError: اگر کاربر ورود را لغو کند.
    """

    # خواندن .env برای مقادیر پیش‌فرض (نمایش به کاربر، نه الزام)
    if env_path:
        load_dotenv(env_path)

    default_username = os.getenv("SAMAD_USERNAME", "")
    default_url = os.getenv("SAMAD_URL", "http://stu.iust.ac.ir/")
    default_smtp_user = os.getenv("SMTP_USER", "")
    default_notify = os.getenv("NOTIFY_EMAIL", default_smtp_user)

    print("=" * 50)
    print("🍽️  ربات رزرو غذای سماد — ورود اطلاعات")
    print("=" * 50)
    print("لطفاً اطلاعات زیر را وارد کنید. برای استفاده از مقدار پیش‌فرض")
    print("(که داخل براکت نشان داده شده) فقط Enter بزنید.\n")

    # --- نام کاربری ---
    username = _ask(
        "نام کاربری سماد",
        default=default_username,
        validator=lambda v: v,
    )

    # --- رمز عبور ---
    # اگر در .env موجود بود، اجازه می‌دهیم از همان استفاده شود
    env_pass = os.getenv("SAMAD_PASSWORD", "")
    if env_pass:
        use_env = _ask_yes_no(
            "رمز عبور از فایل .env پیدا شد. از همان استفاده شود؟",
            default=True,
        )
        password = env_pass if use_env else _ask_password("رمز عبور")
    else:
        password = _ask_password("رمز عبور")

    # --- ایمیل هشدار ---
    notify_email = _ask(
        "ایمیل گیرنده‌ی هشدار",
        default=default_notify,
        validator=_validate_email,
    )

    # --- ایمیل ارسال‌کننده + رمز آن ---
    smtp_user = _ask(
        "ایمیل ارسال‌کننده‌ی هشدار (SMTP_USER)",
        default=default_smtp_user,
        validator=_validate_email,
    )
    env_smtp_pass = os.getenv("SMTP_PASSWORD") or os.getenv("SMTP_PASS", "")
    if env_smtp_pass:
        use_env = _ask_yes_no(
            "رمز SMTP از فایل .env پیدا شد. از همان استفاده شود؟",
            default=True,
        )
        smtp_password = env_smtp_pass if use_env else _ask_password("رمز اپ (App Password) ایمیل")
    else:
        smtp_password = _ask_password("رمز اپ (App Password) ایمیل")

    # --- تاریخ شروع و پایان (شمسی) ---
    print("\n--- بازه‌ی رزرو ---")
    print("تاریخ را به‌صورت شمسی وارد کنید، مثلاً: 1405/04/06")
    start_date = _ask(
        "تاریخ شروع (شمسی)",
        default=None,
        validator=_parse_jalali_date,
    )
    end_date = _ask(
        "تاریخ پایان (شمسی)",
        default=None,
        validator=_parse_jalali_date,
    )
    if end_date < start_date:
        raise InputCancelledError("تاریخ پایان نباید قبل از تاریخ شروع باشد.")

    # --- آیا جمعه رزرو شود؟ ---
    include_friday = _ask_yes_no(
        "آیا جمعه هم رزرو شود؟ (معمولاً سلف‌سرویس تعطیل است)",
        default=False,
    )

    # --- محاسبه‌ی روزهای رزرو ---
    reserve_days = _compute_reserve_days(start_date, end_date, include_friday)
    if not reserve_days:
        raise InputCancelledError(
            "در بازه‌ی واردشده هیچ روز قابل‌رزروی وجود ندارد."
        )

    # --- اولویت غذا ---
    food_priority = _ask_food_priority()

    # --- موجودی کیف پول ---
    wallet_str = _ask(
        "موجودی کیف پول (تومان) — برای خواندن خودکار از سایت خالی بگذارید",
        default="",
        allow_empty=True,
        validator=_validate_wallet,
    )
    wallet_balance = int(wallet_str) if wallet_str else None

    # --- حالت اجرا ---
    headless = _ask_yes_no(
        "آیا مرورگر در پس‌زمینه (headless) اجرا شود؟",
        default=True,
    )

    # --- نمایش شمسی برای گزارش ---
    start_jalali = ""
    end_jalali = ""
    if _HAS_JDATETIME:
        try:
            start_jalali = jdatetime.date.fromgregorian(date=start_date).strftime("%Y/%m/%d")
            end_jalali = jdatetime.date.fromgregorian(date=end_date).strftime("%Y/%m/%d")
        except Exception:  # noqa: BLE001
            pass

    usr = UserInput(
        username=username,
        password=password,
        notify_email=notify_email,
        smtp_user=smtp_user,
        smtp_password=smtp_password,
        reserve_start=start_date,
        reserve_end=end_date,
        include_friday=include_friday,
        food_priority=food_priority,
        wallet_balance=wallet_balance,
        headless=headless,
        reserve_days=reserve_days,
        start_jalali_str=start_jalali or start_date.isoformat(),
        end_jalali_str=end_jalali or end_date.isoformat(),
    )

    # تأیید نهایی
    if not _confirm_input(usr):
        raise InputCancelledError("کاربر رزرو را لغو کرد.")

    return usr


def _validate_wallet_int(value: str) -> int:
    """موجودی کیف پول را به int تبدیل می‌کند (برای استفاده‌ی داخلی)."""

    return int(_validate_wallet(value))
