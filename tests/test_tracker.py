import json
import os
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

from tracker import main, store
from tracker.classify import classify, is_bundle, months_of_use
from tracker.rules import evaluate
from tracker.sources import mercadolibre, vtex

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
        }
        for title, model in cases.items():
            self.assertEqual(classify(title), model, title)

    def test_accesorios_y_juegos(self):
        for title, cat in [
            ("Unidad Lectora Disco Consola Sony Playstation 5 Ps5 Digital", "/Gaming/Consolas/"),
            ("Cover Carcasa Consola Playstation 5 Ps5 Digital", "/Videojuegos/Consolas/"),
            ("Reproductor Portatil Sony Playstation Portal P/ Consola Ps5", "/Videojuegos/Consolas/"),
            ("Joystick Inalámbrico Dehuka Bluetooth Compatible Con Ps5 Slim Pro", ""),
            ("Razer Raiju V3 Pro Inalámbrico para Esports PlayStation 5", "/Consolas y Videojuegos/"),
            ("FIFA 23 Electronic Arts Standard Playstation 5", "/Videojuegos/Juegos/"),
            ("Base Vertical Consola PS5 Slim", "/Videojuegos/Consolas/"),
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

    def run_with(self, offers):
        with mock.patch("tracker.main.send", return_value=["telegram"]) as send:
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
        self.assertEqual(set(db["alerts"][0]["rules"]), {"tope", "baja"})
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

    def test_historial_viejo_se_borra(self):
        db = store.load(self.db)
        ts = store.now()
        store.merge(db, [offer(id="viejo")], ts - timedelta(days=40))
        store.merge(db, [offer(id="nuevo")], ts)
        self.assertNotIn("viejo", db["offers"])


if __name__ == "__main__":
    unittest.main()
