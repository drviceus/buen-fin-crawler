import json
from pathlib import Path
import plistlib
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import buenfin_mcp
import catalog
import commerce_tools as tools
import live_sources as live
import woo_public
import shopify_public
from import_legacy import import_report
from landed_cost import quote
from login_tunnel import plist
from marketplaces import MARKETS, identity, listing

URL = "https://akeeni.com/product/xsto-wallet/"
AMZ = "https://www.amazon.co.jp/name/dp/B0012336NM"
TARGET = {"descripcion": "XSTO"}
BASE = {"url": URL, "titulo": "XSTO Wallet", "precio": 84.99, "stock": "disponible", "moneda": "USD"}


def call(name, args):
    return tools.call(name, args)


class Commerce(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enter = patch.object(catalog, "DATA", Path(tmp.name))
        self.enter.start()
        self.addCleanup(self.enter.stop)

    def add(self, *offers):
        return call("incorporar_fichas", {"fuente": "Shop", "fichas": list(offers)})["ids"]

    def read(self, target=TARGET):
        return call("planificar_busqueda", {"productos":[target]})["productos"][0]["observaciones"]

    def test_protocol_backwards_compatible(self):
        names = {t["name"] for t in buenfin_mcp.dispatch("tools/list", {})["tools"]}
        self.assertTrue({"estado_buenfin", "buscar_productos", *tools.REGISTRY} <= names)
        self.assertEqual(buenfin_mcp.dispatch("initialize", {})["serverInfo"]["version"], "0.3.4")

    def test_accessory_found_in_real_canon_trial(self):
        self.add(dict(BASE, titulo="Tinta para Impresora Compatible con Canon G3170", modelo="G3170", marca="Ryscom"))
        row = call("planificar_busqueda",{"productos":[{"marca":"Canon","modelo":"G3170"}]})["productos"][0]["descartadas_muestra"][0]
        self.assertEqual(row["estado"], "descartada")
        self.assertIn("posible_accesorio", row["senales"])

    def test_import_untrusted_atomic_no_io(self):
        with patch("live_sources.read", side_effect=AssertionError):
            self.add(BASE)
            with self.assertRaises(ValueError):
                self.add(dict(BASE, variante="new"), dict(BASE, url="file:///etc/hosts"))
        self.assertEqual(len(self.read()), 1)
        self.assertEqual(self.read()[0]["estado"], "pendiente")
        with self.assertRaises(ValueError):
            self.add(dict(BASE, comprobada=True))

    def test_identity_region_seller_variant(self):
        us = AMZ.replace(".co.jp", ".com")
        ids = self.add(*[dict(BASE,url=u) for u in (AMZ,AMZ+"?utm_medium=x",AMZ+"?smid=A", AMZ+"?smid=B",us)],
                       dict(BASE,url=AMZ,vendedor="B"),dict(BASE,url=AMZ,variante="L"))
        self.assertEqual(len(ids),6)
        self.assertEqual(identity(AMZ), identity(AMZ.replace("/name","")))

    def test_url_validation(self):
        for u in ("http://example.com/x", "https://localhost/x", "https://foo.test/x",
                  "https://a:b@akeeni.com/x",URL+"?token=secret",URL.replace(".com", ".com:443")):
            with self.subTest(u=u), self.assertRaises(ValueError):
                listing(u)
        self.assertFalse(listing("https://www.amazon.com.mx/s?k=x".split("?")[0])[2])
        self.assertEqual(listing("https://example.org/products/something")[0], "independiente")

    def test_price_history_and_retry(self):
        key = self.add(BASE)[0]
        self.add(BASE)
        self.add(dict(BASE, precio=80))
        self.add(dict(BASE, precio=90, observado="2020-01-01T01:00:00Z"))
        self.assertEqual(self.read()[0]["precio"], "80")
        h = call("historial_precios", {"id":key})["observaciones"]
        self.assertEqual(len(h), 3)

    def test_batch_new_used_japanese_and_pagination(self):
        self.add(dict(BASE,titulo="中古 着物",condicion="usado"), dict(BASE,titulo="中古 着物", variante="M"))
        r = call("planificar_busqueda", {"productos":[{"alternativas":["着物"]}, TARGET],
                                         "tiendas":["akeeni","mercari"], "limite":1})
        self.assertEqual(len(r["productos"]), 2)
        self.assertTrue(r["productos"][0]["hay_mas"])
        q = self.read({"descripcion":"中古"})
        self.assertEqual(len(q), 2)
        self.assertTrue(all(x["estado"] == "pendiente" for x in q))

    def test_verified_observations_expire_and_sold_excluded(self):
        with catalog.database() as c:
            catalog.record(c,BASE,"ficha_local",True,time.time()-catalog.FRESH-1)
        self.assertEqual(self.read()[0]["estado"],"pendiente")
        with catalog.database() as c:
            catalog.record(c,BASE,"ficha_local",True)
        self.assertEqual(self.read()[0]["estado"],"verificada")
        from datetime import datetime, timezone
        self.add(dict(BASE,stock="vendido",observado=datetime.now(timezone.utc).isoformat()))
        self.assertEqual(self.read(),[])
        self.assertEqual(call("planificar_busqueda",{"productos":[TARGET]})["productos"][0]["descartadas_muestra"][0]["estado"],"descartada")

    def test_costs_known_unknown_discount_and_package(self):
        key = self.add(BASE)[0]
        case = {"ofertas":[{"id":key}], "cambios":{"USD":{"mxn_por_unidad":20,"fecha":"2026-01-01"}}}
        self.assertIsNone(call("comparar_costos",case)["ofertas"][0]["total_mxn"])
        case["ofertas"][0]["costos"] = {"envio": 2, "impuestos":0,"comision":1,
            "paquete":{"importe":10,"peso_unidad":1,"peso_total":2},"descuento":2,"cupon_condicional":3,"condicion":"tarjeta"}
        r = call("comparar_costos",case)["ofertas"][0]
        self.assertEqual((r["total_mxn"],r["condicional_mxn"],r["estado"]),("1819.80","1759.80","pendiente"))
        case["ofertas"][0]["costos"]["impuestos"] = -1
        with self.assertRaises(ValueError):
            call("comparar_costos",case)

    def test_jsonld_multiple_offers_binding(self):
        offer = {"@type":"Offer","url":URL,"price":20,"priceCurrency":"USD","availability":"https://schema.org/InStock"}
        p = {"@type":"Product","name":"XSTO","offers":[dict(offer, url=URL+"?variant=2"),offer]}
        html = '<script type="application/ld+json">'+json.dumps(p)+'</script>'
        self.assertEqual({r["url"] for r in live.details(html,URL)}, {URL,URL+"?variant=2"})
        self.assertEqual(live.details(html,URL+"?variant=3"),[])

    def test_no_http_without_permission_or_trusted_host(self):
        with patch("live_sources.read", side_effect=AssertionError):
            r = call("verificar_fichas",{"urls":[AMZ,"https://example.org/products/x"]})
        self.assertEqual([x["resultado"] for x in r["cobertura"]], ["pendiente_permiso","enlace_sin_adaptador_de_ficha"])
        self.assertFalse(live.trusted_host("amazon_jp", "https://sub.amazon.co.jp/dp/B0012336NM"))

    def test_ml_publication_catalog_and_variations(self):
        ml = "https://articulo.mercadolibre.com.mx/MLM-123456-something"
        self.assertIsNone(live.ml_item("https://www.mercadolibre.com.mx/p/MLM123456"))
        self.assertEqual(live.ml_item(ml),"MLM123456")
        item = {"id":"MLM123456","site_id":"MLM","permalink":ml,"title":"Canon","status":"active","available_quantity":1}
        self.assertEqual(live.ml_rows(json.dumps(item),item["id"])[0]["stock"],"disponible")
        self.assertEqual(live.ml_rows(json.dumps(dict(item,variations=[{"id":3}])),item["id"]),[])

    def test_redirects_and_robots_denial(self):
        class Guard:
            def cached(self,*args):
                return (["User-agent: *","Disallow: /*?variant="],0)
        self.assertEqual(live.permitted(Guard(),"akeeni",URL+"?variant=3")["result"],"robots_denegado")
        self.assertIsNone(live.NoRedirect().redirect_request(None,None,None,None,None,None))

    def test_woo_currency_and_nonpurchasable_variant(self):
        item = {"name":"XSTO","permalink":URL,"type":"variable","is_in_stock":True,"is_purchasable":True,
                "prices":{"price":"8499","currency_code":"USD","currency_minor_unit":2}}
        s = woo_public.parse(json.dumps([item]),"detail",URL)[0]
        self.assertEqual((s["stock"],s["precio"]),("desconocido","84.99"))
        self.assertEqual(woo_public.parse(json.dumps([item]),"detail",URL+"wrong/"),[])

    def test_all_market_routes_do_not_require_model(self):
        r = call("planificar_busqueda",{"productos":[{"categoria":"merino", "caracteristicas":"cierre completo"}]})
        self.assertIn("amazon_mx",r["productos"][0]["rutas"])
        self.assertIn("mercari",r["productos"][0]["rutas"])
        self.assertNotIn("seiko_mx",r["productos"][0]["rutas"])
        self.assertNotIn("canon_mx",r["productos"][0]["rutas"])
        with self.assertRaises(ValueError):
            call("planificar_busqueda",{"productos":[{}]})

    def test_shopify_exact_variant(self):
        html = '<meta property="og:price:currency" content="MXN">'
        data = {"handle":"srpk87","title":"SRPK87","vendor":"Seiko",
                "variants":[{"sku":"SRPK87","id":123,"available":False,"price":1011000}]}
        url = "https://seikomexico.com/products/srpk87"
        r = shopify_public.variants(html,json.dumps(data),url)[0]
        self.assertEqual((r["modelo"],r["precio"],r["stock"]),("SRPK87","10110.00","agotado"))
        self.assertEqual(shopify_public.variants(html,json.dumps(data),url+"?variant=2"),[])
        self.assertEqual(shopify_public.variants("",json.dumps(data),url),[])

    def test_legacy_import_is_dated_pending(self):
        with catalog.database() as c:
            r = import_report({"observedAt":"2025-01-01","offers":[{"url":URL,"model":"XSTO","stock":"in"}]}, c)
        self.assertEqual(r["aceptadas"],1)
        self.assertEqual(self.read()[0]["estado"],"pendiente")
        self.assertTrue(self.read()[0]["fecha"].startswith("2025-01-01"))

    def test_concurrent_retry(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=3) as pool:
            keys = list(pool.map(lambda _: self.add(BASE)[0], range(6)))
        self.assertEqual(len(set(keys)),1)
        self.assertEqual(len(call("historial_precios",{"id":keys[0]})["observaciones"]),1)

    def test_unknown_size_and_variant_are_pending(self):
        with catalog.database() as c:
            catalog.record(c,dict(BASE,modelo="3XM02534_001"),"ficha_local",True)
        rows = self.read({"modelo":"3XM02534","caracteristicas":"talla S"})
        self.assertEqual(rows[0]["estado"],"pendiente")
        self.assertIn("variante_por_confirmar",rows[0]["senales"])

    def test_launchd_no_secrets(self):
        value = plistlib.loads(plistlib.dumps(plist(Path("/bin/false"),Path("/tmp/profile.yaml"))))
        self.assertNotIn("EnvironmentVariables", value)
        self.assertEqual(value["ProgramArguments"][-1],"/tmp/profile.yaml")
