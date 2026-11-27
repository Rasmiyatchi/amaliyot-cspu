"""Email service — SMTP orqali tasdiqlash kodi va vaqtinchalik parolni yuborish."""

from __future__ import annotations

import asyncio
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import logging
import smtplib
import ssl

try:
    from loguru import logger
except ImportError:
    logger = logging.getLogger(__name__)

from app.core.config import settings


def _send_sync(to_email: str, subject: str, html_body: str, text_body: str | None = None) -> bool:
    """Sinxron SMTP yuborish (asyncio.to_thread orqali chaqiriladi)."""
    if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        logger.warning(f"SMTP sozlamalari kiritilmagan, email yuborilmadi: {to_email}")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    from_name = settings.SMTP_FROM_NAME or "CHDPU Amaliyot"
    from_email = settings.SMTP_FROM_EMAIL or settings.SMTP_USER
    msg["From"] = f"{from_name} <{from_email}>"
    msg["To"] = to_email

    if text_body:
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=12)
        if settings.SMTP_TLS:
            context = ssl.create_default_context()
            server.starttls(context=context)
        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(msg)
        server.quit()
        logger.info(f"Email muvaffaqiyatli yuborildi -> {to_email} (Subject: {subject})")
        return True
    except Exception as e:
        logger.error(f"Email yuborishda xatolik ({to_email}): {type(e).__name__}: {e}")
        return False


async def send_email(
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str | None = None,
) -> bool:
    """Asinxron email yuboruvchi yordamchi funksiya."""
    return await asyncio.to_thread(_send_sync, to_email, subject, html_body, text_body)


async def send_verification_email(to_email: str, student_name: str, code: str) -> bool:
    """Email manzilini tasdiqlash uchun 6-xonali kod yuborish (TZ item 3)."""
    subject = f"{code} — CHDPU Amaliyot: Email tasdiqlash kodi"
    text_body = (
        f"Assalomu alaykum, {student_name}!\n\n"
        f"CHDPU Amaliyot platformasida profilingizni tasdiqlash kodingiz: {code}\n\n"
        f"Ushbu kod 10 daqiqa davomida amal qiladi.\n"
        f"Agar siz ushbu so'rovni yubormagan bo'lsangiz, xatni e'tiborsiz qoldiring."
    )
    html_body = f"""<!DOCTYPE html>
<html lang="uz">
<head>
  <meta charset="UTF-8">
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f8fafc; margin: 0; padding: 24px; color: #1e293b; }}
    .container {{ max-width: 520px; margin: 0 auto; background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05); }}
    .header {{ background: #4f46e5; padding: 24px; text-align: center; color: #ffffff; }}
    .header h1 {{ margin: 0; font-size: 20px; font-weight: 600; letter-spacing: -0.025em; }}
    .content {{ padding: 32px 24px; }}
    .greeting {{ font-size: 16px; margin-bottom: 16px; font-weight: 500; }}
    .code-box {{ background: #f1f5f9; border: 2px dashed #cbd5e1; border-radius: 8px; padding: 20px; text-align: center; margin: 24px 0; }}
    .code {{ font-size: 32px; font-weight: 700; letter-spacing: 6px; color: #4f46e5; font-family: monospace; }}
    .note {{ font-size: 13px; color: #64748b; line-height: 1.5; margin-top: 16px; }}
    .footer {{ background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 16px 24px; font-size: 12px; color: #94a3b8; text-align: center; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>CHDPU Amaliyot Platformasi</h1>
    </div>
    <div class="content">
      <div class="greeting">Assalomu alaykum, {student_name}!</div>
      <p style="margin: 0 0 16px; font-size: 14px; color: #334155; line-height: 1.5;">
        Profilingizni to'liq faollashtirish uchun email manzilingizni tasdiqlang. Bir martalik tasdiqlash kodingiz:
      </p>
      <div class="code-box">
        <div class="code">{code}</div>
      </div>
      <div class="note">
        ⏱ <strong>Amal qilish muddati:</strong> 10 daqiqa.<br>
        🔒 Ushbu kodni begona shaxslarga bermang. Agar so'rovni siz yubormagan bo'lsangiz, xatni e'tiborsiz qoldiring.
      </div>
    </div>
    <div class="footer">
      Chirchiq Davlat Pedagogika Universiteti &copy; 2026
    </div>
  </div>
</body>
</html>"""
    return await send_email(to_email, subject, html_body, text_body)


async def send_password_reset_email(to_email: str, student_name: str, temp_password: str) -> bool:
    """Vaqtinchalik bir martalik parol yuborish (TZ item 5/6: 15 daqiqa amal qiladi)."""
    subject = "CHDPU Amaliyot: Parolni tiklash uchun vaqtinchalik parol"
    text_body = (
        f"Assalomu alaykum, {student_name}!\n\n"
        f"Sizning Amaliyot platformasiga kirish uchun vaqtinchalik bir martalik parolingiz: {temp_password}\n\n"
        f"Ushbu parol 15 daqiqa davomida amal qiladi.\n"
        f"Tizimga kirganingizdan so'ng, xavfsizlik nuqtai nazaridan DARHOL yangi doimiy parol o'rnatishingiz shart.\n\n"
        f"Agar siz parolni tiklashni so'ramagan bo'lsangiz, darhol administratorga xabar bering."
    )
    html_body = f"""<!DOCTYPE html>
<html lang="uz">
<head>
  <meta charset="UTF-8">
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f8fafc; margin: 0; padding: 24px; color: #1e293b; }}
    .container {{ max-width: 520px; margin: 0 auto; background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05); }}
    .header {{ background: #0284c7; padding: 24px; text-align: center; color: #ffffff; }}
    .header h1 {{ margin: 0; font-size: 20px; font-weight: 600; letter-spacing: -0.025em; }}
    .content {{ padding: 32px 24px; }}
    .greeting {{ font-size: 16px; margin-bottom: 16px; font-weight: 500; }}
    .pw-box {{ background: #f0f9ff; border: 2px dashed #bae6fd; border-radius: 8px; padding: 20px; text-align: center; margin: 24px 0; }}
    .pw {{ font-size: 26px; font-weight: 700; letter-spacing: 2px; color: #0369a1; font-family: monospace; }}
    .warning {{ background: #fef2f2; border-left: 4px solid #ef4444; padding: 12px 16px; border-radius: 4px; font-size: 13px; color: #991b1b; margin-top: 20px; line-height: 1.5; }}
    .note {{ font-size: 13px; color: #64748b; line-height: 1.5; margin-top: 16px; }}
    .footer {{ background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 16px 24px; font-size: 12px; color: #94a3b8; text-align: center; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>CHDPU Amaliyot Platformasi</h1>
    </div>
    <div class="content">
      <div class="greeting">Assalomu alaykum, {student_name}!</div>
      <p style="margin: 0 0 16px; font-size: 14px; color: #334155; line-height: 1.5;">
        Hisobingiz uchun parolni tiklash so'rovi qabul qilindi. Tizimga bir martalik kirish uchun vaqtinchalik parolingiz:
      </p>
      <div class="pw-box">
        <div class="pw">{temp_password}</div>
      </div>
      <div class="warning">
        ⚠️ <strong>Muhim:</strong> Ushbu parol faqat <strong>1 marta</strong> ishlatiladi va <strong>15 daqiqa</strong> amal qiladi. Tizimga kirishingiz bilan avtomatik tarzda yangi doimiy parol o'rnatish sahifasi ochiladi.
      </div>
      <div class="note">
        Agar ushbu so'rovni siz yubormagan bo'lsangiz, zudlik bilan universitet administratoriga murojaat qiling.
      </div>
    </div>
    <div class="footer">
      Chirchiq Davlat Pedagogika Universiteti &copy; 2026
    </div>
  </div>
</body>
</html>"""
    return await send_email(to_email, subject, html_body, text_body)
