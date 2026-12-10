"""Resumen periódico (cada `resumen.cada_dias` días), sin sonido.

Cuenta cómo está el mercado aunque no haya habido ofertas: la más barata de
cada modelo que avisa, cuánto se movió, cuánto falta para el presupuesto y el
dólar. Se manda en la primera corrida después de `resumen.hora` (hora de
Córdoba) una vez que pasaron `cada_dias` días desde el anterior.
"""
import html
from datetime import datetime, timedelta

from .rules import money, usd_money

SLACK = timedelta(minutes=45)  # las corridas no caen siempre en el mismo minuto


def is_due(db: dict, cfg: dict, ts: datetime) -> bool:
    rcfg = cfg.get("resumen") or {}
    if not rcfg.get("cada_dias") or ts.hour < rcfg.get("hora", 10):
        return False
    last = db.get("ultimo_resumen")
    if not last:
        return True
    return ts - datetime.fromisoformat(last) >= timedelta(days=rcfg["cada_dias"]) - SLACK


def _cheapest(db: dict, model: str) -> dict | None:
    offers = [o for o in db["offers"].values()
              if o.get("active") and o["model"] == model and o["condition"] == "new"
              and o.get("verified") is not False]
    return min(offers, key=lambda o: o["price"]) if offers else None


def _past(series: dict, ts: datetime, days: int):
    """Valor de la serie diaria de hace `days` días (o el más cercano anterior)."""
    target = (ts - timedelta(days=days)).date().isoformat()
    older = [d for d in series if d <= target]
    return series[max(older)] if older else None


def _trend(now: float, before: float | None, fmt) -> str:
    if not before or round(now) == round(before):
        return "sin cambios"
    diff = now - before
    return f"{'▼' if diff < 0 else '▲'} {fmt(abs(diff))}"


def build(db: dict, cfg: dict, ts: datetime) -> dict:
    days = (cfg.get("resumen") or {}).get("cada_dias", 3)
    pcfg = db.get("presupuesto") or cfg.get("presupuesto") or {}
    quote = db.get("dolar") or {}
    rate = quote.get(quote.get("usada", "venta"))
    lines = [f"📊 Resumen PS5 Córdoba · últimos {days} días"]

    if rate:
        before = _past(db.get("dolar_hist", {}), ts, days)
        lines.append(f"💵 Dólar {quote.get('casa', 'blue')}: {money(rate)} "
                     f"({_trend(rate, before, money)})")

    for model, mcfg in cfg["models"].items():
        if not mcfg.get("alert"):
            continue
        best = _cheapest(db, model)
        label = mcfg.get("label", model)
        if not best:
            lines.append(f"\n{label}: sin stock para Córdoba")
            continue
        before = (_past(db["market"].get(model, {}), ts, days) or {}).get("min")
        price = money(best["price"]) + (f" ({usd_money(best['price'] / rate)})" if rate else "")
        lines.append(f"\n{label}: {price}, {_trend(best['price'], before, money)}")
        lines.append(f"   {best['store']} · {best['location']}")
        if rate and pcfg.get("usd_max"):
            gap = best["price"] / rate - pcfg["usd_max"]
            lines.append("   ✅ Entra en tu presupuesto" if gap <= 0 else
                         f"   Le faltan {usd_money(gap)} para tu presupuesto de {usd_money(pcfg['usd_max'])}")

    caidas = sorted(s for s, f in (db.get("fuentes") or {}).items() if not f.get("ok"))
    if caidas:
        lines.append(f"\n⚠️ No se pudo revisar: {', '.join(caidas)} (se muestran sus últimos datos)")

    since = (ts - timedelta(days=days)).isoformat(timespec="minutes")
    recent = [a for a in db.get("alerts", []) if a["ts"] >= since]
    sent = sum(1 for a in recent if a.get("channels"))
    lines.append(f"\nAvisos en estos días: {sent} enviados, {len(recent) - sent} solo en la página")

    plain = "\n".join(lines)
    url = (cfg.get("resumen") or {}).get("pagina_url")
    rich = html.escape(plain).replace(lines[0], f"<b>{html.escape(lines[0])}</b>", 1)
    if url:
        plain += f"\n{url}"
        rich += f'\n<a href="{html.escape(url)}">Ver la página</a>'
    return {"plain": plain, "html": rich, "level": "silencioso"}
