#!/usr/bin/env python3
"""Local, zero paid API crawler. Public pages only; stops on access controls."""
import argparse, json, re, shutil, time, os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlsplit, urlunsplit
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright, Error as BrowserError

STORES = {
 'amazon': ('www.amazon.com.mx', 'https://www.amazon.com.mx/s?k={q}&page={p}'),
 'mercadolibre': ('mercadolibre.com.mx', 'https://listado.mercadolibre.com.mx/{slug}{offset}'),
 'liverpool': ('liverpool.com.mx', 'https://www.liverpool.com.mx/tienda?s={q}'),
 'walmart': ('walmart.com.mx', 'https://www.walmart.com.mx/search?q={q}'),
 'palacio': ('elpalaciodehierro.com', 'https://www.elpalaciodehierro.com/search?q={q}'),
}

def now(): return datetime.now(timezone.utc).isoformat()
def soup(html): return BeautifulSoup(html, 'html.parser')
def txt(node, selectors):
    for sel in selectors.split(','):
        el = node.select_one(sel.strip())
        if el and (v := (el.get('content') or el.get_text(' ', strip=True))): return v
    return ''
def amount(v):
    if isinstance(v,(int,float)): return round(float(v),2) if v>0 else None
    if not v: return None
    m=re.search(r'\d[\d,.\s\u00a0]*', str(v))
    if not m: return None
    s=re.sub(r'\s','',m.group()).rstrip(',.')
    if ',' in s and '.' in s and s.rfind(',')>s.rfind('.'): s=s.replace('.','').replace(',','.')
    elif ',' in s and '.' not in s and len(s.rsplit(',',1)[-1])==2: s=s.replace(',','.')
    else: s=s.replace(',','')
    try: return round(float(s),2) if float(s)>0 else None
    except ValueError: return None

def model_match(value, models):
    compact=re.sub(r'[^A-Z0-9]','',str(value).upper())
    for model in models:
        token=re.sub(r'[^A-Z0-9]','',model.upper())
        if token and re.search(re.escape(token)+r'(?:[KJ][12])?(?![0-9])',compact): return True
    return False

def canonical(url):
    p=urlsplit(url)
    if 'amazon.' in p.netloc:
        m=re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})',p.path,re.I)
        if m: return f'https://www.amazon.com.mx/dp/{m.group(1).upper()}'
    # ML item_id identifies a specific seller offer on catalog pages; preserve it.
    from urllib.parse import parse_qs,urlencode
    q=parse_qs(p.query); keep={k:q[k][0] for k in ('item_id','wid','skuId','variant') if k in q}
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(keep),''))

def valid_domain(url,store):
    h=urlsplit(url).hostname or ''; root=STORES[store][0].removeprefix('www.')
    return urlsplit(url).scheme in ('http','https') and (h==root or h.endswith('.'+root))

def search_url(store,q,p):
    return STORES[store][1].format(q=quote_plus(q),slug=quote_plus(q).replace('+','-'),p=p,offset='' if p==1 else f'_Desde_{1+(p-1)*48}')

def parse_search(html,url,store):
    doc=soup(html); out=[]
    if store=='amazon':
        for c in doc.select('[data-component-type="s-search-result"][data-asin]'):
            asin=c.get('data-asin'); title=txt(c,'h2, [data-cy="title-recipe"]')
            if asin and title: out.append({'url':f'https://www.amazon.com.mx/dp/{asin}','title':title})
    elif store=='mercadolibre':
        for a in doc.select('a.poly-component__title, a.ui-search-link, a.ui-search-item__group__element'):
            title=a.get_text(' ',strip=True); href=a.get('href','')
            if title and href: out.append({'url':urljoin(url,href),'title':title})
    else:
        for a in doc.select('a[href]'):
            href=a.get('href',''); title=a.get_text(' ',strip=True) or a.get('aria-label','')
            if title and re.search(r'/pdp/|/ip/|/product/|\.html(?:\?|$)',href,re.I): out.append({'url':urljoin(url,href),'title':title})
    return list({canonical(x['url']):dict(x,url=canonical(x['url'])) for x in out if valid_domain(x['url'],store)}.values())

def products_jsonld(doc):
    def walk(v):
        if isinstance(v,list):
            for x in v: yield from walk(x)
        elif isinstance(v,dict):
            types=v.get('@type',[]); types=[types] if isinstance(types,str) else types
            if 'Product' in types: yield v
            for k in ('@graph','mainEntity','itemListElement','item'): yield from walk(v.get(k))
    for e in doc.select('script[type="application/ld+json"]'):
        try: yield from walk(json.loads(e.string or e.get_text()))
        except (ValueError,TypeError): continue

def parse_detail(html,url,store,models):
    doc=soup(html); product=next(products_jsonld(doc),{}); offers=product.get('offers',{})
    if isinstance(offers,list): offers=next((o for o in offers if isinstance(o,dict) and o.get('price')), {})
    if not isinstance(offers,dict): offers={}
    title=txt(doc,'#productTitle, h1.ui-pdp-title, h1') or product.get('name','')
    attrs={k:product.get(k) for k in ('model','mpn','sku','gtin','brand') if product.get(k)}
    for tr in doc.select('tr'):
        cells=tr.select('th,td')
        if len(cells)>=2: attrs[cells[0].get_text(' ',strip=True).rstrip(':')]=cells[1].get_text(' ',strip=True)
    brand=attrs.get('brand') or next((v for k,v in attrs.items() if k.lower() in ('marca','brand')),None)
    if isinstance(brand,dict): brand=brand.get('name')
    seller=txt(doc,'#sellerProfileTriggerId, #merchantInfo, .ui-pdp-seller__header__title, .ui-pdp-seller__name')
    if not seller and isinstance(offers.get('seller'),dict): seller=offers['seller'].get('name')
    price=amount(offers.get('price'))
    if store=='amazon': price=amount(txt(doc,'#corePrice_feature_div .a-price .a-offscreen, #corePriceDisplay_desktop_feature_div .a-price .a-offscreen, #price_inside_buybox')) or price
    elif store=='mercadolibre':
        whole=txt(doc,'.ui-pdp-price__second-line .andes-money-amount__fraction'); cents=txt(doc,'.ui-pdp-price__second-line .andes-money-amount__cents')
        if whole: price=amount(whole+('.'+cents if cents else '')) or price
    if not price: price=amount(txt(doc,'meta[itemprop="price"], [itemprop="price"]'))
    currency=offers.get('priceCurrency') or txt(doc,'meta[itemprop="priceCurrency"]') or ('MXN' if store in STORES else None)
    avail=str(offers.get('availability','')).lower(); stock_text=txt(doc,'#availability, .ui-pdp-buybox__quantity__available, .ui-pdp-stock-information, .ui-pdp-buybox__quantity')
    body=doc.get_text(' ',strip=True).lower(); signal=stock_text.lower()
    if 'outofstock' in avail or re.search(r'no disponible|agotado|sin stock|no hay stock|currently unavailable',signal) or re.search(r'publicaci[oó]n pausada|publicaci[oó]n finalizada',body): stock=False
    elif 'instock' in avail or re.search(r'en stock|disponible|en existencia|env[ií]o en|quedan?',signal): stock=True
    elif doc.select_one('#add-to-cart-button, #buy-now-button, button.ui-pdp-action--primary'): stock=True
    else: stock=None
    shipping_text=txt(doc,'#mir-layout-DELIVERY_BLOCK-slot-PRIMARY_DELIVERY_MESSAGE_LARGE, #deliveryBlockMessage, .ui-pdp-shipping, .ui-pdp-media__title')
    shipping=None
    if re.search(r'env[ií]o gratis|entrega gratis|env[ií]o gratuito|free delivery|free shipping',shipping_text,re.I): shipping=0.0
    else:
        m=re.search(r'(?:env[ií]o|entrega|shipping|delivery)\s*(?:de|por|:)?\s*\$\s*([\d,.]+)',shipping_text,re.I)
        if m: shipping=amount(m.group(1))
    if shipping is None:
        sd=offers.get('shippingDetails',{}); rate=sd.get('shippingRate',{}) if isinstance(sd,dict) else {}
        if isinstance(rate,dict) and rate.get('value') is not None and rate.get('currency',currency)==currency:
            try: shipping=float(rate['value'])
            except (TypeError,ValueError): pass
    condition=str(offers.get('itemCondition','')); condition='used' if 'used' in condition.lower() else 'new' if 'new' in condition.lower() else 'unknown'
    exact=model_match(title+' '+json.dumps(attrs,ensure_ascii=False),models)
    flags=[]
    if brand and str(brand).lower().strip() in ('as described','genérica','generica','generic','unbranded'): flags.append('marca genérica o no acreditada')
    model_fields=[v for k,v in attrs.items() if k.lower() in ('model','modelo','modelo alfanumérico','mpn','modelo detallado')]
    if model_fields and not any(model_match(v,models) for v in model_fields): flags.append('modelo de ficha no coincide')
    if condition=='used': flags.append('usado')
    if price is None: flags.append('precio no localizado')
    if shipping is None: flags.append('envío no confirmado')
    if not seller: flags.append('vendedor no identificado')
    if stock is not True: flags.append('existencias no confirmadas' if stock is None else 'agotado')
    return dict(store=store,url=canonical(url),title=title,models=models,match=exact,brand=brand,seller=seller,price=price,currency=currency,shipping=shipping,total_before_unconfirmed_taxes=round(price+shipping,2) if price is not None and shipping is not None else None,stock=stock,condition=condition,flags=flags,checked_at=now(),attributes=attrs,shipping_text=shipping_text)

def load_page(page,url,timeout):
    try:
        response=page.goto(url,wait_until='domcontentloaded',timeout=timeout*1000)
        status=response.status if response else None
        page.wait_for_timeout(700)
        html=page.content(); title=page.title(); doc=soup(html)
        if status in (401,403,429) or re.search(r'captcha|robot check|access denied|verifica que eres humano',title,re.I) or doc.select_one('#captchacharacters, form[action*="validateCaptcha"]'):
            return None,dict(url=url,status=status,result='blocked',reason='access control')
        if status and status>=400: return None,dict(url=url,status=status,result='http_error')
        return html,dict(url=url,status=status,result='ok',final_url=page.url)
    except BrowserError as e: return None,dict(url=url,result='network_error',reason=str(e).splitlines()[0])

def run(args):
    audit=[]; results=[]; seen=set(); store_halted=set()
    with sync_playwright() as p:
        path=os.environ.get('CHROMIUM_PATH') or shutil.which('chromium') or shutil.which('chromium-browser')
        browser=p.chromium.launch(headless=True,**({'executable_path':path} if path else {}))
        ctx=browser.new_context(locale='es-MX'); page=ctx.new_page()
        for store in args.stores:
            for model in args.models:
                if store in store_halted: break
                matches=[]
                for i in range(1,args.pages+1 if store in ('amazon','mercadolibre') else 2):
                    url=search_url(store,f'{args.brand} {model}',i); html,event=load_page(page,url,args.timeout); audit.append(dict(event,store=store,stage='search',model=model))
                    if not html:
                        if event['result'] in ('blocked','network_error'): store_halted.add(store)
                        break
                    cards=parse_search(html,url,store); matches.extend(x for x in cards if model_match(x['title'],[model])); time.sleep(args.delay)
                for card in matches[:args.max_details]:
                    if store in store_halted: break
                    if card['url'] in seen: continue
                    seen.add(card['url']); html,event=load_page(page,card['url'],args.timeout); audit.append(dict(event,store=store,stage='detail',model=model))
                    if html and valid_domain(page.url,store): results.append(parse_detail(html,page.url,store,[model]))
                    elif event['result'] in ('blocked','network_error'): store_halted.add(store)
                    time.sleep(args.delay)
        ctx.close(); browser.close()
    eligible=[r for r in results if r['match'] and r['stock'] is True and r['price'] is not None and not any(f in r['flags'] for f in ('marca genérica o no acreditada','modelo de ficha no coincide','usado'))]
    eligible.sort(key=lambda r:(r['total_before_unconfirmed_taxes'] is None,r['total_before_unconfirmed_taxes'] or r['price']))
    report=dict(checked_at=now(),brand=args.brand,models=args.models,stores=args.stores,paid_api_calls=0,results=results,candidates=eligible,audit=audit,coverage={s:('incomplete' if s in store_halted or any(a['store']==s and a['result']!='ok' for a in audit) else 'attempted') for s in args.stores})
    Path(args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(dict(results=len(results),candidates=len(eligible),coverage=report['coverage'],audit=audit,paid_api_calls=0),ensure_ascii=False,indent=2))

def main():
    p=argparse.ArgumentParser(); p.add_argument('--brand',required=True); p.add_argument('--models',nargs='+',required=True); p.add_argument('--stores',nargs='+',choices=STORES,default=['amazon','mercadolibre','liverpool','walmart','palacio']); p.add_argument('--pages',type=int,default=2); p.add_argument('--max-details',type=int,default=10); p.add_argument('--timeout',type=int,default=10); p.add_argument('--delay',type=float,default=1.5); p.add_argument('--output',default='resultados.json'); args=p.parse_args(); run(args)
if __name__=='__main__': main()
