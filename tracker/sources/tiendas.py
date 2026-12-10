"""Tiendas que no usan VTEX: locales de Córdoba, tiendas gamer y otras cadenas.

Cada tienda tiene un "tipo" en config.json:
  - "jsonld" (por defecto): la página publica los productos en formato
    schema.org (JSON-LD), que es lo que leen Google y los comparadores:
      "Product" con nombre, precio, stock y estado (nuevo/usado), o
      "ItemList" con nombre y link; en ese caso entramos solo a los que parecen
      una consola PS5.
  - "woocommerce": tiendas WordPress; se usa su API pública de productos
    (/wp-json/wc/store/v1/products).
  - "megatone": el listado de consolas de Megatone (sin JSON-LD; los datos del
    producto están en el HTML de cada tarjeta).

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


def make_offer(store: str, scfg: dict, title: str, price: int, url: str, *,
               image: str | None = None, used: bool = False, list_price: int | None = None,
               csi: int = 1, seller: str | None = None, desc: str = "") -> dict | None:
    """Arma la oferta en el formato común. None si no es una consola PS5."""
    title = html.unescape(title or "").strip()
    model = classify(title)
    if not model or price <= 0:
        return None
    used = used or is_used(title)
    return {
        "id": f"web:{store}:{url.split('?')[0].rstrip('/')}",
        "source": "tiendas",
        "store": store,
        "seller": seller or store,
        "title": title,
        "model": model,
        "bundle": is_bundle(title),
        "condition": "used" if used else "new",
        "price": price,
        "list_price": max(list_price or price, price),
        "csi": csi,
        "url": url,
        "image": image,
        "location": scfg.get("entrega", ""),
        "delivery": {"envio": None, "retiro": [scfg["retiro"]], "retiro_dias": None}
        if scfg.get("retiro") else None,
        "months_used": months_of_use(f"{title} {desc}") if used else None,
        "verified": True,
    }


def parse_product(store: str, scfg: dict, product: dict, page_url: str) -> dict | None:
    offer = best_offer(product)
    if not offer:
        return None
    offers_field = product.get("offers")
    url = product.get("url") or (offers_field.get("url") if isinstance(offers_field, dict) else None)
    used = offer["condition"] in ("usedcondition", "refurbishedcondition", "damagedcondition")
    return make_offer(store, scfg, product.get("name"), offer["price"],
                      urllib.parse.urljoin(page_url, url or page_url),
                      image=_image(product), used=used, desc=product.get("description") or "")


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


def scan_woocommerce(store: str, scfg: dict, url: str, budget: list[int]) -> list[dict]:
    """`url` es la base de la tienda; busca cada texto de `scfg["busquedas"]`."""
    offers = []
    for q in scfg.get("busquedas") or ["playstation 5"]:
        api = (f"{url.rstrip('/')}/wp-json/wc/store/v1/products"
               f"?search={urllib.parse.quote(q)}&per_page=50")
        for p in json.loads(request(api)):
            prices = p.get("prices") or {}
            if not p.get("is_in_stock") or prices.get("currency_code", "ARS") != "ARS":
                continue
            unit = 10 ** int(prices.get("currency_minor_unit") or 0)
            try:
                price = round(int(prices.get("price") or 0) / unit)
                regular = round(int(prices.get("regular_price") or 0) / unit)
            except ValueError:
                continue
            image = ((p.get("images") or [{}])[0]).get("src")
            o = make_offer(store, scfg, p.get("name"), price, p.get("permalink") or url,
                           image=image, list_price=regular,
                           desc=re.sub(r"<[^>]+>", " ", p.get("short_description") or ""))
            if o:
                offers.append(o)
    return offers


MEGATONE_CARD = re.compile(
    r'<a href="(?P<url>/producto/[^"]+)"\s+onclick="gtmClickProductoListado\('
    r"'(?P<sku>[^']+)',\s*\d+,\s*(?P<price>[\d.]+),\s*'(?P<name>(?:[^'\\]|\\.)*)'")


def scan_megatone(store: str, scfg: dict, url: str, budget: list[int]) -> list[dict]:
    """Tarjetas del listado: precio y nombre salen del onclick de cada producto."""
    page = get_html(url)
    cards = list(MEGATONE_CARD.finditer(page))
    offers = []
    for i, m in enumerate(cards):
        block = page[m.end():cards[i + 1].start() if i + 1 < len(cards) else len(page)]
        seller = re.search(r"Vendido por ([^<]+)<", block)
        tachado = re.search(r'PrecioTachado[^>]*>\$([\d.]+)<', block)
        cuotas = re.search(r"fNova-Bold>(\d+)</span>\s*<span[^>]*>x</span>\s*<span[^>]*>\$[\d.,]+"
                           r"</span>\s*<div class=\"TextoSinInteres", block)
        img = re.search(r'<img class="imagenListado[^"]*" src="([^"]+)"', block)
        link = urllib.parse.urljoin(url, m["url"].split("?")[0])
        o = make_offer(store, scfg, m["name"].replace("\\'", "'"), round(float(m["price"])), link,
                       image=html.unescape(img.group(1)) if img else None,
                       list_price=int(tachado.group(1).replace(".", "")) if tachado else None,
                       csi=int(cuotas.group(1)) if cuotas else 1,
                       seller=f"Megatone · {seller.group(1).strip()}" if seller else None)
        if o:
            offers.append(o)
    return offers


SCANNERS = {"jsonld": scan_page, "woocommerce": scan_woocommerce, "megatone": scan_megatone}


def fetch(cfg: dict, status: dict | None = None) -> list[dict]:
    status = {} if status is None else status
    seen, offers = set(), []
    for store, scfg in cfg["stores"].items():
        status.setdefault(store, None)
        budget = [MAX_PRODUCT_PAGES]
        for url in scfg["urls"]:
            try:
                found = SCANNERS[scfg.get("tipo", "jsonld")](store, scfg, url, budget)
            except Exception as e:  # una tienda caída no frena al resto
                print(f"[tiendas] {store} {url}: {e}")
                status[store] = str(e)
                continue
            for o in found:
                if o["id"] not in seen:
                    seen.add(o["id"])
                    offers.append(o)
    return offers
