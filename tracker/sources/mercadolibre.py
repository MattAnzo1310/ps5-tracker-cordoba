"""Mercado Libre por su API oficial, filtrando publicaciones de Córdoba.

Mercado Libre bloquea el scraping desde servidores (redirige a una
verificación de cuenta), y su API de búsqueda pide un token. Este módulo usa
la API oficial con un access token de una app propia (ver README):

  ML_ACCESS_TOKEN   token vigente (dura 6 h), o bien
  ML_CLIENT_ID + ML_CLIENT_SECRET + ML_REFRESH_TOKEN para renovarlo solo.

Estado: escrito pero NO probado contra la API real todavía.
"""
import json
import os
import urllib.parse

from ..classify import classify, is_bundle, months_of_use
from ..http import get_json, request

API = "https://api.mercadolibre.com"


def _token() -> str | None:
    if os.environ.get("ML_ACCESS_TOKEN"):
        return os.environ["ML_ACCESS_TOKEN"]
    cid, secret, refresh = (os.environ.get(k) for k in
                            ("ML_CLIENT_ID", "ML_CLIENT_SECRET", "ML_REFRESH_TOKEN"))
    if not (cid and secret and refresh):
        return None
    body = urllib.parse.urlencode({"grant_type": "refresh_token", "client_id": cid,
                                   "client_secret": secret, "refresh_token": refresh}).encode()
    data = json.loads(request(f"{API}/oauth/token", data=body,
                              headers={"Content-Type": "application/x-www-form-urlencoded"}))
    if data.get("refresh_token") and data["refresh_token"] != refresh:
        # ML rota el refresh token: lo dejamos en un archivo para que el workflow lo guarde.
        with open(os.environ.get("ML_NEW_REFRESH_FILE", ".ml_refresh_token"), "w") as f:
            f.write(data["refresh_token"])
    return data.get("access_token")


def parse(results: list[dict]) -> list[dict]:
    offers = []
    for r in results:
        title = r.get("title", "")
        model = classify(title)
        if not model:
            continue
        used = r.get("condition") == "used"
        inst = r.get("installments") or {}
        csi = inst.get("quantity", 1) if inst.get("rate") == 0 else 1
        addr = r.get("seller_address") or r.get("location") or {}
        city = (addr.get("city") or {}).get("name") or ""
        offers.append({
            "id": f"ml:{r['id']}",
            "source": "mercadolibre",
            "store": "Mercado Libre",
            "seller": (r.get("seller") or {}).get("nickname") or "",
            "title": title,
            "model": model,
            "bundle": is_bundle(title),
            "condition": "used" if used else "new",
            "price": round(r.get("price") or 0),
            "list_price": round(r.get("original_price") or r.get("price") or 0),
            "csi": csi,
            "url": r.get("permalink"),
            "image": r.get("thumbnail"),
            "location": f"{city}, Córdoba" if city else "Córdoba",
            "months_used": months_of_use(title) if used else None,
        })
    return offers


def fetch(cfg: dict, status: dict | None = None) -> list[dict]:
    token = _token()
    if not token:
        print("[mercadolibre] sin credenciales, se saltea")
        return []
    headers = {"Authorization": f"Bearer {token}"}
    seen, offers = set(), []
    for q in cfg["queries"]:
        url = f"{API}/sites/MLA/search?q={urllib.parse.quote(q)}&state={cfg['state_id']}&limit=50"
        try:
            data = get_json(url, headers=headers)
        except Exception as e:
            print(f"[mercadolibre] '{q}': {e}")
            continue
        for o in parse(data.get("results", [])):
            if o["id"] not in seen:
                seen.add(o["id"])
                offers.append(o)
    # Para usadas sin meses en el título, miramos la descripción.
    for o in offers:
        if o["condition"] == "used" and o["months_used"] is None:
            try:
                d = get_json(f"{API}/items/{o['id'][3:]}/description", headers=headers)
                o["months_used"] = months_of_use(d.get("plain_text", ""))
            except Exception:
                pass
    return offers
