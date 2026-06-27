"""لاگر پیشرفته: علاوه بر لاگ متنی، گزارش HTML با جدول وضعیت رزروها.

گزارش HTML در پوشه‌ی reports/ با تاریخ و زمان اجرا ذخیره می‌شود.
"""

from __future__ import annotations

import html
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from .food_bot import MealResult, ReservationSummary


# ------------------------------------------------------------
# کمکی‌ها
# ------------------------------------------------------------
def _status_badge(success: bool, text: str = "") -> str:
    """یک بَجِ HTML برای وضعیت موفق/ناموفق برمی‌گرداند."""

    if success:
        return f'<span class="badge badge-ok">✓ {text or "موفق"}</span>'
    return f'<span class="badge badge-fail">✗ {text or "ناموفق"}</span>'


def _esc(value) -> str:
    """escape کردن برای جلوگیری از شکستن HTML."""

    return html.escape(str(value)) if value is not None else ""


def _money(value: Optional[int]) -> str:
    """مبلغ را با جداکننده‌ی هزارگان نمایش می‌دهد."""

    if value is None:
        return "—"
    return f"{value:,} تومان"


# ------------------------------------------------------------
# قالب HTML
# ------------------------------------------------------------
_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>گزارش رزرو غذای سماد</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    font-family: 'Segoe UI', Tahoma, sans-serif;
    background: #f4f6f9;
    color: #2c3e50;
    margin: 0;
    padding: 24px;
    line-height: 1.7;
  }}
  .container {{
    max-width: 960px;
    margin: 0 auto;
    background: #fff;
    border-radius: 12px;
    box-shadow: 0 2px 12px rgba(0,0,0,0.08);
    padding: 32px;
  }}
  h1 {{
    color: #1a73e8;
    border-bottom: 3px solid #1a73e8;
    padding-bottom: 12px;
    margin-top: 0;
  }}
  h2 {{
    color: #34495e;
    margin-top: 28px;
  }}
  .summary-cards {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 16px;
    margin: 20px 0;
  }}
  .card {{
    background: #f8f9fc;
    border-right: 4px solid #1a73e8;
    border-radius: 8px;
    padding: 16px;
  }}
  .card .label {{ font-size: 13px; color: #7f8c8d; margin-bottom: 4px; }}
  .card .value {{ font-size: 20px; font-weight: 700; color: #2c3e50; }}
  .card.ok {{ border-right-color: #27ae60; }}
  .card.warn {{ border-right-color: #f39c12; }}
  .card.fail {{ border-right-color: #e74c3c; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 16px 0;
    font-size: 14px;
  }}
  th, td {{
    padding: 10px 12px;
    text-align: right;
    border-bottom: 1px solid #ecf0f1;
  }}
  th {{
    background: #1a73e8;
    color: #fff;
    font-weight: 600;
  }}
  tr:nth-child(even) td {{ background: #fafbfc; }}
  tr:hover td {{ background: #eef5ff; }}
  .badge {{
    display: inline-block;
    padding: 3px 10px;
    border-radius: 12px;
    font-size: 12px;
    font-weight: 600;
  }}
  .badge-ok {{ background: #d4edda; color: #155724; }}
  .badge-fail {{ background: #f8d7da; color: #721c24; }}
  .badge-warn {{ background: #fff3cd; color: #856404; }}
  .error-box {{
    background: #fdecea;
    border: 1px solid #e74c3c;
    border-radius: 8px;
    padding: 12px 16px;
    margin: 16px 0;
    color: #c0392b;
  }}
  .footer {{
    margin-top: 32px;
    padding-top: 16px;
    border-top: 1px solid #ecf0f1;
    font-size: 12px;
    color: #95a5a6;
    text-align: center;
  }}
</style>
</head>
<body>
<div class="container">
  <h1>🍽️ گزارش رزرو غذای سماد</h1>

  <div class="summary-cards">
    <div class="card {login_class}">
      <div class="label">ورود به سامانه</div>
      <div class="value">{login_status}</div>
    </div>
    <div class="card {meals_class}">
      <div class="label">وعده‌های موفق</div>
      <div class="value">{successful_count} از {total_count}</div>
    </div>
    <div class="card {wallet_class}">
      <div class="label">موجودی کیف پول</div>
      <div class="value">{wallet_balance}</div>
    </div>
    <div class="card {pay_class}">
      <div class="label">پرداخت نهایی</div>
      <div class="value">{pay_status}</div>
    </div>
  </div>

  {error_section}

  <h2>📋 جزئیات وعده‌های رزرو‌شده</h2>
  <table>
    <thead>
      <tr>
        <th>#</th>
        <th>روز</th>
        <th>وعده</th>
        <th>غذا</th>
        <th>قیمت</th>
        <th>وضعیت</th>
      </tr>
    </thead>
    <tbody>
      {rows}
    </tbody>
  </table>

  <h2>💰 خلاصه‌ی مالی</h2>
  <table>
    <tr><th>موجودی کیف پول</th><td>{wallet_balance}</td></tr>
    <tr><th>مجموع قابل پرداخت</th><td>{total_cost}</td></tr>
    <tr><th>مانده پس از پرداخت</th><td>{remaining}</td></tr>
  </table>

  <div class="footer">
    این گزارش توسط ربات رزرو غذای سماد تولید شده است.<br>
    زمان تولید: {generated_at}
  </div>
</div>
</body>
</html>
"""


# ------------------------------------------------------------
# کلاس گزارش‌ساز
# ------------------------------------------------------------
class AdvancedReporter:
    """ساخت گزارش HTML از خلاصه‌ی رزرو."""

    def __init__(self, report_dir: Path) -> None:
        self.report_dir = Path(report_dir)
        self.report_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self,
        summary: ReservationSummary,
        username: str = "",
        reserve_range: str = "",
    ) -> Path:
        """گزارش HTML را از خلاصه‌ی رزرو تولید و ذخیره می‌کند.

        Returns:
            مسیر فایل HTML ذخیره‌شده.
        """

        logger = logging.getLogger("samad_bot")

        # ردیف‌های جدول وعده‌ها
        rows_html = []
        for idx, m in enumerate(summary.meals, start=1):
            rows_html.append(
                "<tr>"
                f"<td>{idx}</td>"
                f"<td>{_esc(m.day)}</td>"
                f"<td>{_esc(m.meal)}</td>"
                f"<td>{_esc(m.food_name) if m.success else _esc(m.error) or '—'}</td>"
                f"<td>{_money(m.price) if m.success else '—'}</td>"
                f"<td>{_status_badge(m.success)}</td>"
                "</tr>"
            )
        rows = "\n      ".join(rows_html) if rows_html else (
            '<tr><td colspan="6" style="text-align:center;color:#95a5a6;">'
            "وعده‌ای ثبت نشده است.</td></tr>"
        )

        # کارت‌های خلاصه و کلاس‌های رنگی
        login_class = "ok" if summary.login_ok else "fail"
        login_status = "موفق" if summary.login_ok else "ناموفق"

        meals_class = "ok" if summary.successful_count == len(summary.meals) and len(summary.meals) > 0 else (
            "warn" if summary.successful_count > 0 else "fail"
        )

        wallet_class = "ok"
        if summary.wallet_balance is not None and summary.total_cost is not None:
            if summary.wallet_balance < summary.total_cost:
                wallet_class = "fail"

        pay_class = "ok" if summary.payment_done else "fail"
        pay_status = "انجام شد" if summary.payment_done else "انجام نشد"

        # مانده
        if summary.wallet_balance is not None and summary.total_cost is not None:
            remaining = _money(summary.wallet_balance - summary.total_cost)
        else:
            remaining = "—"

        # بخش خطا
        if summary.error:
            error_section = (
                '<div class="error-box"><strong>⚠️ خطا:</strong> '
                f"{_esc(summary.error)}</div>"
            )
        else:
            error_section = ""

        html_content = _HTML_TEMPLATE.format(
            login_class=login_class,
            login_status=login_status,
            meals_class=meals_class,
            successful_count=summary.successful_count,
            total_count=len(summary.meals),
            wallet_class=wallet_class,
            wallet_balance=_money(summary.wallet_balance),
            pay_class=pay_class,
            pay_status=pay_status,
            error_section=error_section,
            rows=rows,
            total_cost=_money(summary.total_cost),
            remaining=remaining,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

        # نام فایل با تاریخ و زمان
        fname = f"report_{datetime.now():%Y-%m-%d_%H-%M-%S}.html"
        report_path = self.report_dir / fname
        report_path.write_text(html_content, encoding="utf-8")

        logger.info("گزارش HTML در %s ذخیره شد.", report_path)
        return report_path
