"""Offline regression tests for discovery, scope, and selective Amazon verification."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import catalog
import continuation
import discovery
import commerce_tools as tools
import amazon_batch
from search_terms import queries, classify

TARGET={"marca":"Canon","modelo":"G3170","categoria":"impresora","mercado":"MX"}
AMZ="https://www.amazon.com.mx/dp/B0012336NM"
class Discovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(catalog,"DATA",Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)

    def test_directory_reuse_and_scope(self):
        base={"productos":[TARGET],"tiendas":["independiente"],"modo":"descubrimiento"}
        run=continuation.start(base,[])
        task=continuation.pending(run)[0]["pendientes"][0]
        self.assertIn("México",task["ejecutar_una"]["web"]["query"])
        hit={"url":"https://example.org/products/canon-g3170","title":"Canon G3170 multifuncional"}
        with patch("live_sources.read",side_effect=AssertionError("No HTTP")):
            tools.call("incorporar_fichas",{"fuente":"web","continuacion":run,"tarea":task["tarea"],"resultados_web":[hit]})
            s,_=continuation.pending(run)
            scoped=s["pendientes"][0]
            self.assertEqual(scoped["ejecutar_una"]["tinyfish.search"]["include_domains"],"example.org")
            self.assertNotIn("shop.search_catalog",scoped["ejecutar_una"])
            self.assertEqual(s["dominios_con_publicaciones_incorporadas"],["example.org"])
            with self.assertRaises(ValueError):
                tools.call("incorporar_fichas",{"fuente":"web","continuacion":run,"tarea":scoped["tarea"],"resultados_web":[dict(hit,url="https://other.org/products/canon-g3170")]})
            p=tools.call("planificar_busqueda",base)["productos"][0]
            self.assertEqual(p["comercios_aprendidos"][0]["dominio"],"example.org")
            self.assertEqual(p["comercios_aprendidos"][0]["acceso"],"solo_descubrimiento_externo")
            self.assertEqual(continuation.pending(continuation.start(base,[]))[0]["tareas_por_estado"],{"pendiente":2})

    def test_unknown_search_page_not_directory(self):
        with catalog.database() as c:
            catalog.record(c,{"url":"https://example.org/search","titulo":"Canon G3170 multifuncional"},"web")
            self.assertEqual(discovery.directory(c,TARGET),[])

    def test_native_language_and_mfp(self):
        q=queries({"categoria":"prenda","descripcion":"japonesa usada masculina kimono","alternativas":["男着物 中古"]},"mercari")
        self.assertEqual(q[0],"男着物 中古")
        self.assertEqual(classify({"titulo":"Canon G3170 Multifuncional"},TARGET)[0],[])

    def test_amazon_discovery_has_no_details(self):
        response={"tarjetas":[{"title":"Canon G3170","url":AMZ}],"other_details":[],"candidates":[],
                  "coverage":{"amazon":"incomplete"},"audit":[{"stage":"search","source":"live"}]}
        with patch("store_guard.StoreGuard.status",return_value={"stores":{}}),patch("buenfin_mcp.search",return_value=response) as crawler:
            r=amazon_batch.run(TARGET,discovery_only=True)
            self.assertEqual(crawler.call_args.kwargs["max_details"],0)
        self.assertEqual((r["consultas_http"],r["fichas_abiertas"],r["etapa"]),(1,0,"descubrimiento"))

    def test_selective_amazon_verification(self):
        import datetime
        now=datetime.datetime.now(datetime.timezone.utc).isoformat()
        row={"url":AMZ,"title":"Canon G3170 multifuncional","match":True,"brand":"Canon","seller":"Amazon México",
             "stock":True,"price":2999,"currency":"MXN","checked_at":now}
        response={"candidates":[row],"other_details":[],"audit":[{"url":AMZ,"stage":"detail","source":"live","result":"ok"}]}
        with patch("live_sources.allowed",return_value={"amazon_crawler"}),patch("live_sources.batch",return_value=[]),patch("buenfin_mcp.search",return_value=response) as crawler:
            r=tools.call("verificar_fichas",{"urls":[AMZ],"producto":TARGET})
            self.assertEqual(crawler.call_args.kwargs["seed_urls"],[AMZ])
            self.assertEqual(crawler.call_args.kwargs["max_details"],0)
            self.assertEqual(r["cobertura"][0]["observaciones"][0]["estado"],"verificada")
        with patch("buenfin_mcp.search",return_value=dict(response,candidates=[],other_details=[dict(row,seller="Otro vendedor")])):
            r=amazon_batch.verify(TARGET,[AMZ])
            # An ineligible result cannot manufacture a positive verification.
            with catalog.database() as c:
                self.assertEqual(catalog.view(c.execute("SELECT * FROM offer WHERE id=?",(r[0]["ids"][0],)).fetchone(),TARGET)["estado"],"pendiente")

    def test_shortlist_keeps_evidence_and_currency(self):
        rows=[{"url":"https://example.org/products/a","estado":"descartada","precio":"1","moneda":"MXN"},
              {"url":"https://example.org/products/b","estado":"pendiente","precio":"200","moneda":"MXN","referencia_exacta":True,"tipo_evidencia":"ficha_abierta"},
              {"url":"https://example.org/products/c","estado":"pendiente","precio":"100","moneda":"MXN","referencia_exacta":True,"tipo_evidencia":"ficha_abierta"},
              {"url":"https://other.org/products/d","estado":"pendiente","precio":"5","moneda":"USD","referencia_exacta":True}]
        self.assertEqual(discovery.shortlist(rows,2),[rows[2]["url"],rows[3]["url"]])
        with catalog.database() as c:
            id=catalog.record(c,{"url":rows[1]["url"],"titulo":"Canon G3170","tipo_evidencia":"ficha_abierta","stock":"disponible","precio":200,"moneda":"MXN"},"web")
            v=catalog.view(c.execute("SELECT * FROM offer WHERE id=?",(id,)).fetchone(),TARGET)
            self.assertEqual(v["estado"],"pendiente")
            self.assertEqual(v["nivel_evidencia"],"ficha_externa_reportada")
            self.assertEqual(v["vigencia_evidencia"],"fecha_fuente_desconocida")

if __name__=="__main__":
    unittest.main()
