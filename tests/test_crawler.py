import unittest, sys, json, shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from crawler import *

AMZ='https://www.amazon.com.mx/dp/B0D84C644J'
ML='https://www.mercadolibre.com.mx/reloj-seiko-srpk87/p/MLM123456'
def detail(title='Seiko SRPK87', brand='Seiko', model='SRPK87', price=8110, availability='InStock', ship=1503.18):
    p={'@type':'Product','name':title,'brand':{'name':brand},'model':model,'offers':{'@type':'Offer','price':price,'priceCurrency':'MXN','availability':'https://schema.org/'+availability,'itemCondition':'https://schema.org/NewCondition','seller':{'name':'Demo seller'}}}
    if ship is not None:p['offers']['shippingDetails']={'shippingRate':{'value':ship,'currency':'MXN'}}
    return '<html><head><script type="application/ld+json">'+json.dumps(p)+'</script></head><body><h1>'+title+'</h1></body></html>'
class Tests(unittest.TestCase):
    def test_brand_match_structured_metadata(self):
        self.assertTrue(brand_matches('Canon Inc.', 'Canon'))
        self.assertTrue(brand_matches('SEIKO', 'Seiko'))
        self.assertFalse(brand_matches('Ryscom', 'Canon'))
        self.assertFalse(brand_matches('Genérico', 'Canon'))
        self.assertIsNone(brand_matches(None, 'Canon'))
        self.assertFalse(brand_matches('Canonical', 'Canon'))
    def test_generic_masculine_brand(self):
        r=parse_detail(detail(title='Tinta para Canon G3170',brand='Genérico',model='G3170'),AMZ,'amazon',['G3170'])
        self.assertIn('marca genérica o no acreditada',r['flags'])
    def test_price_formats(self):
        self.assertEqual(amount('$8,110.00'),8110); self.assertEqual(amount('3.669,14'),3669.14)
    def test_model(self):
        self.assertTrue(model_match('Seiko SRPK87K1',['SRPK87'])); self.assertFalse(model_match('Seiko SRPK69',['SRPK87'])); self.assertFalse(model_match('Seiko SRPD51',['SRPE51']))
    def test_amazon_search(self):
        html='<div data-component-type="s-search-result" data-asin="B0D84C644J"><h2>Seiko SRPK87</h2></div>'*2
        self.assertEqual(len(parse_search(html,AMZ,'amazon')),1)
    def test_amazon_preserve_card_title(self):
        html='<div data-component-type="s-search-result" data-asin="B0012336NM"><h2><span>Canon G3170 multifuncional</span></h2><a href="/dp/B0012336NM">$2,999</a><a href="/dp/B0012336NM">Ver detalles</a></div>'
        cards=parse_search(html,AMZ,'amazon')
        self.assertEqual(len(cards),1)
        self.assertEqual(cards[0]['title'],'Canon G3170 multifuncional')
        self.assertTrue(model_match(cards[0]['title'],['G3170']))
    def test_product_type(self):
        include='impresora|multifuncional'
        exclude='compatible con Canon|compatible para Canon|botella de tinta|tinta para impresora|cartucho|cabezal|tanque de mantenimiento|kit de tintas'
        self.assertTrue(title_relevant('Canon Impresora Multifuncional Wi-Fi G3170 de Tanque de tintas',include,exclude))
        self.assertFalse(title_relevant('Ryscom Tinta para Impresora Compatible con Canon Pixma G3170',include,exclude))
        self.assertFalse(title_relevant('Canon Botella de Tinta GI-11 Amarilla para G3170',include,exclude))
        self.assertTrue(title_relevant('Canon Botella de Tinta GI-11 para G3170'))
    def test_ml_search(self):
        html='<a class="poly-component__title" href="'+ML+'">Seiko SRPK87</a>'
        self.assertEqual(parse_search(html,ML,'mercadolibre')[0]['url'],ML)
    def test_total(self):
        r=parse_detail(detail(),AMZ,'amazon',['SRPK87']); self.assertEqual(r['total_before_unconfirmed_taxes'],9613.18); self.assertTrue(r['stock']); self.assertTrue(r['match'])
    def test_unknown_shipping(self):
        r=parse_detail(detail(ship=None),AMZ,'amazon',['SRPK87']); self.assertIsNone(r['shipping']); self.assertIsNone(r['total_before_unconfirmed_taxes'])
    def test_free_shipping(self):
        r=parse_detail(detail(ship=0),ML,'mercadolibre',['SRPK87']); self.assertEqual(r['shipping'],0); self.assertEqual(r['total_before_unconfirmed_taxes'],8110)
    def test_out_of_stock(self):
        r=parse_detail(detail(availability='OutOfStock'),ML,'mercadolibre',['SRPK87']); self.assertFalse(r['stock'])
    def test_risk(self):
        r=parse_detail(detail(brand='As described',model='FW-012'),ML,'mercadolibre',['SRPK87']); self.assertIn('marca genérica o no acreditada',r['flags']); self.assertIn('modelo de ficha no coincide',r['flags'])
    def test_other_model(self):
        r=parse_detail(detail(title='Seiko SRPE53',model='SRPE53'),ML,'mercadolibre',['SRPE51']); self.assertFalse(r['match'])
    def test_dom_render(self):
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True,**({'executable_path':shutil.which('chromium')} if shutil.which('chromium') else {})); page=b.new_page(); page.set_content('<h1>Demo</h1><script>document.querySelector("h1").textContent="Seiko SRPK87"</script>'); self.assertEqual(page.locator('h1').inner_text(),'Seiko SRPK87'); b.close()
    def test_block_redirect(self):
        self.assertTrue(block_reason(200,'https://www.walmart.com.mx/blocked?url=foo','Walmart','<html></html>'))
        self.assertTrue(block_reason(403,AMZ,'Seiko',''))
        self.assertIsNone(block_reason(200,AMZ,'Seiko','<h1>Seiko</h1>'))
    def test_block_body(self):
        self.assertTrue(block_reason(200,AMZ,'Amazon','<p>Introduce los caracteres que ves</p>'))
    def test_alt_amazon_search(self):
        html='<div class="s-result-item" data-asin="B0D84C644J"><h2>Seiko SRPK87</h2></div>'
        self.assertEqual(len(parse_search(html,AMZ,'amazon')),1)
        html='<a href="/dp/B0D84C644J">Seiko SRPK87</a>'
        self.assertEqual(parse_search(html,AMZ,'amazon')[0]['url'],AMZ)
    def test_seeds(self):
        from types import SimpleNamespace
        args=SimpleNamespace(seeds=[{'store':'amazon','model':'SRPK87','url':AMZ},{'store':'amazon','model':'SRPK87','url':'https://example.com/dp/B0D84C644J'}])
        self.assertEqual(seed_urls(args,'amazon','SRPK87'),[AMZ])
        self.assertEqual(seed_urls(args,'amazon','SRPE51'),[])
    def test_amazon_preserve_actual_href_and_variant(self):
        html='<div data-component-type="s-search-result" data-asin="B0012336NM"><h2><a href="/Canon-PIXMA-G3170/dp/B0012336NM/ref=sr_1_1?th=1&amp;psc=1&amp;tag=tracking"><span>Canon G3170 multifuncional</span></a></h2></div>'
        cards=parse_search(html,AMZ,'amazon')
        self.assertEqual(len(cards),1)
        self.assertEqual(cards[0]['url'],'https://www.amazon.com.mx/Canon-PIXMA-G3170/dp/B0012336NM/ref=sr_1_1?th=1&psc=1')
        self.assertEqual(cards[0]['url_source'],'amazon_href')
    def test_amazon_constructed_url_is_labelled(self):
        html='<div data-component-type="s-search-result" data-asin="B0012336NM"><h2>Canon G3170</h2></div>'
        self.assertEqual(parse_search(html,AMZ,'amazon')[0]['url_source'],'constructed_asin')
    def test_amazon_detail_preserves_resolved_path(self):
        url='https://www.amazon.com.mx/Seiko/dp/B0D84C644J?th=1&smid=SELLER'
        self.assertEqual(parse_detail(detail(),url,'amazon',['SRPK87'])['url'],url)
        self.assertEqual(amazon_asin(url),'B0D84C644J')
        self.assertIsNone(amazon_asin(AMZ+'INVALID'))
if __name__=='__main__':unittest.main(verbosity=2)
