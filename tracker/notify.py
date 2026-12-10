"""Envía los avisos por Telegram y/o WhatsApp (CallMeBot).

Variables de entorno (en GitHub: Settings → Secrets and variables → Actions):
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
  CALLMEBOT_PHONE (ej. +5493511234567), CALLMEBOT_APIKEY
Si no están configuradas, el aviso solo se imprime en el log.
"""
import html
import json
import os
import urllib.parse

from .http import request
from .rules import money, usd_money

LABELS = {"tope": "🎯 Tope alcanzado", "promedio": "📉 Bajo el promedio",
          "baja": "⬇️ Bajó de precio", "cuotas": "💳 Cuotas sin interés", "usada": "♻️ Usada",
          "prueba": "🔔 Prueba", "presupuesto": "💵 Dentro de tu presupuesto"}


def format_alert(offer: dict, hits: list[tuple[str, str]], model_label: str,
                 usd_rate: float | None = None) -> dict:
    head = " · ".join(LABELS.get(r, r) for r, _ in hits)
    price = money(offer["price"])
    if usd_rate:
        price += f" ({usd_money(offer['price'] / usd_rate)})"
    reasons = "\n".join(f"• {why}" for _, why in hits)
    extra = " (bundle)" if offer.get("bundle") else ""
    plain = (f"{head}\n{model_label}{extra}: {price}\n"
             f"{offer['title']}\n{offer['store']} — {offer['seller']} — {offer['location']}\n"
             f"{reasons}\n{offer['url']}")
    rich = (f"<b>{html.escape(head)}</b>\n<b>{html.escape(model_label + extra)}: "
            f"{price}</b>\n{html.escape(offer['title'])}\n"
            f"<i>{html.escape(offer['store'])} — {html.escape(offer['seller'])} — "
            f"{html.escape(offer['location'])}</i>\n{html.escape(reasons)}\n"
            f"<a href=\"{html.escape(offer['url'] or '')}\">Ver oferta</a>")
    return {"plain": plain, "html": rich}


def send(msg: dict) -> list[str]:
    sent = []
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if token and chat:
        try:
            body = json.dumps({"chat_id": chat, "text": msg["html"], "parse_mode": "HTML",
                               "disable_web_page_preview": False}).encode()
            request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                    headers={"Content-Type": "application/json"}, retries=1)
            sent.append("telegram")
        except Exception as e:
            print(f"[telegram] error: {e}")
    phone, key = os.environ.get("CALLMEBOT_PHONE"), os.environ.get("CALLMEBOT_APIKEY")
    if phone and key:
        try:
            q = urllib.parse.urlencode({"phone": phone, "text": msg["plain"], "apikey": key})
            request(f"https://api.callmebot.com/whatsapp.php?{q}", retries=1)
            sent.append("whatsapp")
        except Exception as e:
            print(f"[whatsapp] error: {e}")
    if not sent:
        print("[aviso]\n" + msg["plain"] + "\n")
    return sent
