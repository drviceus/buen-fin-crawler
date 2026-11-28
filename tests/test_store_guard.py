import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from store_guard import StoreGuard, MIN_GAP, WINDOW, MAX_NAVIGATIONS, NETWORK_COOLDOWN, TTL
from crawler import guarded_page

class Clock:
    def __init__(self): self.now=100000.0
    def time(self): return self.now
    def sleep(self,seconds): self.now+=seconds

class StoreGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock=Clock()
        self.path=Path(self.tmp.name)/"private"/"test.sqlite3"
        self.g=StoreGuard(self.path,self.clock.time,self.clock.sleep)
    def reopen(self):
        return StoreGuard(self.path,self.clock.time,self.clock.sleep)
    def test_initial_amazon_pause_persists(self):
        self.assertEqual(self.g.acquire("amazon")["result"],"paused")
        self.assertEqual(self.reopen().acquire("amazon")["result"],"paused")
        self.assertEqual(self.g.status()["stores"]["amazon"]["navigations_last_hour"],0)
    def test_gap_and_exclusive_navigation(self):
        self.assertIsNone(self.g.acquire("mercadolibre"))
        self.assertEqual(self.reopen().acquire("mercadolibre")["result"],"busy")
        self.g.finish("mercadolibre",{"result":"ok"})
        start=self.clock.time()
        self.assertIsNone(self.reopen().acquire("mercadolibre"))
        self.assertGreaterEqual(self.clock.time()-start,MIN_GAP)
    def test_hour_budget(self):
        for _ in range(MAX_NAVIGATIONS):
            self.assertIsNone(self.g.acquire("liverpool"))
            self.g.finish("liverpool",{"result":"ok"})
        self.assertEqual(self.reopen().acquire("liverpool")["result"],"rate_limited")
        self.clock.sleep(WINDOW+1)
        self.assertIsNone(self.g.acquire("liverpool"))
    def test_access_block_is_persistent_and_per_store(self):
        self.assertIsNone(self.g.acquire("liverpool"))
        self.g.finish("liverpool",{"result":"blocked","status":403,"reason":"access control"})
        self.clock.sleep(7*86400)
        self.assertEqual(self.reopen().acquire("liverpool")["result"],"paused")
        self.assertIsNone(self.g.acquire("walmart"))
    def test_network_cooldown(self):
        self.assertIsNone(self.g.acquire("walmart"))
        self.g.finish("walmart",{"result":"network_error"})
        self.assertEqual(self.reopen().acquire("walmart")["result"],"paused")
        self.clock.sleep(NETWORK_COOLDOWN+1)
        self.assertIsNone(self.reopen().acquire("walmart"))
    def test_server_error_cooldown(self):
        self.assertIsNone(self.g.acquire("palacio"))
        self.g.finish("palacio",{"result":"http_error","status":503})
        self.assertTrue(self.reopen().status()["stores"]["palacio"]["paused"])
    def test_cache_ttl_and_persistence(self):
        self.g.save("walmart","search","k",{"data":[1]})
        self.g.save("walmart","detail","k",{"data":[2]})
        self.assertEqual(self.reopen().cached("walmart","search","k")[0],{"data":[1]})
        self.clock.sleep(TTL["detail"]+1)
        self.assertIsNone(self.g.cached("walmart","detail","k"))
        self.assertIsNotNone(self.g.cached("walmart","search","k"))
        self.clock.sleep(TTL["search"])
        self.assertIsNone(self.g.cached("walmart","search","k"))
    def test_resume_keeps_budget(self):
        self.g.acquire("liverpool")
        self.g.finish("liverpool",{"result":"blocked","status":429})
        self.g.resume("liverpool")
        g=self.reopen()
        self.assertFalse(g.status()["stores"]["liverpool"]["paused"])
        self.assertEqual(g.status()["stores"]["liverpool"]["navigations_last_hour"],1)
    def test_guarded_search_does_not_navigate_when_paused(self):
        with patch("crawler.load_page") as load:
            data,event=guarded_page(self.g,None,"https://www.amazon.com.mx/s?k=Canon",8,"amazon","search","G3170")
            self.assertIsNone(data)
            self.assertEqual(event["result"],"paused")
            load.assert_not_called()
    def test_guarded_search_uses_cache(self):
        from types import SimpleNamespace
        url="https://www.liverpool.com.mx/tienda?s=Canon"
        html='<a href="/tienda/pdp/canon-g3170/123">Canon G3170</a>'
        page=SimpleNamespace(url=url)
        with patch("crawler.load_page",return_value=(html,{"result":"ok","status":200,"final_url":url})) as load:
            data,first=guarded_page(self.g,page,url,8,"liverpool","search","G3170")
            again,second=guarded_page(self.reopen(),page,url,8,"liverpool","search","G3170")
            self.assertEqual(data,again)
            self.assertEqual(first["source"],"live")
            self.assertEqual(second["source"],"cache")
            self.assertEqual(load.call_count,1)
    def test_failed_search_never_cached(self):
        url="https://www.walmart.com.mx/search?q=Canon"
        with patch("crawler.load_page",return_value=(None,{"result":"network_error"})) as load:
            guarded_page(self.g,None,url,8,"walmart","search","G3170")
            data,event=guarded_page(self.reopen(),None,url,8,"walmart","search","G3170")
            self.assertIsNone(data)
            self.assertEqual(event["result"],"paused")
            self.assertEqual(load.call_count,1)

if __name__=="__main__":
    unittest.main()
