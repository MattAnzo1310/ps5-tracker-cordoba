"""Cadenas que usan la plataforma VTEX: Frávega, Cetrogar, Naldo, On City.

Todas exponen la misma API pública de catálogo:
  /api/catalog_system/pub/products/search?ft=<texto>&_from=0&_to=49
Un producto puede tener varios vendedores (marketplace): cada vendedor con
stock es una oferta distinta.

El stock del catálogo no es confiable (Frávega muestra stock en publicaciones
que no se pueden comprar), así que cada oferta se verifica simulando el
checkout con un código postal de Córdoba:
  POST /api/checkout/pub/orderForms/simulation
Solo quedan las que se pueden enviar a ese CP o retirar en la provincia.
"""
import json
import re
import urllib.parse

from ..classify import classify, is_bundle, normalize
from ..http import get_json, request

PAGE = 50


def search(base_url: str, query: str, pages: int = 1) -> list[dict]:
    products = []
    for page in range(pages):
        start = page * PAGE
        url = (f"{base_url}/api/catalog_system/pub/products/search"
               f"?ft={urllib.parse.quote(query)}&_from={start}&_to={start + PAGE - 1}")
        batch = get_json(url) or []
        products.extend(batch)
        if len(batch) < PAGE:
            break
    return products


def parse(store: str, products: list[dict]) -> list[dict]:
    """Convierte productos VTEX en ofertas (solo consolas PS5 con stock)."""
    offers = []
    for p in products:
        title = p.get("productName", "")
        category = (p.get("categories") or [""])[0]
        model = classify(title, category)
        if not model:
            continue
        for item in p.get("items", [])[:1]:
            image = (item.get("images") or [{}])[0].get("imageUrl")
            for seller in item.get("sellers", []):
                co = seller.get("commertialOffer") or {}
                price = co.get("Price") or 0
                if co.get("AvailableQuantity", 0) <= 0 or price <= 0:
                    continue
                csi = max((i["NumberOfInstallments"] for i in co.get("Installments") or []
                           if i.get("InterestRate") == 0), default=1)
                seller_name = seller.get("sellerName") or store
                offers.append({
                    "id": f"vtex:{store}:{p['productId']}:{seller_name}",
                    "sku": item.get("itemId"),
                    "seller_id": seller.get("sellerId", "1"),
                    "source": "vtex",
                    "store": store,
                    "seller": seller_name,
                    "title": title,
                    "model": model,
                    "bundle": is_bundle(title),
                    "condition": "new",
                    "price": round(price),
                    "list_price": round(co.get("ListPrice") or price),
                    "csi": csi,
                    "url": p.get("link"),
                    "image": image,
                    "location": "",
                    "delivery": None,
                    "months_used": None,
                })
    return offers


# Localidades de la provincia de Córdoba con sucursales de las cadenas. Frávega
# devuelve todas sus sucursales del país sin dirección estructurada, así que
# reconocemos las de Córdoba por el nombre.
CORDOBA_PLACES = ["cordoba", "carlos paz", "rio cuarto", "villa maria", "san francisco",
                  "rio tercero", "alta gracia", "jesus maria", "bell ville", "cosquin",
                  "la falda", "villa dolores", "marcos juarez", "rio segundo", "laboulaye"]


def _days(estimate: str | None) -> int | None:
    m = re.match(r"(\d+)", estimate or "")
    return int(m.group(1)) if m else None


def delivery_options(sim: dict) -> dict | None:
    """Interpreta una simulación de checkout. None = no se puede comprar desde Córdoba.

    Devuelve {"envio": {"precio", "dias"} o None, "retiro": [lugares], "retiro_dias"}.
    """
    items = sim.get("items") or []
    if not items or items[0].get("availability") != "available":
        return None
    envio, retiro, retiro_dias = None, [], []
    for info in sim.get("logisticsInfo") or []:
        for sla in info.get("slas") or []:
            name = sla.get("name") or ""
            store = sla.get("pickupStoreInfo") or {}
            addr = store.get("address") or {}
            days = _days(sla.get("shippingEstimate"))
            if sla.get("deliveryChannel") == "pickup-in-point" or addr:
                if normalize(addr.get("state") or "") == "cordoba":
                    retiro.append(_pickup_name(store.get("friendlyName") or name, addr))
                    retiro_dias.append(days)
            elif normalize(name).startswith("sucursal"):
                if any(place in normalize(name) for place in CORDOBA_PLACES):
                    retiro.append(name.replace("Sucursal ", "Frávega ", 1).split(" - ")[0])
                    retiro_dias.append(days)
            else:  # envío a domicilio
                option = {"precio": round((sla.get("price") or 0) / 100), "dias": days}
                if envio is None or option["precio"] < envio["precio"]:
                    envio = option
    if not envio and not retiro:
        return None
    return {"envio": envio, "retiro": list(dict.fromkeys(retiro)),
            "retiro_dias": min((d for d in retiro_dias if d is not None), default=None)}


def _pickup_name(friendly: str, addr: dict) -> str:
    street = (addr.get("street") or "").strip()
    city = (addr.get("city") or "").strip()
    if street:
        return f"{street}, {city}" if city else street
    return friendly


def _habiles(d: int | None) -> str:
    return "" if not d else ("1 día hábil" if d == 1 else f"{d} días hábiles")


def describe(opts: dict) -> str:
    parts = []
    if opts["retiro"]:
        d = opts["retiro_dias"]
        when = "inmediato" if d == 0 else _habiles(d)
        extra = f" y {len(opts['retiro']) - 1} más" if len(opts["retiro"]) > 1 else ""
        parts.append(f"Retiro en {opts['retiro'][0]}{extra}" + (f" ({when})" if when else ""))
    if opts["envio"]:
        e = opts["envio"]
        cost = "gratis" if not e["precio"] else "$" + f"{e['precio']:,}".replace(",", ".")
        parts.append(f"Envío {cost}" + (f", {_habiles(e['dias'])}" if e["dias"] else ""))
    return " · ".join(parts)


def simulate(base_url: str, sku: str, seller_id: str, postal_code: str) -> dict:
    body = json.dumps({"items": [{"id": sku, "quantity": 1, "seller": seller_id}],
                       "country": "ARG", "postalCode": postal_code}).encode()
    return json.loads(request(f"{base_url}/api/checkout/pub/orderForms/simulation?sc=1",
                              data=body, headers={"Content-Type": "application/json"}))


def check_delivery(base_url: str, offer: dict, postal_code: str) -> dict | None:
    """Verifica la oferta para Córdoba. Si la tienda falla, la marca como no verificada."""
    try:
        opts = delivery_options(simulate(base_url, offer["sku"], offer["seller_id"], postal_code))
    except Exception as e:
        print(f"[vtex] no se pudo verificar {offer['title'][:40]}: {e}")
        return {**offer, "verified": False, "location": "Sin verificar para Córdoba"}
    if opts is None:
        return None
    return {**offer, "verified": True, "delivery": opts, "location": describe(opts)}


def fetch(cfg: dict, status: dict | None = None) -> list[dict]:
    """Busca en todas las tiendas. En `status` deja, por tienda, None si anduvo
    o el error si alguna búsqueda falló."""
    status = {} if status is None else status
    seen, offers = set(), []
    cp = str(cfg.get("postal_code", "5000"))
    for store, base in cfg["stores"].items():
        status.setdefault(store, None)
        for q in cfg["queries"]:
            try:
                found = parse(store, search(base, q))
            except Exception as e:  # una tienda caída no frena al resto
                print(f"[vtex] {store} '{q}': {e}")
                status[store] = str(e)
                continue
            for o in found:
                if o["id"] in seen:
                    continue
                seen.add(o["id"])
                checked = check_delivery(base, o, cp)
                if checked:
                    offers.append(checked)
                else:
                    print(f"[vtex] {store}: no disponible en CP {cp}: {o['title'][:50]}")
    return offers
