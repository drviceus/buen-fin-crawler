#!/usr/bin/env python3
"""Local, zero paid API crawler. Public pages only; stops on access controls."""
import argparse, json, re, shutil, time, os, unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlsplit, urlunsplit
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright, Error as BrowserError
from store_guard import StoreGuard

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

def brand_tokens(value):
    folded=unicodedata.normalize('NFKD',str(value or '').casefold())
    return re.findall(r'[a-z0-9]+',''.join(c for c in folded if not unicodedata.combining(c)))

def brand_matches(observed, expected):
    # Brand metadata is separate from a compatibility claim in the title.
    actual, wanted=brand_tokens(observed),brand_tokens(expected)
    if not actual or not wanted: return None
    return any(actual[i:i+len(wanted)]==wanted for i in range(len(actual)-len(wanted)+1))

def title_relevant(title, include=None, exclude=None):
    return (not include or bool(re.search(include,title,re.I))) and (not exclude or not re.search(exclude,title,re.I))

def canonical(url):
    p=urlsplit(url)
    if 'amazon.' in p.netloc:
        m=re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})',p.path,re.I)
        if m:
            clean=urlsplit(amazon_public_url(url))
            return urlunsplit((clean.scheme,clean.netloc,'/dp/'+m.group(1).upper(),clean.query,''))
    # ML item_id identifies a specific seller offer on catalog pages; preserve it.
    from urllib.parse import parse_qs,urlencode
    q=parse_qs(p.query); keep={k:q[k][0] for k in ('item_id','wid','skuId','variant') if k in q}
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(keep),''))

def amazon_asin(url):
    m=re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})(?:/|$)',urlsplit(url).path,re.I)
    return m.group(1).upper() if m else None

def amazon_public_url(url):
    # Keep the actual product path and variant/seller selection. Drop only
    # known referral/tracking keys and fragments, not arbitrary query fields.
    from urllib.parse import parse_qsl,urlencode
    p=urlsplit(url)
    pairs=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True)
           if k.lower() not in ('tag','ref','ref_','qid','sr','sprefix','crid','dib','dib_tag','keywords','linkcode','camp','creative','creativeasin','session-id','session-id-time','pd_rd_w','pd_rd_r','pd_rd_wg','pf_rd_p','pf_rd_r','sbo') and not k.lower().startswith('utm_')]
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(pairs),''))

def valid_domain(url,store):
    h=urlsplit(url).hostname or ''; root=STORES[store][0].removeprefix('www.')
    return urlsplit(url).scheme in ('http','https') and (h==root or h.endswith('.'+root))

def search_url(store,q,p):
    return STORES[store][1].format(q=quote_plus(q),slug=quote_plus(q).replace('+','-'),p=p,offset='' if p==1 else f'_Desde_{1+(p-1)*48}')

def parse_search(html,url,store):
    doc=soup(html); out=[]
    if store=='amazon':
        for c in doc.select('[data-component-type="s-search-result"][data-asin], .s-result-item[data-asin], [data-asin][data-index]'):
            asin=c.get('data-asin'); title=txt(c,'h2 span, h2, [data-cy="title-recipe"] h2, [data-cy="title-recipe"], a.a-link-normal.s-line-clamp-2, .a-size-base-plus.a-color-base')
            if re.fullmatch(r'[A-Z0-9]{10}',asin or '',re.I) and title:
                anchors=c.select('h2 a[href], a[href]:has(h2), [data-cy="title-recipe"] a[href], a[href*="/dp/"], a[href*="/gp/product/"]')
                href=next((urljoin(url,a['href']) for a in anchors
                           if valid_domain(urljoin(url,a['href']),store) and amazon_asin(urljoin(url,a['href']))==asin.upper()),None)
                out.append({'url':amazon_public_url(href) if href else f'https://www.amazon.com.mx/dp/{asin}',
                            'title':title,'url_source':'amazon_href' if href else 'constructed_asin'})
        for a in doc.select('a[href*="/dp/"], a[href*="/gp/product/"]'):
            href=urljoin(url,a.get('href','')); title=a.get('aria-label') or a.get_text(' ',strip=True)
            if title and valid_domain(href,store) and re.search(r'/(?:dp|gp/product)/[A-Z0-9]{10}',urlsplit(href).path,re.I):
                out.append({'url':amazon_public_url(href),'title':title,'url_source':'amazon_href'})
    elif store=='mercadolibre':
        for a in doc.select('a.poly-component__title, a.ui-search-link, a.ui-search-item__group__element'):
            title=a.get_text(' ',strip=True); href=a.get('href','')
            if title and href: out.append({'url':urljoin(url,href),'title':title})
    else:
        for a in doc.select('a[href]'):
            href=a.get('href',''); title=a.get_text(' ',strip=True) or a.get('aria-label','')
            if title and re.search(r'/pdp/|/ip/|/product/|\.html(?:\?|$)',href,re.I): out.append({'url':urljoin(url,href),'title':title})
    # Keep the structured card title instead of overwriting it with later price/review links.
    unique={}
    for x in out:
        if not valid_domain(x['url'],store): continue
        u=canonical(x['url'])
        if store=='amazon':
            if u not in unique:
                unique[u]=dict(x)
            elif unique[u].get('url_source')=='constructed_asin' and x.get('url_source')=='amazon_href':
                unique[u].update(url=x['url'],url_source='amazon_href')
        elif u not in unique: unique[u]=dict(x,url=u)
    return list(unique.values())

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
    if store=='amazon':
        for row in doc.select('#detailBullets_feature_div li, #productDetails_feature_div li'):
            key=row.select_one('.a-text-bold')
            if key:
                k=key.get_text(' ',strip=True).strip(' :\u200e\u200f'); v=row.get_text(' ',strip=True).replace(key.get_text(' ',strip=True),'',1).strip(' :\u200e\u200f')
                if k and v: attrs[k]=v
    brand=attrs.get('brand') or next((v for k,v in attrs.items() if k.lower() in ('marca','brand')),None)
    if isinstance(brand,dict): brand=brand.get('name')
    seller=txt(doc,'#sellerProfileTriggerId, #merchantInfo, #tabular-buybox .tabular-buybox-text[tabular-attribute-name="Vendido por"], .ui-pdp-seller__header__title, .ui-pdp-seller__name')
    if not seller and isinstance(offers.get('seller'),dict): seller=offers['seller'].get('name')
    price=amount(offers.get('price'))
    if store=='amazon': price=amount(txt(doc,'#corePrice_feature_div .a-price .a-offscreen, #corePriceDisplay_desktop_feature_div .a-price .a-offscreen, #price_inside_buybox, #priceblock_ourprice, #priceblock_dealprice, #apex_desktop .a-price .a-offscreen, #newBuyBoxPrice')) or price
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
    if brand and str(brand).lower().strip() in ('as described','genérica','generica','genérico','generico','generic','unbranded'): flags.append('marca genérica o no acreditada')
    model_fields=[v for k,v in attrs.items() if k.lower() in ('model','modelo','modelo alfanumérico','mpn','modelo detallado')]
    if model_fields and not any(model_match(v,models) for v in model_fields): flags.append('modelo de ficha no coincide')
    if condition=='used': flags.append('usado')
    if price is None: flags.append('precio no localizado')
    if shipping is None: flags.append('envío no confirmado')
    if not seller: flags.append('vendedor no identificado')
    if stock is not True: flags.append('existencias no confirmadas' if stock is None else 'agotado')
    return dict(store=store,url=amazon_public_url(url) if store=='amazon' else canonical(url),title=title,models=models,match=exact,brand=brand,seller=seller,price=price,currency=currency,shipping=shipping,total_before_unconfirmed_taxes=round(price+shipping,2) if price is not None and shipping is not None else None,stock=stock,condition=condition,flags=flags,checked_at=now(),attributes=attrs,shipping_text=shipping_text)

def block_reason(status, final_url, title, html):
    if status in (401,403,429): return 'http access control'
    path=urlsplit(final_url).path.lower()
    if re.search(r'/(?:blocked|captcha|challenge|validatecaptcha|signin)(?:/|$)',path):
        return 'redirect to access challenge'
    doc=soup(html)
    if re.search(r'captcha|robot check|access denied|verifica que eres humano|acceso denegado|just a moment',title,re.I): return 'challenge title'
    if doc.select_one('#captchacharacters, form[action*="validateCaptcha"], #px-captcha, #challenge-form, iframe[src*="captcha"]'):
        return 'challenge element'
    text=doc.get_text(' ',strip=True)
    if len(text)<8000 and re.search(r'enter the characters you see below|sorry, we just need to make sure|introduce los caracteres que ves|verifica que eres humano|comprueba que eres humano|presiona y mant[eé]n|press and hold to confirm|access to this page has been denied',text,re.I):
        return 'challenge text'
    return None

def seed_urls(args,store,model):
    return [canonical(x['url']) for x in getattr(args,'seeds',[]) if x.get('store')==store and str(x.get('model','')).upper()==model.upper() and valid_domain(x.get('url',''),store)]

def load_page(page,url,timeout):
    try:
        response=page.goto(url,wait_until='domcontentloaded',timeout=timeout*1000)
        status=response.status if response else None
        page.wait_for_timeout(700)
        html=page.content(); title=page.title(); doc=soup(html)
        reason=block_reason(status,page.url,title,html)
        if reason:
            return None,dict(url=url,status=status,result='blocked',reason=reason,final_url=page.url)
        if status and status>=400: return None,dict(url=url,status=status,result='http_error')
        return html,dict(url=url,status=status,result='ok',final_url=page.url,page_title=title[:160],visible_text_length=len(doc.get_text(' ',strip=True)))
    except BrowserError as e: return None,dict(url=url,result='network_error',reason=str(e).splitlines()[0])

HALT_RESULTS = ('blocked','network_error','paused','busy','rate_limited','unexpected_redirect')

def guarded_page(guard,page,url,timeout,store,stage,model):
    # Cache parsed public product data only, not HTML or browser state.
    key=json.dumps([url,model if stage=='detail' else None],ensure_ascii=False)
    cached=guard.cached(store,stage,key)
    if cached:
        payload,age=cached
        event=dict(payload['event'],url=url,source='cache',cache_age_seconds=round(age,1))
        return payload['data'],event
    denial=guard.acquire(store)
    if denial:
        return None,dict(denial,url=url,source='local_guard')
    event={'result':'network_error','reason':'Navigation interrupted','url':url}
    try:
        html,event=load_page(page,url,timeout)
        event.update(source='live',checked_at=now())
        if html and not valid_domain(page.url,store):
            event['result']='unexpected_redirect'
            html=None
        if not html:
            return None,event
        if stage=='search':
            data=parse_search(html,url,store)
            if not data:
                event['result']='unverified_search'
                return data,event
        else:
            data=parse_detail(html,page.url,store,[model])
            if store=='amazon':
                doc=soup(html)
                event['purchase_button_present']=bool(doc.select_one('#add-to-cart-button:not([disabled]), #buy-now-button:not([disabled])'))
                if not amazon_asin(url) or amazon_asin(url)!=amazon_asin(page.url):
                    data['flags'].append('ASIN final no coincide')
                if not event['purchase_button_present']:
                    data['flags'].append('botón de compra no confirmado')
        # Save only successful discoveries and usable detail observations.
        # Never turn an error page or unverified availability into a cache hit.
        cacheable=stage=='search' or (data['match'] and data['price'] is not None and data['stock'] is True and not any(f in data['flags'] for f in ('ASIN final no coincide','botón de compra no confirmado','modelo de ficha no coincide')))
        if cacheable:
            clean_event={k:v for k,v in event.items() if k in ('status','result','checked_at','purchase_button_present')}
            guard.save(store,stage,key,{'data':data,'event':clean_event})
        return data,event
    finally:
        guard.finish(store,event)

def run(args):
    audit=[]; results=[]; discovered=[]; seen=set(); store_halted=set()
    guard=StoreGuard()
    with sync_playwright() as p:
        path=os.environ.get('CHROMIUM_PATH') or shutil.which('chromium') or shutil.which('chromium-browser')
        browser=p.chromium.launch(headless=True,**({'executable_path':path} if path else {}))
        ctx=browser.new_context(locale='es-MX'); page=ctx.new_page()
        for store in args.stores:
            for model in args.models:
                if store in store_halted: break
                # Known public product URLs first, then discovery. Stop on any access control.
                def inspect(url,origin,url_source='provided_url'):
                    identity=(model,canonical(url))
                    if identity in seen or store in store_halted: return
                    seen.add(identity)
                    r,event=guarded_page(guard,page,url,args.timeout,store,'detail',model)
                    event.update(store=store,stage='detail',model=model,origin=origin,url_source=url_source)
                    if r is not None:
                        r['source']=event.get('source')
                        r['cache_age_seconds']=event.get('cache_age_seconds')
                        if store=='amazon':
                            event['reported_url']=r['url']
                            if url_source=='constructed_asin':
                                r['flags'].append('enlace construido sin href de Amazon')
                        brand_match=brand_matches(r.get('brand'),args.brand)
                        r['brand_match']=brand_match
                        if brand_match is False:
                            r['flags'].append('marca de ficha no coincide')
                        elif brand_match is None:
                            r['flags'].append('marca de ficha no confirmada')
                        if not title_relevant(r['title'],args.title_include,args.title_exclude):
                            r['flags'].append('tipo de producto no coincide')
                        if r['match'] and r['price'] is not None and not any(f in r['flags'] for f in ('tipo de producto no coincide','marca de ficha no coincide','marca de ficha no confirmada','marca genérica o no acreditada','modelo de ficha no coincide','enlace construido sin href de Amazon','ASIN final no coincide','botón de compra no confirmado')):
                            event['result']='ok'
                        else:
                            event['result']='unverified_detail'
                        results.append(r)
                    elif event['result'] in HALT_RESULTS or (isinstance(event.get('status'),int) and event['status']>=500): store_halted.add(store)
                    audit.append(event)
                    print(f'[{store}] {model} detail: {event["result"]}',flush=True,file=__import__('sys').stderr)
                    time.sleep(args.delay)
                for url in seed_urls(args,store,model):
                    inspect(url,'known_public_url')
                if store in store_halted: break
                matches=[]
                for i in range(1,args.pages+1 if store in ('amazon','mercadolibre') else 2):
                    url=search_url(store,f'{args.brand} {model}',i)
                    cards,event=guarded_page(guard,page,url,args.timeout,store,'search',model)
                    event.update(store=store,stage='search',model=model)
                    if cards is None:
                        audit.append(event)
                        if event['result'] in HALT_RESULTS or (isinstance(event.get('status'),int) and event['status']>=500): store_halted.add(store)
                        break
                    exact=[x for x in cards if model_match(x['title'],[model])]
                    event.update(cards=len(cards),matched_cards=len(exact),sample_titles=[c['title'][:240] for c in cards[:8]])
                    print(f'[{store}] {model} page {i}: {len(cards)} cards, {len(exact)} matches',flush=True,file=__import__('sys').stderr)
                    if not cards: event['result']='unverified_search'
                    audit.append(event)
                    relevant=[x for x in exact if title_relevant(x['title'],args.title_include,args.title_exclude)]
                    event.update(relevant_cards=len(relevant),excluded_type=len(exact)-len(relevant))
                    discovered.extend(dict(x,store=store,model=model,type_match=title_relevant(x['title'],args.title_include,args.title_exclude)) for x in exact)
                    matches.extend(relevant)
                    time.sleep(args.delay)
                    if not cards: break
                matches=list({canonical(x['url']):x for x in matches if (model,canonical(x['url'])) not in seen}.values())
                if len(matches)>args.max_details:
                    audit.append(dict(store=store,model=model,stage='detail_budget',result='incomplete',remaining=len(matches)-args.max_details))
                for card in matches[:args.max_details]:
                    inspect(card['url'],'search',card.get('url_source','store_href'))
        ctx.close(); browser.close()
    eligible=[r for r in results if r['match'] and r['stock'] is True and r['price'] is not None and not any(f in r['flags'] for f in ('marca genérica o no acreditada','marca de ficha no coincide','marca de ficha no confirmada','modelo de ficha no coincide','usado','tipo de producto no coincide','enlace construido sin href de Amazon','ASIN final no coincide','botón de compra no confirmado'))]
    eligible.sort(key=lambda r:(r['total_before_unconfirmed_taxes'] is None,r['total_before_unconfirmed_taxes'] or r['price']))
    report=dict(guard=guard.status(),checked_at=now(),brand=args.brand,models=args.models,stores=args.stores,paid_api_calls=0,results=results,candidates=eligible,discovered=discovered,audit=audit,coverage={s:('incomplete' if s in store_halted or any(a['store']==s and a['result']!='ok' for a in audit) else 'attempted') for s in args.stores})
    Path(args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(dict(results=len(results),candidates=len(eligible),coverage=report['coverage'],offers=[{k:r[k] for k in ('title','url','seller','price','currency','shipping','total_before_unconfirmed_taxes','stock','condition','flags')} for r in eligible],audit=audit,paid_api_calls=0),ensure_ascii=False,indent=2))

def main():
    p=argparse.ArgumentParser(); p.add_argument('--brand',required=True); p.add_argument('--models',nargs='+',required=True); p.add_argument('--stores',nargs='+',choices=STORES,default=['amazon','mercadolibre','liverpool','walmart','palacio']); p.add_argument('--pages',type=int,default=2); p.add_argument('--max-details',type=int,default=10); p.add_argument('--timeout',type=int,default=10); p.add_argument('--delay',type=float,default=1.5); p.add_argument('--output',default='resultados.json'); p.add_argument('--seed-file',type=Path); p.add_argument('--title-include',help='Optional case-insensitive title regex for requested product type'); p.add_argument('--title-exclude',help='Optional case-insensitive title regex for unwanted product types'); args=p.parse_args();
    for pattern in (args.title_include,args.title_exclude):
        if pattern:
            try: re.compile(pattern)
            except re.error as e: p.error(str(e))
    args.seeds=json.loads(args.seed_file.read_text(encoding='utf8')) if args.seed_file else []; run(args)
if __name__=='__main__': main()
