"""Offline regression tests for the 0.3.2 workers. No marketplace requests."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import catalog
import commerce_tools as tools
import continuation
from marketplaces import identity
from search_terms import classify, market_relevant

CANON = {"marca":"Canon","modelo":"G3170","categoria":"impresora"}
SEIKO = {"marca":"Seiko","modelo":"SRPK87","categoria":"reloj"}
FILA = {"marca":"FILA","modelo":"3XM02534","categoria":"tenis"}
AMZ = "https://www.amazon.com.mx/dp/B0012336NM"
URL = "https://seikomexico.com/products/srpk87"

class Workers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(catalog,"DATA",Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)

    def test_specialty_routes(self):
        self.assertFalse(market_relevant(CANON,"seiko_mx"))
        self.assertFalse(market_relevant(FILA,"canon_mx"))
        self.assertTrue(market_relevant(SEIKO,"seiko_mx"))
        self.assertTrue(market_relevant(CANON,"mercadolibre"))
        self.assertTrue(market_relevant({"descripcion":"corbata delgada de punto"},"tie_store"))
        args = {"productos":[CANON,SEIKO,FILA],"tiendas":["seiko_mx","canon_mx","amazon_mx"]}
        p = catalog.plan(args,log=False)["productos"]
        self.assertNotIn("seiko_mx",p[0]["rutas"])
        run = continuation.start(args,[])
        status,_ = continuation.pending(run)
        self.assertEqual(status["tareas_por_estado"],{"pendiente":5})

    def test_concurrent_independent_sources(self):
        entered = threading.Event()
        release = threading.Event()
        def amazon(target):
            entered.set()
            if not release.wait(3):
                raise AssertionError("Independent workers did not overlap")
            return {"tienda":"amazon_mx","ids":[],"consultas_http":0,"segundos":0,"resultado":"test"}
        def batch(jobs):
            self.assertTrue(entered.wait(3))
            self.assertTrue(all(m=="seiko_mx" for m,_,_ in jobs))
            release.set()
            return [{"tienda":m,"url":u,"etapa":s,"ids":["synthetic"],"consultas_http":0,"segundos":0,"resultado":"test"} for m,u,s in jobs]
        with patch("live_sources.allowed",return_value={"amazon_crawler","seiko_mx"}), patch("live_sources.batch",side_effect=batch), patch("amazon_batch.run",side_effect=amazon):
            r=tools.call("buscar_lote",{"productos":[CANON,SEIKO,FILA],"tiendas":["amazon_mx","seiko_mx"]})
        self.assertEqual(len(r["cobertura"]),2)

    def test_batch_receipts_retry_and_isolation(self):
        run=continuation.start({"productos":[SEIKO],"tiendas":["seiko_mx","amazon_mx"]},[])
        s,_=continuation.pending(run)
        tasks={r["tienda"]:r["tarea"] for r in s["pendientes"]}
        good={"fuente":"web","continuacion":run,"tarea":tasks["seiko_mx"],"resultado":"con_resultados","resultados_web":[{"url":URL,"title":"Seiko SRPK87"}]}
        bad={"fuente":"web","continuacion":run,"tarea":"0"*64,"resultado":"sin_resultados","fichas":[]}
        r=tools.call("incorporar_lote",{"tareas":[good,bad,good]})
        self.assertEqual((r["procesadas"],r["correctas"]),(3,2))
        s,_=continuation.pending(run)
        self.assertEqual(s["ofertas_externas_unicas"],1)
        self.assertEqual(s["tareas_por_estado"]["con_resultados"],1)

    def test_bounded_expansion(self):
        run=continuation.start({"productos":[CANON],"tiendas":["amazon_mx"]},[])
        for _ in range(2):
            s,_=continuation.pending(run)
            self.assertEqual(len(s["pendientes"]),1)
            tools.call("incorporar_fichas",{"fuente":"web","continuacion":run,"tarea":s["pendientes"][0]["tarea"],"resultado":"sin_resultados","fichas":[]})
        s,_=continuation.pending(run)
        self.assertEqual(s["tareas_por_estado"],{"sin_resultados":2})
        self.assertEqual(s["pendientes"],[])

    def test_amazon_identity_preserves_sellers_and_variants(self):
        self.assertEqual(identity(AMZ),identity(AMZ+"?th=1&psc=1"))
        self.assertNotEqual(identity(AMZ+"?smid=A"),identity(AMZ+"?smid=B"))
        self.assertNotEqual(identity(AMZ+"?variant=A"),identity(AMZ+"?variant=B"))
        with catalog.database() as c:
            a=catalog.record(c,{"url":AMZ,"titulo":"Canon G3170"},"web")
            b=catalog.record(c,{"url":AMZ+"?th=1","titulo":"Canon G3170"},"web")
            self.assertEqual(a,b)

    def test_verified_manufacturer_category_only(self):
        row={"titulo":"SRPK87","marca":"Seiko","modelo":"SRPK87","tienda":"seiko_mx","fuente":"ficha_local","comprobada":True}
        self.assertEqual(classify(row,SEIKO)[0],[])
        self.assertIn("categoria_pendiente",classify(dict(row,comprobada=False),SEIKO)[0])
        self.assertIn("caracteristicas_pendiente",classify(row,dict(SEIKO,caracteristicas="titanio"))[0])
        self.assertTrue(classify({"titulo":"Kit 4 Tintas Canon G3170"},CANON)[2])

if __name__=="__main__":
    unittest.main()
