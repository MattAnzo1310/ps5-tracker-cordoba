"""Cotización del dólar (blue por defecto) desde DolarApi.

  GET https://dolarapi.com/v1/dolares/blue
  -> {"compra": 1655, "venta": 1675, "fechaActualizacion": "..."}

Si la API falla, se usa la última cotización guardada en la base.
"""
from .http import get_json

API = "https://dolarapi.com/v1/dolares/{casa}"


def fetch(casa: str = "blue") -> dict | None:
    try:
        d = get_json(API.format(casa=casa))
        return {"casa": casa, "compra": d["compra"], "venta": d["venta"],
                "fecha": d.get("fechaActualizacion")}
    except Exception as e:
        print(f"[dolar] no se pudo obtener la cotización {casa}: {e}")
        return None


def update(db: dict, pcfg: dict, day: str) -> float | None:
    """Actualiza db["dolar"] y su historial diario. Devuelve la cotización a usar."""
    casa, lado = pcfg.get("dolar", "blue"), pcfg.get("cotizacion", "venta")
    quote = fetch(casa)
    if quote:
        db["dolar"] = {**quote, "usada": lado}
        db.setdefault("dolar_hist", {})[day] = quote[lado]
    elif not db.get("dolar"):
        return None
    return db["dolar"][db["dolar"].get("usada", lado)]


def usd(ars: float, rate: float | None) -> int | None:
    return round(ars / rate) if rate else None
