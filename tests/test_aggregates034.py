"""Offline tests for federated signals; never request merchant pages."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import aggregate_sources as agg
import catalog
import continuation
import commerce_tools as tools
import japan_api

P={"marca":"Canon","modelo":"G3170","categoria":"impresora","mercado":"MX"}
class Aggregates(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(catalog,"DATA",Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)

    def test_registry_and_scope(self):
        plan=tools.call("planificar_busqueda",{"productos":[P],"modo":"descubrimiento","agregadores":True})
        routes=plan["productos"][0]["fuentes_agregadas"]
        self.assertEqual(len(routes),12)
        self.assertTrue(all("G3170" in r["query"] for r in routes))
        jp=agg.routes({"marca":"Seiko","modelo":"SBSA253","mercado":"JP"})
        self.assertEqual({r["dominio"] for r in jp},{"shopping.yahoo.co.jp","kakaku.com"})
        self.assertIsNone(agg.domain_for("https://store.shopping.yahoo.co.jp/shop/sbsa253.html"))

    def test_signal_never_becomes_offer(self):
        run=continuation.start({"productos":[P],"tiendas":["independiente"],"modo":"descubrimiento","agregadores":True},[])
        s,_=continuation.pending(run)
        self.assertEqual(s["tareas_por_estado"],{"pendiente":13})
        task=next(t for t in s["pendientes"] if t.get("dominio")=="preciazo.mx")
        rec={"fuente":"web","continuacion":run,"tarea":task["tarea"],"fichas":[
            {"url":"https://preciazo.mx/p/g3170","titulo":"Canon G3170","precio":2999,"moneda":"MXN","stock":"disponible"}]}
        r=tools.call("incorporar_fichas",rec)
        self.assertEqual(r["senales_distintas"],1)
        self.assertEqual(r["publicaciones_distintas"],0)
        self.assertIsNone(r["argumentos_verificar"])
        tools.call("incorporar_fichas",rec)
        s,_=continuation.pending(run)
        self.assertEqual(s["senales_agregadas_unicas"],1)
        self.assertEqual(s["ofertas_externas_unicas"],0)
        self.assertEqual(s["senales_muestra"][0]["estado"],"senal_pendiente")
        self.assertEqual(tools.call("metricas_buenfin",{})["publicaciones_unicas"],0)
        bad=dict(rec,adjuntar_evidencia=True,fichas=[{"url":"https://www.amazon.com.mx/dp/B0012336NM"}])
        with self.assertRaises(ValueError):
            tools.call("incorporar_fichas",bad)

    def test_old_behavior_and_empty_receipt(self):
        args={"productos":[P],"tiendas":["independiente"],"modo":"descubrimiento"}
        self.assertEqual(continuation.pending(continuation.start(args,[]))[0]["tareas_por_estado"],{"pendiente":1})
        run=continuation.start(dict(args,agregadores=True),[])
        task=continuation.pending(run)[0]["pendientes"][0]
        r=tools.call("incorporar_lote",{"tareas":[{"fuente":"web","continuacion":run,"tarea":task["tarea"],"resultado":"error","fichas":[]}]})
        self.assertEqual(r["correctas"],1)
        self.assertEqual(continuation.pending(run)[0]["senales_agregadas_unicas"],0)

    def test_authorized_catalog_page_sizes(self):
        with patch("japan_api.secret",return_value="test-fixture"):
            yahoo,_=japan_api.request("yahoo_shopping","https://shopping.yahoo.co.jp/search?p=SBSA253")
            rakuten,_=japan_api.request("rakuten","https://search.rakuten.co.jp/search/mall/SBSA253/")
        self.assertIn("results=50",yahoo)
        self.assertIn("hits=30",rakuten)

if __name__=="__main__":
    unittest.main()
