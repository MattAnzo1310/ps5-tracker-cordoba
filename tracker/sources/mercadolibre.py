"""Mercado Libre por su API oficial, filtrando publicaciones de Córdoba.

Mercado Libre bloquea el scraping desde servidores (redirige a una
verificación de cuenta), y su API de búsqueda pide un token. Este módulo usa
la API oficial con un access token de una app propia (ver README):

  ML_CLIENT_ID + ML_CLIENT_SECRET          credenciales de la app
  ML_REFRESH_TOKEN (opcional)              si la app necesita autorización de tu cuenta

Con solo id y secreto se pide un token de aplicación (client_credentials).
Si ML exige autorización de usuario, se usa el refresh token. ML lo cambia en
cada uso: el nuevo queda en .ml_refresh_token y el workflow lo guarda como
secret (necesita ML_SECRETS_PAT, ver README).

Estado: escrito, todavía NO probado contra la API real (falta la app).
"""
import json
import os
import urllib.parse

from ..classify import classify, is_bundle, months_of_use
from ..http import get_json, request

API = "https://api.mercadolibre.com"


REFRESH_FILE = ".ml_refresh_token"


def _oauth(params: dict) -> dict:
    body = urllib.parse.urlencode(params).encode()
    return json.loads(request(f"{API}/oauth/token", data=body, retries=0,
                              headers={"Content-Type": "application/x-www-form-urlencoded"}))


def _keep_refresh(data: dict, old: str | None = None) -> None:
    new = data.get("refresh_token")
    if new and new != old:
        with open(os.environ.get("ML_NEW_REFRESH_FILE", REFRESH_FILE), "w") as f:
            f.write(new)


def _token() -> str | None:
    if os.environ.get("ML_ACCESS_TOKEN"):
        return os.environ["ML_ACCESS_TOKEN"]
    cid, secret = os.environ.get("ML_CLIENT_ID"), os.environ.get("ML_CLIENT_SECRET")
    if not (cid and secret):
        return None
    refresh = os.environ.get("ML_REFRESH_TOKEN")
    if refresh:
        data = _oauth({"grant_type": "refresh_token", "client_id": cid,
                       "client_secret": secret, "refresh_token": refresh})
        _keep_refresh(data, refresh)
    else:
        data = _oauth({"grant_type": "client_credentials", "client_id": cid,
                       "client_secret": secret})
    return data.get("access_token")


def exchange_code(code: str, redirect_uri: str) -> bool:
    """Canjea el código de autorización (TG-...) por un refresh token."""
    data = _oauth({"grant_type": "authorization_code", "client_id": os.environ["ML_CLIENT_ID"],
                   "client_secret": os.environ["ML_CLIENT_SECRET"], "code": code.strip(),
                   "redirect_uri": redirect_uri})
    _keep_refresh(data)
    return bool(data.get("refresh_token"))


def _error(e: Exception) -> str:
    """Describe un error HTTP sin mostrar credenciales."""
    body = ""
    if hasattr(e, "read"):
        try:
            d = json.loads(e.read())
            body = f" ({d.get('error') or ''}: {d.get('message') or ''})"
        except Exception:
            pass
    return f"{e}{body}"


def diagnose(cfg: dict) -> bool:
    """Prueba token y búsqueda e imprime qué pasó. Para la acción 'mercado libre: probar'."""
    has_refresh = bool(os.environ.get("ML_REFRESH_TOKEN"))
    print(f"Credenciales: id={'sí' if os.environ.get('ML_CLIENT_ID') else 'NO'}, "
          f"secreto={'sí' if os.environ.get('ML_CLIENT_SECRET') else 'NO'}, "
          f"refresh token={'sí' if has_refresh else 'no'}")
    try:
        token = _token()
    except Exception as e:
        print(f"✗ No se pudo obtener el token ({'refresh_token' if has_refresh else 'client_credentials'}): {_error(e)}")
        return False
    if not token:
        print("✗ Faltan ML_CLIENT_ID y ML_CLIENT_SECRET")
        return False
    print(f"✓ Token obtenido con {'refresh_token' if has_refresh else 'client_credentials'}")
    url = f"{API}/sites/MLA/search?q=ps5&state={cfg['state_id']}&limit=5"
    try:
        data = get_json(url, headers={"Authorization": f"Bearer {token}"})
    except Exception as e:
        print(f"✗ La búsqueda falló: {_error(e)}")
        if not has_refresh:
            print("  → Probablemente ML exige autorizar tu cuenta: seguí el paso del código en el README.")
        return False
    total = (data.get("paging") or {}).get("total")
    print(f"✓ Búsqueda OK: {total} publicaciones de 'ps5' en Córdoba")
    for r in data.get("results", [])[:5]:
        print(f"   ${r.get('price')} · {r.get('condition')} · {r.get('title', '')[:60]}")
    return True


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
        if r.get("currency_id", "ARS") != "ARS":
            continue  # publicaciones en dólares: por ahora no se comparan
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
            "verified": True,  # la búsqueda ya filtra por provincia de Córdoba
        })
    return offers


def fetch(cfg: dict, status: dict | None = None) -> list[dict]:
    status = {} if status is None else status
    try:
        token = _token()
    except Exception as e:
        print(f"[mercadolibre] no se pudo obtener el token: {_error(e)}")
        status["Mercado Libre"] = "sin token"
        return []
    if not token:
        print("[mercadolibre] sin credenciales, se saltea")
        return []
    status["Mercado Libre"] = None
    headers = {"Authorization": f"Bearer {token}"}
    seen, offers = set(), []
    for q in cfg["queries"]:
        url = f"{API}/sites/MLA/search?q={urllib.parse.quote(q)}&state={cfg['state_id']}&limit=50"
        try:
            data = get_json(url, headers=headers)
        except Exception as e:
            print(f"[mercadolibre] '{q}': {_error(e)}")
            status["Mercado Libre"] = str(e)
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
