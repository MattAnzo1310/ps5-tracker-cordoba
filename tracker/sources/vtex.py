"""Cadenas que usan la plataforma VTEX: Frávega, Cetrogar, Naldo, On City.

Todas exponen la misma API pública de catálogo:
  /api/catalog_system/pub/products/search?ft=<texto>&_from=0&_to=49
Un producto puede tener varios vendedores (marketplace): cada vendedor con
stock es una oferta distinta.
"""
import urllib.parse

from ..classify import classify, is_bundle
from ..http import get_json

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
                    "location": "Envío a Córdoba",
                    "months_used": None,
                })
    return offers


def fetch(cfg: dict) -> list[dict]:
    seen, offers = set(), []
    for store, base in cfg["stores"].items():
        for q in cfg["queries"]:
            try:
                found = parse(store, search(base, q))
            except Exception as e:  # una tienda caída no frena al resto
                print(f"[vtex] {store} '{q}': {e}")
                continue
            for o in found:
                if o["id"] not in seen:
                    seen.add(o["id"])
                    offers.append(o)
    return offers
