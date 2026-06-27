"""منطق اصلی اتوماسیون رزرو غذا در سامانه سماد.

جریان کار:
  1) ورود به حساب کاربری (با پشتیبانی از کیبورد مجازی)
  2) رفتن به بخش رزرو غذا و هفته‌ی آینده
  3) انتخاب غذا برای هر روز/وعده بر اساس اولویت
  4) بررسی موجودی کیف پول در برابر مجموع هزینه
  5) نهایی کردن پرداخت یا ارسال هشدار و خروج

این ماژول از موتور سلکتور چندکاندیدی (SelectorEngine) استفاده می‌کند:
هر کلید می‌تواند چند کاندید داشته باشد و ربات اولین مورد منطبق را امتحان می‌کند.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Optional

from selenium.common.exceptions import (
    NoSuchElementException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC

from .config import (
    ConfigError,
    FullConfig,
    SelectorEngine,
    SelectorMissingError,
)
from .driver import create_driver, make_wait


# ------------------------------------------------------------
# استثناها
# ------------------------------------------------------------
class LoginFailedError(Exception):
    """وقتی ورود به حساب ناموفق باشد."""


class PageLoadError(Exception):
    """وقتی صفحه در زمان مقرر بارگذاری نشود."""


class BotError(Exception):
    """خطای عمومی ربات."""


# ------------------------------------------------------------
# مدل داده برای نتیجه‌ی رزرو
# ------------------------------------------------------------
@dataclass
class MealResult:
    day: str
    meal: str
    success: bool
    food_name: str = ""
    price: int = 0
    error: str = ""


@dataclass
class ReservationSummary:
    """خلاصه‌ی نهایی اجرای ربات."""

    login_ok: bool = False
    meals: list[MealResult] = None  # type: ignore[assignment]
    wallet_balance: Optional[int] = None
    total_cost: Optional[int] = None
    payment_done: bool = False
    error: str = ""

    def __post_init__(self) -> None:
        if self.meals is None:
            self.meals = []

    @property
    def successful_count(self) -> int:
        return sum(1 for m in self.meals if m.success)

    @property
    def insufficient_balance(self) -> bool:
        if self.wallet_balance is None or self.total_cost is None:
            return False
        return self.wallet_balance < self.total_cost


# ------------------------------------------------------------
# کمکی‌ها
# ------------------------------------------------------------
def _to_int(text: Optional[str]) -> int:
    """متن فارسی/عربی عدد را به int تبدیل می‌کند.

    کاراکترهای جداکننده‌ی هزارگان و ارقام فارسی/عربی را مدیریت می‌کند.
    """

    if not text:
        return 0
    persian = "۰۱۲۳۴۵۶۷۸۹"
    arabic = "٠١٢٣٤٥٦٧٨٩"
    cleaned = text.strip()
    for i, ch in enumerate(persian):
        cleaned = cleaned.replace(ch, str(i))
    for i, ch in enumerate(arabic):
        cleaned = cleaned.replace(ch, str(i))
    # حذف هر چیزی جز رقم
    digits = "".join(c for c in cleaned if c.isdigit())
    return int(digits) if digits else 0


# ------------------------------------------------------------
# ربات
# ------------------------------------------------------------
class FoodReservationBot:
    """ربات رزرو غذا."""

    def __init__(self, cfg: FullConfig) -> None:
        """
        Args:
            cfg: نمونه‌ی FullConfig از src.config.load_config().
        """

        self.cfg = cfg
        self.logger = logging.getLogger("samad_bot")
        self.sel = SelectorEngine(cfg.selectors)
        self.driver: Optional[WebDriver] = None
        self.wait = None
        self.summary = ReservationSummary()

    # ----------------------------------------------------------
    # چرخه‌ی عمر
    # ----------------------------------------------------------
    def run(self) -> ReservationSummary:
        """اجرای کامل جریان رزرو و برگرداندن خلاصه."""

        try:
            self._setup()
            self._login()
            self.summary.login_ok = True
            self._navigate_to_food()
            self._go_next_week()
            self._reserve_all_meals()
            self._read_wallet_and_total()
            self._finalize_payment()
        except (LoginFailedError, PageLoadError, SelectorMissingError, ConfigError) as exc:
            self.summary.error = str(exc)
            self.logger.error("خطای حیاتی: %s", exc, exc_info=True)
        except Exception as exc:  # noqa: BLE001
            self.summary.error = f"خطای پیش‌بینی‌نشده: {exc}"
            self.logger.error("خطای پیش‌بینی‌نشده: %s", exc, exc_info=True)
        finally:
            self._teardown()
        return self.summary

    def _setup(self) -> None:
        self.driver = create_driver(headless=self.cfg.app.headless)
        self.wait = make_wait(self.driver, timeout=self.cfg.app.timing.element_wait)

    def _teardown(self) -> None:
        if self.driver:
            try:
                self.driver.quit()
            except Exception:  # noqa: BLE001
                pass
            self.logger.info("مرورگر بسته شد.")

    # ----------------------------------------------------------
    # کمکی‌های سلکتور و تعامل
    # ----------------------------------------------------------
    def _wait_sec(self, seconds: float) -> None:
        """تأخیر کوتاه برای پایداری."""

        if seconds > 0:
            time.sleep(seconds)

    def _goto(self, url: str) -> None:
        self.logger.info("باز کردن آدرس: %s", url)
        try:
            self.driver.get(url)
        except TimeoutException as exc:
            raise PageLoadError(f"صفحه بارگذاری نشد: {url}") from exc
        self._wait_sec(self.cfg.app.timing.page_settle)

    def _format_selectors(self, key_path, **kwargs) -> list[str]:
        """کاندیدهای یک سلکتور را با placeholderها پر می‌کند."""

        candidates = self.sel.get(*key_path)
        return self.sel.format(candidates, **kwargs)

    def _find_first(self, key_path, **kwargs) -> Optional[WebElement]:
        """اولین کاندیدی که عنصری پیدا کند را برمی‌گرداند (یا None).

        از موتور چندکاندیدی و پشتیبانی text:/xpath: استفاده می‌کند.
        """

        try:
            candidates = self.sel.get(*key_path)
        except SelectorMissingError:
            return None

        formatted = self.sel.format(candidates, **kwargs) if kwargs else candidates

        for cand in formatted:
            loc_type, value = SelectorEngine.parse(cand)
            element = self._locate_one(loc_type, value)
            if element is not None:
                return element
        return None

    def _locate_one(self, loc_type: str, value: str) -> Optional[WebElement]:
        """یک عنصر را با نوع locator پیدا می‌کند (بدون انتظار)."""

        try:
            if loc_type == "css":
                return self.driver.find_element(By.CSS_SELECTOR, value)
            if loc_type == "xpath":
                return self.driver.find_element(By.XPATH, value)
            if loc_type == "text":
                # جستجوی متن فارسی با XPath (شامل بودن متن)
                xpath = (
                    f"//*[normalize-space(text())"
                    f"[contains(.,'{value}')]]"
                )
                return self.driver.find_element(By.XPATH, xpath)
        except NoSuchElementException:
            return None
        except WebDriverException:
            return None
        return None

    def _wait_first_visible(self, key_path, **kwargs) -> WebElement:
        """منتظر می‌ماند تا یکی از کاندیدها قابل‌مشاهده شود.

        اگر هیچ‌کدام ظاهر نشد، TimeoutException به‌عنوان PageLoadError.
        """

        candidates = self.sel.get(*key_path)
        formatted = self.sel.format(candidates, **kwargs) if kwargs else candidates
        deadline = time.time() + self.cfg.app.timing.element_wait

        while time.time() < deadline:
            for cand in formatted:
                element = self._locate_one(*SelectorEngine.parse(cand))
                if element is not None and element.is_displayed():
                    return element
            time.sleep(0.3)

        raise PageLoadError(
            f"هیچ کاندیدی قابل‌مشاهده نشد: {key_path}"
        )

    def _click_when_clickable(self, key_path, label: str, **kwargs) -> None:
        """منتظر می‌ماند و روی اولین کاندیدِ قابل‌کلیک کلیک می‌کند."""

        try:
            element = self._wait_first_visible(key_path, **kwargs)
        except PageLoadError as exc:
            raise PageLoadError(f"دکمه/لینک قابل کلیک نبود: {label} ({exc})") from exc
        try:
            self.driver.execute_script("arguments[0].scrollIntoView(true);", element)
            element.click()
            self.logger.debug("کلیک شد: %s", label)
        except WebDriverException as exc:
            raise PageLoadError(f"کلیک ناموفق بود: {label} ({exc})") from exc
        self._wait_sec(self.cfg.app.timing.click_delay)

    def _is_displayed(self, key_path, **kwargs) -> bool:
        try:
            element = self._find_first(key_path, **kwargs)
            return element is not None and element.is_displayed()
        except (SelectorMissingError, PageLoadError):
            return False

    # ----------------------------------------------------------
    # مراحل اصلی
    # ----------------------------------------------------------
    def _login(self) -> None:
        """ورود به سامانه سماد."""

        self.logger.info("شروع فرایند ورود به سامانه سماد...")
        self._goto(self.cfg.samad.url)

        # نام کاربری (تایپ مستقیم)
        try:
            user_el = self._wait_first_visible(("login", "username"))
        except PageLoadError as exc:
            raise LoginFailedError(
                "فیلد نام کاربری پیدا نشد. صفحه‌ی لاگین بررسی شود."
            ) from exc
        user_el.clear()
        user_el.send_keys(self.cfg.samad.username)
        self.logger.info("نام کاربری وارد شد.")

        # رمز عبور: مستقیم یا کیبورد مجازی
        if self.cfg.app.virtual_keyboard.enabled:
            self._enter_password_virtual()
        else:
            try:
                pass_el = self._wait_first_visible(("login", "password"))
            except PageLoadError as exc:
                raise LoginFailedError(
                    "فیلد رمز عبور پیدا نشد."
                ) from exc
            pass_el.clear()
            pass_el.send_keys(self.cfg.samad.password)
            self.logger.info("رمز عبور (تایپ مستقیم) وارد شد.")

        # کلیک روی دکمه‌ی ورود
        self._click_when_clickable(("login", "submit"), "دکمه‌ی ورود")

        # بررسی موفقیت/شکست لاگین
        self._wait_sec(2)
        if self._is_displayed(("login", "login_error")):
            err_el = self._find_first(("login", "login_error"))
            err_text = err_el.text.strip() if err_el else "خطای نامشخص"
            raise LoginFailedError(f"لاگین ناموفق بود: {err_text}")

        # بررسی نشانه‌ی موفقیت
        try:
            self._wait_first_visible(("login", "login_success_indicator"))
            self.logger.info("ورود به سامانه با موفقیت انجام شد.")
        except PageLoadError as exc:
            raise LoginFailedError(
                "بعد از لاگین، نشانه‌ی ورود موفق پیدا نشد. "
                "ممکن است نام کاربری/رمز اشتباه باشد یا کپچا لازم باشد."
            ) from exc

    def _enter_password_virtual(self) -> None:
        """وارد کردن رمز با کلیک روی کیبورد مجازی."""

        self.logger.info("استفاده از کیبورد مجازی برای ورود رمز...")
        # ابتدا فیلد رمز را فوکوس می‌کنیم (در صورت وجود)
        pass_el = self._find_first(("login", "password"))
        if pass_el:
            try:
                pass_el.click()
            except WebDriverException:
                pass

        key_tpl = self.cfg.app.virtual_keyboard.key_selector
        for char in self.cfg.samad.password:
            candidates = self.sel.format([key_tpl], char=char)
            clicked = False
            for cand in candidates:
                loc_type, value = SelectorEngine.parse(cand)
                btn = self._locate_one(loc_type, value)
                if btn and btn.is_displayed():
                    try:
                        btn.click()
                        clicked = True
                        break
                    except WebDriverException:
                        continue
            if not clicked:
                raise LoginFailedError(
                    f"کلید کیبورد مجازی برای کاراکتر پیدا نشد: {char!r}"
                )
            self._wait_sec(self.cfg.app.timing.click_delay)
        self.logger.info("رمز با کیبورد مجازی وارد شد.")

    def _navigate_to_food(self) -> None:
        """رفتن به بخش رزرو غذا."""

        self.logger.info("رفتن به بخش رزرو غذا...")

        # اگر آدرس مستقیم تعریف شده از آن استفاده می‌کنیم
        try:
            food_url = self.sel.get("navigation", "food_url")
            food_url = food_url[0] if food_url else ""
        except SelectorMissingError:
            food_url = ""
        if food_url:
            self._goto(food_url)
            return

        link_label = ("navigation", "food_link")
        if not self.sel.get_optional(*link_label):
            raise PageLoadError(
                "لینک ورود به بخش غذا تعریف نشده. "
                "selectors.yaml بخش navigation.food_link را تنظیم کنید."
            )
        self._click_when_clickable(link_label, "لینک رزرو غذا")

    def _go_next_week(self) -> None:
        """رفتن به هفته‌ی آینده (در صورت وجود دکمه)."""

        next_key = ("food_page", "next_week_button")
        if not self.sel.get_optional(*next_key):
            self.logger.info("دکمه‌ی هفته‌ی آینده تعریف نشده؛ این مرحله رد می‌شود.")
            return

        btn = self._find_first(*next_key)
        if btn and btn.is_displayed():
            try:
                btn.click()
                self.logger.info("به هفته‌ی آینده رفتیم.")
                self._wait_sec(self.cfg.app.timing.page_settle)
            except WebDriverException as exc:
                self.logger.warning("کلیک روی هفته‌ی آینده ناموفق بود: %s", exc)
        else:
            self.logger.info(
                "دکمه‌ی هفته‌ی آینده ظاهر نشد (شاید از قبل در هفته‌ی آینده هستیم)."
            )

    def _reserve_all_meals(self) -> None:
        """حلقه روی همه‌ی روزها و وعده‌ها و انتخاب غذا."""

        for day in self.cfg.app.days:
            for meal in self.cfg.app.meals:
                result = self._reserve_one(day, meal)
                self.summary.meals.append(result)

    def _reserve_one(self, day: str, meal: str) -> MealResult:
        """انتخاب غذا برای یک روز و وعده‌ی خاص."""

        self.logger.info("انتخاب غذا: روز=%s، وعده=%s", day, meal)
        result = MealResult(day=day, meal=meal, success=False)

        try:
            # انتخاب تب روز
            day_fa = self.cfg.app.days_mapping.get(day, day)
            self._click_when_clickable(
                ("food_page", "day_tab"),
                f"تب روز {day}",
                day=day, day_fa=day_fa,
            )

            # انتخاب تب وعده
            meal_fa = self.cfg.app.meals_mapping.get(meal, meal)
            self._click_when_clickable(
                ("food_page", "meal_tab"),
                f"تب وعده {meal}",
                meal=meal, meal_fa=meal_fa,
            )
            self._wait_sec(self.cfg.app.timing.page_settle)

            # پیدا کردن گزینه‌های غذا
            items = self._collect_food_items()
            if not items:
                result.error = "گزینه‌ی غذایی پیدا نشد."
                self.logger.warning(result.error)
                return result

            # اعمال اولویت
            chosen = self._choose_by_priority(meal, items)
            if chosen is None:
                result.error = "هیچ غذایی مطابق با اولویت یا فالبک پیدا نشد."
                self.logger.warning("%s (%s/%s)", result.error, day, meal)
                return result

            name, opt, price = chosen
            self._select_food_option(opt)

            # اگر دکمه‌ی تأیید وعده وجود دارد کلیک کن
            confirm_key = ("food_page", "meal_confirm_button")
            if self.sel.get_optional(*confirm_key):
                confirm = self._find_first(*confirm_key)
                if confirm and confirm.is_displayed():
                    try:
                        confirm.click()
                        self._wait_sec(self.cfg.app.timing.click_delay)
                    except WebDriverException:
                        pass

            result.success = True
            result.food_name = name
            result.price = price
            self.logger.info(
                "غذا انتخاب شد: %s (قیمت=%s) برای %s/%s",
                name, price, day, meal,
            )
        except (PageLoadError, SelectorMissingError, ConfigError) as exc:
            result.error = str(exc)
            self.logger.error("خطا در انتخاب غذا %s/%s: %s", day, meal, exc)
        except Exception as exc:  # noqa: BLE001
            result.error = f"خطای غیرمنتظره: {exc}"
            self.logger.error(
                "خطای غیرمنتظره %s/%s: %s", day, meal, exc, exc_info=True
            )

        return result

    def _collect_food_items(self) -> list[tuple[str, WebElement, int]]:
        """همه‌ی گزینه‌های غذای موجود را جمع می‌کند.

        برمی‌گرداند: لیستی از (نام، عنصر، قیمت)
        """

        try:
            candidates = self.sel.get("food_page", "food_item")
        except SelectorMissingError:
            return []

        items: list[tuple[str, WebElement, int]] = []
        for cand in candidates:
            loc_type, value = SelectorEngine.parse(cand)
            elements = self._locate_many(loc_type, value)
            for el in elements:
                name = self._read_subtext(el, ("food_page", "food_name"))
                price = _to_int(self._read_subtext(el, ("food_page", "food_price")))
                if name:
                    items.append((name, el, price))
            if items:
                break  # اولین سلکتور که نتیجه داد کافی است
        return items

    def _locate_many(self, loc_type: str, value: str) -> list[WebElement]:
        """همه‌ی عناصر منطبق را برمی‌گرداند."""

        try:
            if loc_type == "css":
                return self.driver.find_elements(By.CSS_SELECTOR, value)
            if loc_type == "xpath":
                return self.driver.find_elements(By.XPATH, value)
            if loc_type == "text":
                xpath = (
                    f"//*[normalize-space(text())"
                    f"[contains(.,'{value}')]]"
                )
                return self.driver.find_elements(By.XPATH, xpath)
        except WebDriverException:
            return []
        return []

    def _read_subtext(self, parent: WebElement, key_path) -> str:
        """متن یک زیرعنصر (مثل نام/قیمت غذا) را می‌خواند."""

        try:
            candidates = self.sel.get(*key_path)
        except SelectorMissingError:
            return ""
        for cand in candidates:
            loc_type, value = SelectorEngine.parse(cand)
            try:
                if loc_type == "css":
                    el = parent.find_element(By.CSS_SELECTOR, value)
                elif loc_type == "xpath":
                    el = parent.find_element(By.XPATH, value)
                else:  # text
                    el = parent.find_element(
                        By.XPATH,
                        f".//*[normalize-space(text())[contains(.,'{value}')]]",
                    )
                text = el.text.strip()
                if text:
                    return text
            except (NoSuchElementException, WebDriverException):
                continue
        return ""

    def _select_food_option(self, option_element: WebElement) -> None:
        """گزینه‌ی غذا را انتخاب می‌کند (رادیو/چک‌باکس/دکمه)."""

        try:
            candidates = self.sel.get("food_page", "food_select")
        except SelectorMissingError as exc:
            raise PageLoadError(
                "سلکتور انتخاب غذا تعریف نشده (food_page.food_select)."
            ) from exc

        for cand in candidates:
            loc_type, value = SelectorEngine.parse(cand)
            try:
                if loc_type == "css":
                    target = option_element.find_element(By.CSS_SELECTOR, value)
                elif loc_type == "xpath":
                    target = option_element.find_element(By.XPATH, value)
                else:
                    target = option_element.find_element(
                        By.XPATH,
                        f".//*[normalize-space(text())[contains(.,'{value}')]]",
                    )
                # اگر رادیو/چک‌باکس است و قبلاً انتخاب نشده
                tag = (target.tag_name or "").lower()
                if tag in ("input",):
                    if not target.is_selected():
                        target.click()
                else:
                    target.click()
                self._wait_sec(self.cfg.app.timing.click_delay)
                return
            except (NoSuchElementException, WebDriverException):
                continue

        # فالبک: خود کارت غذا را کلیک کن
        try:
            option_element.click()
        except WebDriverException as exc:
            raise PageLoadError(f"انتخاب غذا ناموفق بود: {exc}") from exc

    def _choose_by_priority(
        self, meal: str, available: list[tuple[str, WebElement, int]]
    ) -> Optional[tuple[str, WebElement, int]]:
        """از میان غذاها، بر اساس food_priority انتخاب می‌کند."""

        priority = self.cfg.app.food_priority.get(meal, [])
        fallback_label = self.cfg.app.fallback_first

        for wanted in priority:
            wanted_clean = wanted.strip()
            # فالبک: اولین گزینه‌ی موجود
            if wanted_clean == fallback_label:
                if available:
                    return available[0]
                continue
            # تطبیق دقیق یا شامل بودن
            for (name, opt, price) in available:
                if wanted_clean and (
                    wanted_clean in name or name in wanted_clean
                ):
                    return (name, opt, price)
        return None

    # ----------------------------------------------------------
    # کیف پول و پرداخت
    # ----------------------------------------------------------
    def _read_wallet_and_total(self) -> None:
        """خواندن موجودی کیف پول و مجموع قابل پرداخت."""

        self.logger.info("بررسی موجودی کیف پول و مجموع هزینه...")

        # موجودی کیف پول
        # اگر کاربر موجودی را دستی وارد کرده، همان مقدار معتبر است؛
        # در غیر این صورت از سایت خوانده می‌شود.
        override = getattr(self.cfg.app, "wallet_balance_override", None)
        if override is not None:
            self.summary.wallet_balance = override
            self.logger.info(
                "موجودی کیف پول (دستی کاربر): %s", self.summary.wallet_balance
            )
        else:
            bal_el = self._find_first(("wallet", "balance_text"))
            if bal_el:
                # موجودی ممکن است در خود عنصر یا در عنصر والد باشد
                balance_text = (
                    bal_el.text.strip()
                    or bal_el.get_attribute("textContent")
                    or ""
                )
                self.summary.wallet_balance = _to_int(balance_text)
                self.logger.info(
                    "موجودی کیف پول (از سایت): %s", self.summary.wallet_balance
                )
            else:
                self.logger.warning(
                    "عنصر موجودی کیف پول پیدا نشد و مقدار دستی هم وارد نشده."
                )

        # مجموع قابل پرداخت
        total_el = self._find_first(("checkout", "total_amount"))
        if total_el:
            total_text = total_el.text.strip() or total_el.get_attribute("textContent") or ""
            self.summary.total_cost = _to_int(total_text)
            self.logger.info("مجموع قابل پرداخت: %s", self.summary.total_cost)
        else:
            # محاسبه‌ی دستی از مجموع قیمت‌های انتخابی
            manual_total = sum(m.price for m in self.summary.meals if m.success)
            self.summary.total_cost = manual_total
            self.logger.info(
                "عنصر مجموع پیدا نشد؛ مجموع دستی از قیمت‌ها: %s", manual_total
            )

    def _finalize_payment(self) -> None:
        """بررسی کفایت موجودی و نهایی کردن یا لغو پرداخت."""

        # اگر هیچ غذایی انتخاب نشده، پرداختی نیست
        if self.summary.successful_count == 0:
            self.logger.warning("هیچ غذایی انتخاب نشد؛ پرداخت انجام نمی‌شود.")
            self.summary.error = "هیچ وعده‌ای انتخاب نشد."
            return

        if self.summary.insufficient_balance:
            self.logger.error(
                "موجودی کافی نیست. موجودی=%s، لازم=%s",
                self.summary.wallet_balance, self.summary.total_cost,
            )
            self.summary.payment_done = False
            return

        # موجودی کافی است -> پرداخت
        self.logger.info("موجودی کافی است؛ در حال نهایی کردن پرداخت...")
        try:
            self._click_when_clickable(("checkout", "pay_button"), "دکمه‌ی پرداخت")
            self._wait_sec(self.cfg.app.timing.page_settle)

            # بررسی پیام موفقیت
            if self.sel.get_optional(("checkout", "success_message")):
                try:
                    self._wait_first_visible(("checkout", "success_message"))
                    self.summary.payment_done = True
                    self.logger.info("پرداخت با موفقیت نهایی شد.")
                except PageLoadError:
                    self.logger.warning(
                        "پیام موفقیت پیدا نشد، اما دکمه‌ی پرداخت کلیک شد."
                    )
                    self.summary.payment_done = True
            else:
                self.summary.payment_done = True
                self.logger.info("دکمه‌ی پرداخت کلیک شد (سلکتور موفقیت تعریف نشده).")
        except (PageLoadError, SelectorMissingError, ConfigError) as exc:
            self.summary.error = f"خطا در پرداخت: {exc}"
            self.logger.error("خطا در نهایی کردن پرداخت: %s", exc, exc_info=True)
