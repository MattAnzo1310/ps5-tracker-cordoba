"""Una corrida del tracker: busca ofertas, actualiza la base y manda avisos.

Uso:
  python -m tracker.main            corrida normal
  python -m tracker.main --dry-run  no manda avisos ni guarda nada
  python -m tracker.main --test     manda un aviso de prueba por los canales configurados
"""
import argparse
import json
import os

from . import dolar, store
from .notify import PAGINA, format_alert, level_for, send
from .rules import evaluate
from .sources import SOURCES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "docs", "data", "db.json")
CONFIG_PATH = os.path.join(ROOT, "config.json")


def run(dry_run: bool = False, found: list[dict] | None = None,
        db_path: str = DB_PATH, config_path: str = CONFIG_PATH) -> dict:
    with open(config_path, encoding="utf-8") as f:
        cfg = json.load(f)
    db = store.load(db_path)
    first_run = not db["offers"]
    ts = store.now()

    if found is None:
        found = []
        for name, scfg in cfg["sources"].items():
            if scfg.get("enabled"):
                got = SOURCES[name].fetch(scfg)
                print(f"[{name}] {len(got)} consolas encontradas")
                found += got

    previous = store.merge(db, found, ts)
    store.update_market(db, ts)
    window = cfg["avg_window_days"]
    refs = {m: store.reference_price(db, m, ts, window) for m in cfg["models"]}
    usd_rate = dolar.update(db, cfg.get("presupuesto") or {}, ts.date().isoformat()) \
        if cfg.get("presupuesto") else None
    if usd_rate:
        print(f"[dolar] {db['dolar']['casa']} {db['dolar']['usada']}: ${usd_rate}")

    n_alerts = n_sent = 0
    for o in found:
        hits = evaluate(o, previous.get(o["id"]), refs.get(o["model"]), refs.get(o["model"]), cfg, usd_rate)
        # Un aviso por oferta, regla y precio: si el precio vuelve a bajar, avisa de nuevo.
        hits = [h for h in hits if f"{o['id']}|{h[0]}|{o['price']}" not in db["sent"]]
        if not hits:
            continue
        label = cfg["models"].get(o["model"], {}).get("label", o["model"])
        level = level_for([r for r, _ in hits], cfg)
        msg = format_alert(o, hits, label, usd_rate, level)
        # Solo escribimos por lo que vale la pena; el resto queda en la página.
        # En la primera corrida no hay historia: registramos sin molestar.
        quiet = first_run or dry_run or level == PAGINA
        channels = [] if quiet else send(msg)
        if dry_run:
            print("[dry-run]\n" + msg["plain"] + "\n")
        stamp = ts.isoformat(timespec="minutes")
        for rule, _ in hits:
            db["sent"][f"{o['id']}|{rule}|{o['price']}"] = stamp
        store.add_alert(db, {"ts": stamp, "offer_id": o["id"], "rules": [r for r, _ in hits],
                             "reasons": [w for _, w in hits], "title": o["title"],
                             "store": o["store"], "model": o["model"], "price": o["price"],
                             "url": o["url"], "channels": channels, "level": level})
        n_alerts += 1
        n_sent += bool(channels)

    # Olvidamos avisos de más de 30 días para que el archivo no crezca sin fin.
    cutoff = (ts - store.timedelta(days=30)).isoformat(timespec="minutes")
    db["sent"] = {k: v for k, v in db["sent"].items() if v >= cutoff}
    db["updated"] = ts.isoformat(timespec="minutes")
    db["config"] = {m: {k: c.get(k) for k in ("label", "alert", "max_price", "below_avg_pct")}
                    for m, c in cfg["models"].items()}
    db["references"] = refs
    db["presupuesto"] = cfg.get("presupuesto")
    if not dry_run:
        store.save(db, db_path)
    print(f"Listo: {len(found)} ofertas activas, {n_alerts} avisos, {n_sent} enviados"
          + (" (primera corrida: sin enviar)" if first_run and n_alerts else ""))
    return db


def send_test() -> list[str]:
    """Manda un aviso de ejemplo con la oferta más barata de la base, si hay."""
    db = store.load(DB_PATH)
    active = [o for o in db["offers"].values()
              if o.get("active") and o.get("verified") is not False]
    sample = min(active, key=lambda o: o["price"]) if active else {
        "title": "Consola PS5 Slim Digital (ejemplo)", "price": 999_999, "store": "Tienda",
        "seller": "Vendedor", "location": "Retiro en Córdoba", "url": "https://example.com",
        "bundle": False}
    msg = format_alert(sample, [("prueba", "Mensaje de prueba: si lo ves, los avisos funcionan")],
                       "Prueba del tracker", (db.get("dolar") or {}).get("venta"), "urgente")
    channels = send(msg)
    print("Enviado por: " + (", ".join(channels) if channels else "ningún canal configurado"))
    return channels


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args()
    if args.test:
        raise SystemExit(0 if send_test() else 1)
    run(dry_run=args.dry_run)
