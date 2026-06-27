"""ساخت و مدیریت مرورگر کروم با Selenium.

از webdriver-manager برای دانلود خودکار نسخه‌ی مناسب ChromeDriver استفاده می‌کند.
"""

from __future__ import annotations

import logging

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager


def create_driver(headless: bool = False):
    """یک نمونه‌ی Chrome آماده‌ی کار برمی‌گرداند.

    Args:
        headless: اگر True باشد، مرورگر بدون پنجره اجرا می‌شود.

    Returns:
        selenium.webdriver.Chrome
    """

    logger = logging.getLogger("samad_bot")
    options = Options()

    if headless:
        options.add_argument("--headless=new")

    # تنظیمات پایداری برای اجرای خودکار
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1280,1000")
    options.add_argument(
        "--disable-blink-features=AutomationControlled"
    )  # کمتر شدن ریسک تشخیص ربات
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    logger.info("در حال آماده‌سازی ChromeDriver (دانلود خودکار در صورت نیاز)...")
    service = ChromeService(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    driver.set_page_load_timeout(60)

    logger.info("مرورگر کروم راه‌اندازی شد (headless=%s).", headless)
    return driver


def make_wait(driver, timeout: int = 20):
    """یک WebDriverWait با تایم‌اوت پیش‌فرض برمی‌گرداند."""

    return WebDriverWait(driver, timeout)
