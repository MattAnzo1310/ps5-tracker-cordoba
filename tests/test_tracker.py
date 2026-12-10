import json
import os
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

from tracker import dolar, main, resumen, store
from tracker.classify import classify, is_bundle, months_of_use
from tracker.rules import evaluate
from tracker.sources import mercadolibre, tiendas, vtex

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
CFG = json.load(open(os.path.join(os.path.dirname(FIX), "..", "config.json")))


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


class ClassifyTest(unittest.TestCase):
    def test_consolas(self):
        cases = {
            "Consola Playstation 5 1tb Edición Digital Slim": "slim_digital",
            "Consola Ps5 Digital Sony Hw 2115 825 Gb Blanco": "slim_digital",
            "Consola Sony Ps5 Slim Digital 2 Dualsense + Estacion Carga": "slim_digital",
            "Playstation 5 Pro Digital 2tb": "pro",
            "Consola Sony Playstation 5 Pro Cfi-7020 2tb Ps5 Digital": "pro",
            "Consola Ps5 Slim Standard + Juego Astro Bot Y Gran Turismo 7": "slim_standard",
            "PS5 usada 825gb con caja": "standard",
            "Consola PlayStation®5 edición digital con ASTRO BOT": "slim_digital",
            "Consola PlayStation®5 edición estándar": "slim_standard",
            "Consola PS5 slim con lectora + GTA 6 (FISICO)": "slim_standard",
            "PS5 FAT STANDARD REACONDICIONADA": "standard",
            "PS5 SLIM STANDARD": "slim_standard",
            "Sony PlayStation 5 Pro 2 TB": "pro",
            "PlayStation 5 Slim 825GB Digital en Stock Pocas Unidadades": "slim_digital",
        }
        for title, model in cases.items():
            self.assertEqual(classify(title), model, title)
        # Sony Store: la categoría no dice "consola", el título sí.
        self.assertEqual(classify("Consola PlayStation®5 Pro", "/Gaming/PlayStation/"), "pro")

    def test_accesorios_y_juegos(self):
        for title, cat in [
            ("Unidad Lectora Disco Consola Sony Playstation 5 Ps5 Digital", "/Gaming/Consolas/"),
            ("Cover Carcasa Consola Playstation 5 Ps5 Digital", "/Videojuegos/Consolas/"),
            ("Reproductor Portatil Sony Playstation Portal P/ Consola Ps5", "/Videojuegos/Consolas/"),
            ("Joystick Inalámbrico Dehuka Bluetooth Compatible Con Ps5 Slim Pro", ""),
            ("Razer Raiju V3 Pro Inalámbrico para Esports PlayStation 5", "/Consolas y Videojuegos/"),
            ("FIFA 23 Electronic Arts Standard Playstation 5", "/Videojuegos/Juegos/"),
            ("Base Vertical Consola PS5 Slim", "/Videojuegos/Consolas/"),
            ("GTA VI Standard PS5", ""),
            ("Consola Portátil Valve Steam Deck OLED - 1TB Negro", ""),
            ("Consola Retro Game Stick Pro M8 2 Joysticks Inalámbricos", ""),
            ("Lectora Original PS5", ""),
            ("Reparación de consola PS5 Slim", "/Servicios/"),
            ("Joystick Playstation 5 Dualsense PS5 Remix Green", ""),
        ]:
            self.assertIsNone(classify(title, cat), title)

    def test_bundle(self):
        self.assertTrue(is_bundle("Consola PS5 Slim Digital + Joystick"))
        self.assertTrue(is_bundle("Consola Ps5 Digital Hw Gt7 Astro"))
        self.assertFalse(is_bundle("Consola Playstation 5 1tb Edición Digital Slim"))

    def test_meses_de_uso(self):
        self.assertEqual(months_of_use("PS5 slim digital 6 meses de uso"), 6)
        self.assertEqual(months_of_use("La usé un año, impecable"), 12)
        self.assertEqual(months_of_use("tiene dos meses"), 2)
        self.assertEqual(months_of_use("medio año de uso"), 6)
        self.assertEqual(months_of_use("nueva sin abrir"), 0)
        self.assertIsNone(months_of_use("impecable con caja"))


class VtexTest(unittest.TestCase):
    def test_parse_fravega(self):
        offers = vtex.parse("Frávega", fixture("vtex_fravega.json"))
        models = {o["title"]: o["model"] for o in offers}
        self.assertEqual(models.get("Consola Playstation 5 1tb Edición Digital Slim"), "slim_digital")
        self.assertEqual(models.get("Playstation 5 Pro Digital 2tb"), "pro")
        self.assertTrue(all(o["price"] > 100_000 for o in offers))
        self.assertTrue(all(not t.startswith("Juego") for t in models))

    def test_cuotas_sin_interes(self):
        offers = vtex.parse("On City", fixture("vtex_oncity.json"))
        # Solo queda la Slim con lectora: las Digital del fixture no tienen stock.
        self.assertEqual([(o["model"], o["csi"]) for o in offers], [("slim_standard", 6)])


class EntregaCordobaTest(unittest.TestCase):
    """Simulaciones de checkout reales guardadas con CP 5000."""

    def setUp(self):
        self.sims = fixture("vtex_simulation.json")

    def test_retiro_en_sucursal_on_city(self):
        opts = vtex.delivery_options(self.sims["oncity_pickup"])
        self.assertTrue(opts["retiro"])
        self.assertIn("Rivera Indarte", opts["retiro"][0])
        self.assertEqual(opts["retiro_dias"], 0)
        self.assertIn("inmediato", vtex.describe(opts))

    def test_envio_naldo(self):
        opts = vtex.delivery_options(self.sims["naldo_delivery"])
        self.assertEqual(opts["envio"]["precio"], 16058)  # la API da centavos
        self.assertEqual(opts["envio"]["dias"], 5)

    def test_sin_stock_fravega_se_descarta(self):
        # El catálogo decía que había stock; el checkout dice que no.
        self.assertIsNone(vtex.delivery_options(self.sims["fravega_sin_stock"]))

    def test_sucursales_fravega_solo_cordoba(self):
        sim = {"items": [{"availability": "available"}], "logisticsInfo": [{"slas": [
            {"deliveryChannel": "delivery", "name": "Sucursal Microcentro - Av. Corrientes 756",
             "price": 0, "shippingEstimate": "7bd"},
            {"deliveryChannel": "delivery", "name": "Sucursal Cordoba Nueva - Gral. Paz 306",
             "price": 0, "shippingEstimate": "3bd"},
            {"deliveryChannel": "delivery", "name": "Sucursal Carlos Paz - Av. San Martin 95",
             "price": 0, "shippingEstimate": "7bd"}]}]}
        opts = vtex.delivery_options(sim)
        self.assertEqual(opts["retiro"], ["Frávega Cordoba Nueva", "Frávega Carlos Paz"])
        self.assertIsNone(opts["envio"])
        sim["logisticsInfo"][0]["slas"] = sim["logisticsInfo"][0]["slas"][:1]
        self.assertIsNone(vtex.delivery_options(sim))  # solo sucursales de Buenos Aires

    def test_tienda_caida_queda_sin_verificar(self):
        o = {"title": "PS5", "sku": "1", "seller_id": "1"}
        with mock.patch("tracker.sources.vtex.simulate", side_effect=OSError("500")):
            checked = vtex.check_delivery("https://x", o, "5000")
        self.assertFalse(checked["verified"])
        self.assertEqual(evaluate({**offer(price=1), **checked}, None, 10**7, 10**7, CFG), [])


TIENDANUBE_HTML = """<html><head>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"X"}</script>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"PS5 SLIM DIGITAL 825GB",
 "image":"https://img/1.jpg","offers":{"@type":"Offer","url":"https://t.com/productos/ps5-digital/","price":"2572000.00",
 "priceCurrency":"ARS","availability":"http://schema.org/InStock"}}</script>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"PS5 SLIM DIGITAL 1TB REACONDICIONADA (SIN CAJA)",
 "offers":{"@type":"Offer","url":"https://t.com/productos/reac/","price":"2430000","priceCurrency":"ARS","availability":"http://schema.org/InStock"}}</script>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"PLAYSTATION 5 PRO DIGITAL",
 "offers":{"@type":"Offer","price":"0","priceCurrency":"ARS","availability":"http://schema.org/InStock"}}</script>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"PS5 PRO DIGITAL 2 TB",
 "offers":{"@type":"Offer","price":"4285000","priceCurrency":"ARS","availability":"http://schema.org/OutOfStock"}}</script>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"Joystick DualSense PS5",
 "offers":{"@type":"Offer","price":"207000","priceCurrency":"ARS","availability":"http://schema.org/InStock"}}</script>
</head></html>"""

CATEGORIA_HTML = """<script type="application/ld+json">{"@context":"https://schema.org","@type":"CollectionPage",
 "mainEntity":{"@type":"ItemList","itemListElement":[
  {"@type":"ListItem","position":1,"name":"Consola Playstation 5 Slim Digital PS5","url":"/437094-ps5-slim-digital"},
  {"@type":"ListItem","position":2,"name":"Consola Nintendo Switch OLED 64GB","url":"/1-switch"},
  {"@type":"ListItem","position":3,"name":"Joystick Playstation 5 Dualsense PS5","url":"/2-joystick"}]}}</script>"""

PRODUCTO_HTML = """<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product",
 "name":"Consola Playstation 5 Slim Digital PS5","image":["https://img/a.webp"],
 "offers":{"@type":"Offer","priceCurrency":"ARS","price":"1843800.00","availability":"https://schema.org/InStock",
 "itemCondition":"https://schema.org/NewCondition"}}</script>"""


class TiendasTest(unittest.TestCase):
    def test_productos_en_la_busqueda(self):
        scfg = {"urls": ["https://t.com/search/?q=ps5"], "entrega": "Online, envío a todo el país"}
        with mock.patch.object(tiendas, "get_html", return_value=TIENDANUBE_HTML):
            offers = tiendas.fetch({"stores": {"Game Center": scfg}})
        got = sorted((o["model"], o["condition"], o["price"]) for o in offers)
        # Sin precio ("consultar"), sin stock y accesorios quedan afuera.
        self.assertEqual(got, [("slim_digital", "new", 2572000), ("slim_digital", "used", 2430000)])
        nueva = next(o for o in offers if o["condition"] == "new")
        self.assertEqual(nueva["url"], "https://t.com/productos/ps5-digital/")
        self.assertEqual(nueva["image"], "https://img/1.jpg")
        self.assertTrue(nueva["verified"])
        self.assertIsNone(nueva["delivery"])

    def test_categoria_con_links(self):
        pages = {"https://g.com/consolas": CATEGORIA_HTML,
                 "https://g.com/437094-ps5-slim-digital": PRODUCTO_HTML}
        opened = []

        def fake(url):
            opened.append(url)
            return pages[url]

        scfg = {"urls": ["https://g.com/consolas"], "entrega": "Local en Córdoba",
                "retiro": "Gorila Games (Córdoba)"}
        status = {}
        with mock.patch.object(tiendas, "get_html", side_effect=fake):
            offers = tiendas.fetch({"stores": {"Gorila Games": scfg}}, status)
        # Solo entra a la página de la PS5, no a la Switch ni al joystick.
        self.assertEqual(opened, list(pages))
        self.assertEqual(status, {"Gorila Games": None})
        (o,) = offers
        self.assertEqual((o["model"], o["price"]), ("slim_digital", 1843800))
        self.assertEqual(o["url"], "https://g.com/437094-ps5-slim-digital")
        self.assertEqual(o["delivery"]["retiro"], ["Gorila Games (Córdoba)"])

    def test_woocommerce(self):
        api = [
            {"name": "PlayStation 5 Slim 825GB Digital en Stock Pocas Unidadades", "is_in_stock": True,
             "permalink": "https://c.net/producto/ps5/", "images": [{"src": "https://c.net/a.jpg"}],
             "prices": {"price": "180700000", "regular_price": "190000000", "currency_code": "ARS",
                        "currency_minor_unit": 2}},
            {"name": "Sony Playstation 5 Digital 825GB", "is_in_stock": False, "permalink": "x",
             "prices": {"price": "146200000", "currency_code": "ARS", "currency_minor_unit": 2}},
            {"name": "Joystick PlayStation 5 Original", "is_in_stock": True, "permalink": "y",
             "prices": {"price": "17900000", "currency_code": "ARS", "currency_minor_unit": 2}},
        ]
        urls = []

        def fake(url, *a, **k):
            urls.append(url)
            return json.dumps(api).encode()

        scfg = {"tipo": "woocommerce", "urls": ["https://c.net"], "busquedas": ["playstation 5"],
                "retiro": "Local"}
        with mock.patch.object(tiendas, "request", side_effect=fake):
            (o,) = tiendas.fetch({"stores": {"CBaFederal": scfg}})
        self.assertEqual(urls, ["https://c.net/wp-json/wc/store/v1/products?search=playstation%205&per_page=50"])
        self.assertEqual((o["model"], o["price"], o["list_price"]), ("slim_digital", 1807000, 1900000))
        self.assertEqual((o["url"], o["image"]), ("https://c.net/producto/ps5/", "https://c.net/a.jpg"))

    def test_megatone(self):
        page = (
            '<a href="/producto/playstation-ps5-slim-digital-825gb_MKT014JMHM/?psc=1" '
            "onclick=\"gtmClickProductoListado('MKT014JMHM', 1, 3219999.00, 'Playstation Ps5 Slim Digital 825Gb', "
            "'Sony', 'Gaming', 'Consolas', 300)\" class=x>"
            '<img class="imagenListado dIB" src="https://m.net/i.webp?version=35">'
            '<span class="nombreSeller mL8">Vendido por MAXIHOME</span>'
            '<div class="fLeft PrecioTachado fNova-Light">$5.178.583</div>'
            '<span class=fNova-Bold>18</span><span class="fNova-Light mL5 mR5">x</span>'
            '<span class=fNova-Bold>$178889</span><div class="TextoSinInteres TextoSinInteresD">'
            '<a href="/producto/joystick_MKT1/" onclick="gtmClickProductoListado(\'MKT1\', 2, 99999.00, '
            "'Joystick Dualsense PS5', 'Sony')\">"
        )
        scfg = {"tipo": "megatone", "urls": ["https://www.megatone.net/listado/consolas/"]}
        with mock.patch.object(tiendas, "get_html", return_value=page):
            (o,) = tiendas.fetch({"stores": {"Megatone": scfg}})
        self.assertEqual((o["model"], o["price"], o["list_price"], o["csi"]),
                         ("slim_digital", 3219999, 5178583, 18))
        self.assertEqual(o["seller"], "Megatone · MAXIHOME")
        self.assertEqual(o["url"], "https://www.megatone.net/producto/playstation-ps5-slim-digital-825gb_MKT014JMHM/")

    def test_tienda_caida(self):
        status = {}
        with mock.patch.object(tiendas, "get_html", side_effect=OSError("timeout")):
            offers = tiendas.fetch({"stores": {"X": {"urls": ["https://x.com"]}}}, status)
        self.assertEqual(offers, [])
        self.assertEqual(status, {"X": "timeout"})


class MercadoLibreTest(unittest.TestCase):
    def test_parse(self):
        results = [
            {"id": "MLA1", "title": "Ps5 Slim Digital 4 meses de uso", "price": 800000,
             "condition": "used", "permalink": "u", "installments": {"quantity": 6, "rate": 0},
             "seller_address": {"city": {"name": "Villa Carlos Paz"}}},
            {"id": "MLA2", "title": "Joystick Dualsense Ps5", "price": 90000, "condition": "new"},
        ]
        offers = mercadolibre.parse(results)
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertEqual((o["model"], o["condition"], o["months_used"], o["csi"]),
                         ("slim_digital", "used", 4, 6))
        self.assertEqual(o["location"], "Villa Carlos Paz, Córdoba")


class MercadoLibreTokenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.file = os.path.join(self.tmp, "rt")
        self.env = {"ML_CLIENT_ID": "id", "ML_CLIENT_SECRET": "sec", "ML_NEW_REFRESH_FILE": self.file}

    def oauth(self, **resp):
        return mock.patch("tracker.sources.mercadolibre._oauth", return_value=resp)

    def test_sin_refresh_usa_token_de_app(self):
        with mock.patch.dict(os.environ, self.env, clear=True), self.oauth(access_token="A") as o:
            self.assertEqual(mercadolibre._token(), "A")
        self.assertEqual(o.call_args[0][0]["grant_type"], "client_credentials")
        self.assertFalse(os.path.exists(self.file))

    def test_refresh_rotado_se_guarda(self):
        env = {**self.env, "ML_REFRESH_TOKEN": "viejo"}
        with mock.patch.dict(os.environ, env, clear=True), self.oauth(access_token="A", refresh_token="nuevo") as o:
            self.assertEqual(mercadolibre._token(), "A")
        self.assertEqual(o.call_args[0][0]["grant_type"], "refresh_token")
        self.assertEqual(open(self.file).read(), "nuevo")

    def test_canjear_codigo(self):
        with mock.patch.dict(os.environ, self.env, clear=True), self.oauth(refresh_token="R") as o:
            self.assertTrue(mercadolibre.exchange_code(" TG-123 ", "https://x/"))
        self.assertEqual(o.call_args[0][0]["code"], "TG-123")
        self.assertEqual(open(self.file).read(), "R")

    def test_sin_credenciales_se_saltea(self):
        status = {}
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(mercadolibre.fetch({"queries": ["ps5"], "state_id": "X"}, status), [])
        self.assertEqual(status, {})

    def test_publicaciones_en_dolares_se_saltean(self):
        r = {"id": "MLA9", "title": "PS5 Slim Digital nueva", "price": 900, "currency_id": "USD"}
        self.assertEqual(mercadolibre.parse([r]), [])


def offer(**kw):
    base = {"id": "x", "model": "slim_digital", "condition": "new", "price": 1_000_000,
            "csi": 1, "months_used": None}
    return {**base, **kw}


class RulesTest(unittest.TestCase):
    def cfg(self, **models):
        cfg = json.loads(json.dumps(CFG))
        for m, v in models.items():
            cfg["models"][m].update(v)
        return cfg

    def rules(self, o, prev=None, ref=None, cfg=None):
        return [r for r, _ in evaluate(o, prev, ref, ref, cfg or self.cfg())]

    def test_tope(self):
        cfg = self.cfg(slim_digital={"max_price": 1_100_000})
        self.assertIn("tope", self.rules(offer(), cfg=cfg))
        self.assertNotIn("tope", self.rules(offer(price=1_200_000), cfg=cfg))

    def test_bajo_promedio(self):
        self.assertIn("promedio", self.rules(offer(price=900_000), ref=1_000_000))
        self.assertNotIn("promedio", self.rules(offer(price=950_000), ref=1_000_000))

    def test_pro_exige_mas_descuento(self):
        self.assertNotIn("promedio", self.rules(offer(model="pro", price=900_000), ref=1_000_000))
        self.assertIn("promedio", self.rules(offer(model="pro", price=840_000), ref=1_000_000))

    def test_baja_de_precio(self):
        self.assertIn("baja", self.rules(offer(price=950_000), prev=1_000_000))
        self.assertNotIn("baja", self.rules(offer(price=990_000), prev=1_000_000))

    def test_cuotas(self):
        self.assertIn("cuotas", self.rules(offer(csi=12, price=990_000), ref=1_000_000))
        self.assertNotIn("cuotas", self.rules(offer(csi=12, price=1_100_000), ref=1_000_000))
        self.assertNotIn("cuotas", self.rules(offer(csi=3, price=900_000), ref=1_000_000))

    def test_modelo_sin_alertas(self):
        self.assertEqual(self.rules(offer(model="slim_standard", price=1), ref=1_000_000), [])

    def test_usadas(self):
        used = offer(condition="used", price=700_000, months_used=6)
        self.assertEqual(self.rules(used, ref=1_000_000), ["usada"])
        self.assertEqual(self.rules({**used, "months_used": 18}, ref=1_000_000), [])
        self.assertEqual(self.rules({**used, "price": 900_000}, ref=1_000_000), [])
        self.assertEqual(self.rules({**used, "months_used": None}, ref=1_000_000), ["usada"])


class PresupuestoTest(unittest.TestCase):
    RATE = 1675  # blue venta

    def rules(self, **kw):
        return dict(evaluate(offer(**kw), None, None, None, CFG, self.RATE))

    def test_dentro_del_presupuesto(self):
        hits = self.rules(price=1_400_000)  # US$ 836
        self.assertIn("presupuesto", hits)
        self.assertIn("US$ 836 al blue", hits["presupuesto"])
        self.assertNotIn("te alcanza", hits["presupuesto"])

    def test_te_alcanza_con_lo_que_tenes(self):
        self.assertIn("te alcanza con tus US$ 800", self.rules(price=1_300_000)["presupuesto"])

    def test_fuera_del_presupuesto(self):
        self.assertNotIn("presupuesto", self.rules(price=1_899_999))  # US$ 1.134

    def test_modelo_sin_alertas_no_avisa(self):
        self.assertEqual(self.rules(model="slim_standard", price=1_000_000), {})

    def test_sin_cotizacion_no_hay_regla(self):
        self.assertEqual(dict(evaluate(offer(price=1), None, None, None, CFG, None)), {})

    def test_dolar_cae_usa_la_ultima(self):
        db = {"dolar": {"casa": "blue", "compra": 1600, "venta": 1620, "usada": "venta"}}
        with mock.patch("tracker.dolar.fetch", return_value=None):
            self.assertEqual(dolar.update(db, CFG["presupuesto"], "2026-12-10"), 1620)
        with mock.patch("tracker.dolar.fetch", return_value=None):
            self.assertIsNone(dolar.update({}, CFG["presupuesto"], "2026-12-10"))

    def test_mensaje_en_dolares(self):
        from tracker.notify import format_alert
        o = offer(price=1_675_000, title="PS5", store="S", seller="s", location="C", url="u")
        self.assertIn("$1.675.000 (US$ 1.000)", format_alert(o, [], "PS5", 1675)["plain"])


class NivelesTest(unittest.TestCase):
    def test_cerca_del_presupuesto(self):
        hits = dict(evaluate(offer(price=1_600_000), None, None, None, CFG, 1675))  # US$ 955
        self.assertIn("cerca", hits)
        self.assertIn("a US$ 55 de tu presupuesto", hits["cerca"])
        self.assertNotIn("cerca", dict(evaluate(offer(price=1_700_000), None, None, None, CFG, 1675)))

    def test_nivel(self):
        from tracker.notify import level_for
        self.assertEqual(level_for(["promedio", "presupuesto"], CFG), "urgente")
        self.assertEqual(level_for(["cerca", "cuotas"], CFG), "silencioso")
        self.assertEqual(level_for(["promedio", "baja", "cuotas"], CFG), "pagina")

    def test_silencioso_sin_sonido_ni_whatsapp(self):
        from tracker import notify
        env = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1",
               "CALLMEBOT_PHONE": "+54", "CALLMEBOT_APIKEY": "k"}
        o = offer(title="PS5", store="S", seller="s", location="C", url="u")
        for level, sound, whatsapp in [("silencioso", False, False), ("urgente", True, True)]:
            msg = notify.format_alert(o, [("x", "y")], "PS5", 1675, level)
            with mock.patch.dict(os.environ, env), mock.patch("tracker.notify.request") as req:
                channels = notify.send(msg)
            body = json.loads(req.call_args_list[0].kwargs["data"])
            self.assertEqual(body["disable_notification"], not sound)
            self.assertEqual("whatsapp" in channels, whatsapp)
            self.assertEqual("ENTRA EN TU PRESUPUESTO" in msg["plain"], level == "urgente")


class ResumenTest(unittest.TestCase):
    def at(self, day, hour):
        return store.now().replace(year=2026, month=12, day=day, hour=hour, minute=17)

    def test_cada_tres_dias_desde_las_diez(self):
        db = {"ultimo_resumen": self.at(10, 10).isoformat(timespec="minutes")}
        self.assertFalse(resumen.is_due(db, CFG, self.at(12, 11)))  # pasaron 2 días
        self.assertFalse(resumen.is_due(db, CFG, self.at(13, 9)))   # 3 días, pero antes de las 10
        self.assertTrue(resumen.is_due(db, CFG, self.at(13, 10)))
        self.assertTrue(resumen.is_due({}, CFG, self.at(13, 10)))

    def test_contenido(self):
        ts = self.at(13, 10)
        db = store.load("/no/existe")
        store.merge(db, [offer(id="d", price=1_899_999, store="Frávega", location="Envío gratis"),
                         offer(id="x", price=1_000_000, verified=False)], ts)
        db["market"]["slim_digital"] = {"2026-12-10": {"min": 2_000_000, "median": 1, "n": 1}}
        db["dolar"] = {"casa": "blue", "venta": 1675, "usada": "venta"}
        db["dolar_hist"] = {"2026-12-10": 1650}
        db["alerts"] = [{"ts": self.at(12, 15).isoformat(timespec="minutes"), "channels": ["telegram"]}]
        msg = resumen.build(db, CFG, ts)
        text = msg["plain"]
        self.assertEqual(msg["level"], "silencioso")
        self.assertIn("Dólar blue: $1.675 (▲ $25)", text)
        self.assertIn("PS5 Slim Digital: $1.899.999 (US$ 1.134), ▼ $100.001", text)  # ignora la sin verificar
        self.assertIn("Le faltan US$ 234 para tu presupuesto de US$ 900", text)
        self.assertIn("PS5 Pro: sin stock para Córdoba", text)
        self.assertIn("1 enviados, 0 solo en la página", text)
        self.assertIn("mattanzo1310.github.io", text)


class RunTest(unittest.TestCase):
    """Corridas completas con datos falsos: historia, avisos y deduplicación."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "db.json")
        cfg = json.loads(json.dumps(CFG))
        cfg["models"]["slim_digital"]["max_price"] = 950_000
        self.cfg = os.path.join(self.tmp, "config.json")
        with open(self.cfg, "w") as f:
            json.dump(cfg, f)

    def run_with(self, offers, quote=None):
        quote = quote or {"casa": "blue", "compra": 1655, "venta": 1675, "fecha": None}
        with mock.patch("tracker.main.send", return_value=["telegram"]) as send, \
             mock.patch("tracker.dolar.fetch", return_value=quote):
            db = main.run(found=[dict(o) for o in offers], db_path=self.db, config_path=self.cfg)
        return db, send

    def test_flujo(self):
        a = offer(id="a", price=1_000_000, title="A", store="S", seller="s", location="C", url="u")
        b = offer(id="b", price=1_050_000, title="B", store="S", seller="s", location="C", url="u")
        db, send = self.run_with([a, b])
        send.assert_not_called()  # primera corrida: no molesta
        db, send = self.run_with([a, b])
        send.assert_not_called()  # nada cambió
        db, send = self.run_with([{**a, "price": 900_000}, b])
        self.assertEqual(send.call_count, 1)  # bajó y quedó bajo el tope
        self.assertEqual(set(db["alerts"][0]["rules"]), {"tope", "baja", "presupuesto"})
        self.assertEqual(len(db["offers"]["a"]["history"]), 2)
        db, send = self.run_with([{**a, "price": 900_000}, b])
        send.assert_not_called()  # mismo precio, no repite
        db, send = self.run_with([b])
        self.assertFalse(db["offers"]["a"]["active"])

    def test_sin_verificar_no_cuenta_para_el_promedio(self):
        db = store.load(self.db)
        ts = store.now()
        store.merge(db, [offer(id="ok", price=2_000_000),
                         offer(id="raro", price=100, verified=False)], ts)
        store.update_market(db, ts)
        self.assertEqual(db["market"]["slim_digital"][ts.date().isoformat()]["min"], 2_000_000)

    def test_mensaje_de_prueba(self):
        with mock.patch("tracker.main.send", return_value=["telegram"]) as send, \
             mock.patch("tracker.main.DB_PATH", self.db):
            self.assertEqual(main.send_test(), ["telegram"])
        self.assertIn("Prueba", send.call_args[0][0]["plain"])

    def test_solo_pagina_no_escribe(self):
        a = offer(id="a", price=3_000_000, title="A", store="S", seller="s", location="C", url="u")
        self.run_with([a])
        db, send = self.run_with([{**a, "price": 2_800_000}])  # bajó, pero lejos del presupuesto
        send.assert_not_called()
        self.assertEqual(db["alerts"][0]["level"], "pagina")
        self.assertIn("baja", db["alerts"][0]["rules"])

    def test_presupuesto_en_corrida(self):
        a = offer(id="a", price=1_600_000, title="A", store="S", seller="s", location="C", url="u")
        self.run_with([a])
        db, send = self.run_with([{**a, "price": 1_450_000}])
        self.assertIn("presupuesto", db["alerts"][0]["rules"])
        self.assertEqual(db["dolar"]["venta"], 1675)
        self.assertIn("US$", send.call_args[0][0]["plain"])

    def test_resumen_en_corrida(self):
        a = offer(id="a", price=3_000_000, title="A", store="S", seller="s", location="C", url="u")
        when = store.now().replace(hour=11)
        with mock.patch("tracker.store.now", return_value=when):
            db, send = self.run_with([a])
        self.assertEqual(db["ultimo_resumen"][:10], when.date().isoformat())  # arranca a contar
        send.assert_not_called()
        later = when + timedelta(days=3)
        with mock.patch("tracker.store.now", return_value=later):
            db, send = self.run_with([a])
        self.assertEqual(send.call_count, 1)
        self.assertIn("Resumen PS5", send.call_args[0][0]["plain"])
        self.assertEqual(db["ultimo_resumen"][:10], later.date().isoformat())

    def test_tienda_caida_no_da_de_baja_sus_ofertas(self):
        db = store.load(self.db)
        ts = store.now()
        store.merge(db, [offer(id="f", store="Frávega"), offer(id="o", store="On City")], ts)
        store.merge(db, [], ts, {"Frávega"})
        self.assertTrue(db["offers"]["f"]["active"])
        self.assertFalse(db["offers"]["o"]["active"])

    def test_tienda_quitada_se_olvida(self):
        db = store.load(self.db)
        db["fuentes"] = {"Frávega": {"ok": False}}
        store.save(db, self.db)
        with mock.patch("tracker.main.SOURCES", {"vtex": mock.Mock(fetch=lambda cfg, st: st.update({"Naldo": None}) or []),
                                                "tiendas": mock.Mock(fetch=lambda cfg, st: []),
                                                "mercadolibre": mock.Mock(fetch=lambda cfg, st: [])}), \
             mock.patch("tracker.dolar.fetch", return_value=None):
            db = main.run(db_path=self.db, config_path=self.cfg)
        self.assertEqual(set(db["fuentes"]), {"Naldo"})

    def test_historial_viejo_se_borra(self):
        db = store.load(self.db)
        ts = store.now()
        store.merge(db, [offer(id="viejo")], ts - timedelta(days=40))
        store.merge(db, [offer(id="nuevo")], ts)
        self.assertNotIn("viejo", db["offers"])


if __name__ == "__main__":
    unittest.main()
