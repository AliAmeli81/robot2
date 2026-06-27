@echo off
REM ============================================================
REM  اسکریپت اجرای ربات سماد برای استفاده در Task Scheduler ویندوز
REM  مسیرها را مطابق سیستم خود تغییر دهید.
REM ============================================================

REM --- مسیر ریشه‌ی پروژه ---
cd /d "C:\Users\Hossein\ZCodeProject\samad_food_bot"

REM --- مسیر پایتون (اگر از venv استفاده می‌کنید، مسیر آن را بگذارید) ---
set PYTHON="C:\Users\Hossein\ZCodeProject\samad_food_bot\venv\Scripts\python.exe"
REM اگر venv ندارید، خط بالا را کامنت و خط پایین را فعال کنید:
REM set PYTHON=python

REM --- حالت اجرا ---
REM   برای اجرای خودکار (زمان‌بندی‌شده) از --no-input استفاده کنید تا
REM   از .env و config.yaml بخواند و از کاربر چیزی نپرسد.
REM   برای اجرای تعاملی (دستی) این فلگ را بردارید.
set MODE=--no-input

REM --- اجرای ربات ---
%PYTHON% main.py %MODE%

REM خروجی برای لاگ زمان‌بندی‌گر
exit /b %ERRORLEVEL%
