import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import amazon_batch
import catalog
import commerce_tools as tools
import continuation
import japan_api
import shopify_public
from instalar_servicio import loopback_port
from search_terms import queries

TARGET = {"marca":"AKEENi","modelo":"XSTO","categoria":"cartera"}
URL = "https://akeeni.com/product/xsto-wallet/"


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = patch.object(catalog,"DATA",Path(tmp.name))
        data.start()
        self.addCleanup(data.stop)

    def test_wallet_phone_mount_and_missing_metadata(self):
        with catalog.database() as c:
            for name,path in (("XSTO Wallet",URL),("XSTO Phone Mount","https://akeeni.com/product/xsto-phone/")):
                catalog.record(c,dict(url=path,titulo=name,marca="AKEENi",precio=80,moneda="USD",stock="disponible"),"local",True)
        r = tools.call("planificar_busqueda",{"productos":[TARGET],"tiendas":["akeeni"]})["productos"][0]
        self.assertEqual([(x["titulo"],x["estado"],x["coincidencia"]) for x in r["observaciones"]],
                         [("XSTO Wallet","verificada","exacta")])
        self.assertEqual(r["descartadas_muestra"][0]["coincidencia"],"falso_positivo")
        self.assertIn("search=XSTO&",r["rutas"]["akeeni"])
        self.assertEqual(queries({"descripcion":"AKEENi XSTO cartera"},"akeeni")[0],"XSTO")

    def test_exploratory_regional_queries(self):
        self.assertIn("knit",queries({"descripcion":"corbatas delgadas de punto"},"ebay")[0])
        self.assertIn("中古",queries({"descripcion":"prendas japonesas usadas"},"mercari")[0])
        self.assertIn("AllSaints",queries({"marca":"AllSaints","descripcion":"sudadera"},"ebay")[0])

    def test_continuation_state_and_partial_replay(self):
        query = {"productos":[TARGET],"tiendas":["akeeni"]}
        run = continuation.start(query,[])
        s,_ = continuation.pending(run)
        task = s["pendientes"][0]["tarea"]
        args = {"fuente":"web","continuacion":run,"tarea":task,"resultado":"parcial",
                "resultados_web":[{"url":URL,"title":"AKEENi XSTO Wallet","snippet":"XSTO","tipo_evidencia":"indice"}]}
        a = tools.call("incorporar_fichas",args)
        tools.call("incorporar_fichas",dict(args,resultado="con_resultados"))
        b = tools.call("incorporar_fichas",args)
        self.assertEqual(a["ids"],b["ids"])
        with patch("live_sources.read",side_effect=AssertionError):
            s = tools.call("buscar_lote",{"continuacion":run})
        self.assertEqual(s["tareas_por_estado"],{"con_resultados":1})
        self.assertEqual(s["externas_verificadas"],0)
        self.assertEqual(s["tiendas_con_lectura_http_local"],[])
        self.assertEqual(s["ofertas_externas_unicas"],1)
        self.assertEqual(continuation.verification_target(run,task,[URL]),TARGET)
        with self.assertRaises(ValueError):
            continuation.verification_target(run,task,["https://akeeni.com/product/other/"])
        with catalog.database() as c:
            v = catalog.record(c,{"url":URL,"titulo":"XSTO Wallet","marca":"AKEENi","vendedor":"AKEENi",
                "precio":80,"moneda":"USD","stock":"disponible"},"ficha_local",True)
        continuation.link_verification(run,task,[{"url":URL,"ids":[v]}])
        self.assertEqual(continuation.pending(run)[0]["externas_verificadas"],1)
        with self.assertRaises(ValueError):
            tools.call("incorporar_fichas",dict(args,tarea="0"*64))

    def test_zero_expands_without_claiming_store_read(self):
        run = continuation.start({"productos":[{"marca":"Canon","modelo":"G3170"}],"tiendas":["mercadolibre"]},[])
        task = continuation.pending(run)[0]["pendientes"][0]["tarea"]
        args = {"continuacion":run,"tarea":task,"fuente":"web","resultado":"sin_resultados","fichas":[]}
        tools.call("incorporar_fichas",args)
        tools.call("incorporar_fichas",args)
        s,_ = continuation.pending(run)
        self.assertEqual(s["tareas_por_estado"],{"pendiente":1,"sin_resultados":1})
        self.assertEqual(s["tiendas_con_lectura_http_local"],[])
        self.assertEqual(s["tiendas_con_consulta_externa_reportada"],["mercadolibre"])

    def test_shop_provenance_currency_and_retry(self):
        v = {"id":"var1","url":URL+"?utm_source=shop","title":"XSTO","price":{"amount":8499,"currency":"USD"},
             "availability":{"available":True},"seller":{"name":"AKEENi"}}
        ids = tools.call("incorporar_fichas",{"fuente":"Shop","variantes_shop":[v,v]})["ids"]
        self.assertEqual(len(ids),1)
        r = tools.call("historial_precios",{"id":ids[0]})["observaciones"][0]
        self.assertEqual((r["precio"],r["comprobada"],r["evidencia_original"]["price"]["amount"]),("84.99",False,8499))
        self.assertNotIn("utm_",r["evidencia_original"]["url"])

    def test_undated_index_does_not_overwrite_verified(self):
        with catalog.database() as c:
            offer = dict(url=URL,titulo="XSTO Wallet",precio=80,moneda="USD",stock="disponible")
            key = catalog.record(c,offer,"local",True)
            catalog.record(c,dict(offer,stock="agotado"),"indice")
            row = c.execute("SELECT * FROM offer WHERE id=?",(key,)).fetchone()
            self.assertEqual(catalog.view(row)["estado"],"verificada")

    def test_legacy_budget_and_errors(self):
        with patch("store_guard.StoreGuard.status",return_value={"stores":{"amazon":{"navigations_last_hour":20}}}), \
             patch("buenfin_mcp.search",side_effect=AssertionError):
            self.assertEqual(amazon_batch.run({"marca":"Canon","modelo":"G3170"})["resultado"],"rate_limited")
        with patch("store_guard.StoreGuard.status",return_value={"stores":{}}), \
             patch("buenfin_mcp.search",return_value={"tarjetas":[{"title":"Canon G3170","url":"https://www.amazon.com.mx/dp/B0012336NM"}],
                   "other_details":[],"candidates":[],"coverage":{"amazon":"incomplete"},"audit":[{"source":"live","stage":"search"}]}) as legacy:
            r = amazon_batch.run({"marca":"Canon","modelo":"G3170"})
        self.assertEqual((r["consultas_http"],len(r["ids"])),(1,1))
        self.assertTrue(legacy.call_args.kwargs["include_cards"])

    def test_japan_requires_registration_and_maps_catalog_currency(self):
        with patch("japan_api.secret",return_value=None):
            self.assertIsNone(japan_api.request("rakuten","https://search.rakuten.co.jp/search/mall/XSTO/"))
        p = {"itemUrl":"https://item.rakuten.co.jp/shop/code/","itemName":"Seiko SRPE51K1","itemPrice":100,
             "shopName":"Shop","availability":1}
        r = japan_api.rows("rakuten",json.dumps({"Items":[p]}))[0]
        self.assertEqual((r["moneda"],r["stock"]),("JPY","disponible"))
        y = {"url":"https://store.shopping.yahoo.co.jp/shop/foo.html","name":"着物","inStock":False,"price":100}
        self.assertEqual(japan_api.rows("yahoo_shopping",json.dumps({"hits":[y]}))[0]["stock"],"agotado")

    def test_shop_variant_across_sources_and_sellers(self):
        url = "https://www.thetiestore.co.uk/products/a-tie?variant=12"
        shop = {"url":url,"title":"Skinny Knit Tie","id":"gid://shopify/ProductVariant/12","seller":{"name":"The Tie Store"}}
        imported = tools.call("incorporar_fichas",{"fuente":"Shop","variantes_shop":[shop]})["ids"][0]
        page = '<meta property="og:price:currency" content="GBP">'
        data = {"handle":"a-tie","title":"Skinny Knit Tie","variants":[{"id":12,"price":1999,"available":True}]}
        observed = shopify_public.variants(page,json.dumps(data),url)[0]
        with catalog.database() as c:
            key = catalog.record(c,observed,"ficha_local",True)
            other = catalog.record(c,dict(observed,vendedor="Otro vendedor"),"externa")
        self.assertEqual(key,imported)
        self.assertNotEqual(key,other)
        self.assertEqual((observed["precio"],observed["moneda"]),("19.99","GBP"))
        self.assertEqual(len(catalog.history({"id":key})["observaciones"]),2)

    def test_source_metrics_deduplicate_and_recover_continuation(self):
        run = continuation.start({"productos":[TARGET],"tiendas":["akeeni"]},[])
        task = continuation.pending(run)[0]["pendientes"][0]["tarea"]
        args = {"continuacion":run,"tarea":task,"fuente":"web","resultado":"parcial","fichas":[{"url":URL,"titulo":"XSTO Wallet"}]}
        for _ in range(2):
            tools.call("incorporar_fichas",args)
        report = tools.call("metricas_buenfin",{})
        self.assertEqual(report["continuaciones_recientes"][0]["continuacion"],run)
        self.assertEqual(report["rendimiento_externo_24h"][0]["publicaciones_unicas"],1)
        self.assertEqual(report["consultas_externas_24h"][0]["consultas"],1)
        self.assertEqual(continuation.pending(run)[0]["tiendas_con_consulta_externa_reportada"],["akeeni"])

    def test_login_health_requires_loopback(self):
        self.assertEqual(loopback_port("http://127.0.0.1:8123"),8123)
        with self.assertRaises(ValueError):
            loopback_port("https://example.com:8888")


if __name__=="__main__":
    unittest.main()
