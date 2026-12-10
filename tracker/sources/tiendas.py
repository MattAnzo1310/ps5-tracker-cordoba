"""Tiendas que no usan VTEX: locales de Córdoba y tiendas gamer online.

No tienen una API común, pero todas publican los datos de sus productos en
formato schema.org (JSON-LD) dentro de la página, que es lo que leen Google y
los comparadores de precios:
  - "Product" con nombre, precio, stock y estado (nuevo/usado).
  - "ItemList" en las páginas de categoría: nombre y link de cada producto. En
    ese caso entramos solo a los que parecen una consola PS5.

Estas tiendas no tienen un checkout que se pueda simular, así que no se puede
verificar el envío al CP como en las cadenas. En config.json cada tienda dice
cómo se consigue desde Córdoba ("entrega") y si tiene local en la provincia
("retiro").
"""
import html
import json
import re
import urllib.parse

from ..classify import classify, is_bundle, is_used, months_of_use
from ..http import request

MAX_PRODUCT_PAGES = 15  # por tienda, para no cargarle la página a nadie
LD_RE = re.compile(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
                   re.S | re.I)
IN_STOCK = ("instock", "limitedavailability", "instoreonly", "onlineonly")


def get_html(url: str) -> str:
    return request(url, headers={"Accept": "text/html,application/xhtml+xml"}).decode(
        "utf-8", "ignore")


def json_ld(page: str) -> list[dict]:
    """Todos los objetos JSON-LD de la página, aplanados."""
    out: list[dict] = []

    def walk(node):
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            out.append(node)
            for key in ("@graph", "mainEntity"):
                if key in node:
                    walk(node[key])

    for raw in LD_RE.findall(page):
        try:
            walk(json.loads(raw.strip()))
        except ValueError:
            continue
    return out


def _type(node: dict) -> str:
    t = node.get("@type")
    return (t[0] if isinstance(t, list) and t else t) or ""


def _schema_word(value) -> str:
    return str(value or "").rsplit("/", 1)[-1].lower()


def best_offer(product: dict) -> dict | None:
    """La oferta más barata con stock. Devuelve {price, condition} o None."""
    offers = product.get("offers") or []
    if isinstance(offers, dict):
        offers = offers.get("offers") or [offers]  # AggregateOffer o una sola
    best = None
    for o in offers:
        if not isinstance(o, dict):
            continue
        try:
            price = float(o.get("price") or o.get("lowPrice") or 0)
        except (TypeError, ValueError):
            continue
        if price <= 0 or _schema_word(o.get("availability")) not in IN_STOCK:
            continue  # "consultar precio" o sin stock
        if (o.get("priceCurrency") or "ARS") != "ARS":
            continue
        cond = _schema_word(o.get("itemCondition") or product.get("itemCondition"))
        if best is None or price < best["price"]:
            best = {"price": round(price), "condition": cond}
    return best


def _image(product: dict) -> str | None:
    img = product.get("image")
    if isinstance(img, list):
        img = img[0] if img else None
    if isinstance(img, dict):
        img = img.get("url")
    return img


def parse_product(store: str, scfg: dict, product: dict, page_url: str) -> dict | None:
    title = html.unescape(product.get("name") or "").strip()
    model = classify(title)
    if not model:
        return None
    offer = best_offer(product)
    if not offer:
        return None
    offers_field = product.get("offers")
    url = product.get("url") or (offers_field.get("url") if isinstance(offers_field, dict) else None)
    url = urllib.parse.urljoin(page_url, url or page_url)
    used = offer["condition"] in ("usedcondition", "refurbishedcondition", "damagedcondition") \
        or is_used(title)
    desc = product.get("description") or ""
    return {
        "id": f"web:{store}:{url.split('?')[0].rstrip('/')}",
        "source": "tiendas",
        "store": store,
        "seller": store,
        "title": title,
        "model": model,
        "bundle": is_bundle(title),
        "condition": "used" if used else "new",
        "price": offer["price"],
        "list_price": offer["price"],
        "csi": 1,
        "url": url,
        "image": _image(product),
        "location": scfg.get("entrega", ""),
        "delivery": {"envio": None, "retiro": [scfg["retiro"]], "retiro_dias": None}
        if scfg.get("retiro") else None,
        "months_used": months_of_use(f"{title} {desc}") if used else None,
        "verified": True,
    }


def scan_page(store: str, scfg: dict, url: str, budget: list[int]) -> list[dict]:
    """Ofertas de una página de búsqueda o categoría."""
    nodes = json_ld(get_html(url))
    products = [n for n in nodes if _type(n) == "Product"]
    # Páginas que solo listan nombre y link: entramos a las que parecen consolas.
    for lst in (n for n in nodes if _type(n) == "ItemList"):
        for item in lst.get("itemListElement") or []:
            if not isinstance(item, dict):
                continue
            inner = item.get("item") if isinstance(item.get("item"), dict) else {}
            if _type(inner) == "Product" and inner.get("offers"):
                products.append(inner)
                continue
            name = item.get("name") or inner.get("name") or ""
            link = item.get("url") or inner.get("url") or \
                (item.get("item") if isinstance(item.get("item"), str) else None)
            if not link or not classify(html.unescape(name)) or budget[0] <= 0:
                continue
            budget[0] -= 1
            link = urllib.parse.urljoin(url, link)
            try:
                page = [n for n in json_ld(get_html(link)) if _type(n) == "Product"]
            except Exception as e:
                print(f"[tiendas] {store}: no se pudo abrir {link}: {e}")
                continue
            for p in page:
                products.append({**p, "url": p.get("url") or link})
    offers = []
    for p in products:
        o = parse_product(store, scfg, p, url)
        if o:
            offers.append(o)
    return offers


def fetch(cfg: dict, status: dict | None = None) -> list[dict]:
    status = {} if status is None else status
    seen, offers = set(), []
    for store, scfg in cfg["stores"].items():
        status.setdefault(store, None)
        budget = [MAX_PRODUCT_PAGES]
        for url in scfg["urls"]:
            try:
                found = scan_page(store, scfg, url, budget)
            except Exception as e:  # una tienda caída no frena al resto
                print(f"[tiendas] {store} {url}: {e}")
                status[store] = str(e)
                continue
            for o in found:
                if o["id"] not in seen:
                    seen.add(o["id"])
                    offers.append(o)
    return offers
