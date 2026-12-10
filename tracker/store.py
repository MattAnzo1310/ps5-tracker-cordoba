"""Guarda las ofertas, su historial de precios y las estadísticas del mercado.

Todo vive en docs/data/db.json, que GitHub Pages sirve a la página web.
El historial de una oferta solo agrega un punto cuando cambia el precio.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from statistics import median

ART = timezone(timedelta(hours=-3))  # hora de Argentina
KEEP_INACTIVE_DAYS = 30
MAX_ALERTS = 200


def now() -> datetime:
    return datetime.now(ART)


def load(path: str) -> dict:
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"updated": None, "offers": {}, "market": {}, "alerts": [], "sent": {}}


def save(db: dict, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def merge(db: dict, found: list[dict], ts: datetime,
          failed_stores: set[str] = frozenset()) -> dict[str, int | None]:
    """Incorpora las ofertas de esta corrida. Devuelve el precio anterior de cada una.

    Las ofertas de una tienda que no respondió no se dan de baja: no sabemos si siguen.
    """
    stamp = ts.isoformat(timespec="minutes")
    previous: dict[str, int | None] = {}
    found_ids = set()
    for o in found:
        found_ids.add(o["id"])
        old = db["offers"].get(o["id"])
        if old:
            previous[o["id"]] = old["price"] if old.get("active") else None
            history = old["history"]
            if history[-1][1] != o["price"]:
                history.append([stamp, o["price"]])
            db["offers"][o["id"]] = {**old, **o, "history": history,
                                     "last_seen": stamp, "active": True}
        else:
            previous[o["id"]] = None
            db["offers"][o["id"]] = {**o, "history": [[stamp, o["price"]]],
                                     "first_seen": stamp, "last_seen": stamp, "active": True}
    cutoff = (ts - timedelta(days=KEEP_INACTIVE_DAYS)).isoformat(timespec="minutes")
    for oid in list(db["offers"]):
        if oid not in found_ids and db["offers"][oid].get("store") not in failed_stores:
            db["offers"][oid]["active"] = False
            if db["offers"][oid]["last_seen"] < cutoff:
                del db["offers"][oid]
    return previous


def update_market(db: dict, ts: datetime) -> None:
    """Guarda la mediana y el mínimo del día por modelo (nuevas y verificadas para Córdoba)."""
    day = ts.date().isoformat()
    by_model: dict[str, list[int]] = {}
    for o in db["offers"].values():
        if o["active"] and o["condition"] == "new" and o.get("verified") is not False:
            by_model.setdefault(o["model"], []).append(o["price"])
    for model, prices in by_model.items():
        db["market"].setdefault(model, {})[day] = {
            "median": round(median(prices)), "min": min(prices), "n": len(prices)}


def reference_price(db: dict, model: str, ts: datetime, window_days: int) -> int | None:
    """Precio de referencia: promedio de las medianas diarias de los últimos días."""
    since = (ts - timedelta(days=window_days)).date().isoformat()
    days = [v["median"] for d, v in db["market"].get(model, {}).items() if d >= since]
    return round(sum(days) / len(days)) if days else None


def add_alert(db: dict, alert: dict) -> None:
    db["alerts"].insert(0, alert)
    del db["alerts"][MAX_ALERTS:]
