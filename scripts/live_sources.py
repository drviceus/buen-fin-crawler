"""Bounded, opt-in reads from fixed marketplace hosts. No browser sessions."""
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
import woo_public
import japan_api
import shopify_public
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
import catalog
from crawler import block_reason, products_jsonld
from marketplaces import MARKETS, SHOP_STORES, identity, listing
from store_guard import StoreGuard

AGENT = "BuenFin/0.3"
GROUP = {"amazon_mx": "amazon", "amazon_us": "amazon", "amazon_jp": "amazon"}
READS = ContextVar("reads", default=0)
MAX_BYTES = 2_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read(url, token=None, api_headers=None):
    headers = {"User-Agent": AGENT, "Accept": "text/html,application/json,text/plain"}
    headers.update(api_headers or {})
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with build_opener(NoRedirect()).open(Request(url, headers=headers), timeout=6) as resp:
            data = resp.read(MAX_BYTES+1)
            if len(data) > MAX_BYTES:
                return None, {"result": "respuesta_demasiado_grande"}
            return data.decode(resp.headers.get_content_charset() or "utf-8", errors="replace"), {"result": "ok", "status": resp.status}
    except HTTPError as exc:
        exc.close()
        return None, {"result": "blocked" if exc.code in (401, 403, 429) else "http_error", "status": exc.code}
    except (OSError, URLError, LookupError):
        return None, {"result": "network_error"}


def allowed():
    config = catalog.DATA / "fuentes.json"
    if not config.exists():
        return {"akeeni", "amazon_crawler", *SHOP_STORES}
    values = json.loads(config.read_text())["lectura_autorizada"]
    if not isinstance(values, list) or any(k not in MARKETS and k not in {"ml_api","amazon_crawler","yahoo_shopping_api","rakuten_api"} for k in values):
        raise ValueError("Configuración de fuentes inválida.")
    return set(values)


def access(guard, group, url, token=None, api_headers=None):
    denial = guard.acquire(group)
    if denial:
        return None, denial
    event = {"result": "network_error"}
    try:
        READS.set(READS.get() + 1)
        body, event = read(url, token, api_headers) if api_headers is not None else read(url, token)
        if body and not token and "<" in body[:1024]:
            page = BeautifulSoup(body, "html.parser")
            title = page.title.get_text(strip=True) if page.title else ""
            if block_reason(event.get("status"), url, title, body):
                body, event = None, {"result": "blocked", "reason": "Control de acceso"}
        return body, event
    finally:
        guard.finish(group, event)


def permitted(guard, group, url):
    base = "https://" + urlsplit(url).netloc + "/robots.txt"
    cached = guard.cached(group, "search", "robots:" + base)
    if cached:
        lines = cached[0]
    else:
        body, event = access(guard, group, base)
        if body is None and event.get("status") != 404:
            return event
        if body and ("<html" in body.lower() or len(body) > 500_000):
            return {"result": "robots_indeterminado"}
        lines = (body or "").splitlines()
        guard.save(group, "search", "robots:" + base, lines)
    rules = RobotFileParser()
    rules.parse(lines)
    # The stdlib parser omits wildcard matching; fail closed for matching
    # wildcard exclusions, including rules under other user-agent groups.
    path = url.split(urlsplit(url).netloc, 1)[1]
    for line in lines:
        field, _, value = line.partition(":")
        pattern = value.partition("#")[0].strip()
        if field.strip().lower() == "disallow" and pattern and ("*" in pattern or "$" in pattern):
            end = pattern.endswith("$")
            expr = re.escape(pattern[:-1] if end else pattern).replace(r"\*", ".*")
            if re.match(expr + ("$" if end else ""), path):
                return {"result": "robots_denegado"}
    rate = rules.request_rate(AGENT)
    if not rules.can_fetch(AGENT, url) or (rules.crawl_delay(AGENT) or 0) > 5 or (rate and (rate.requests <= 0 or rate.seconds/rate.requests > 5)):
        return {"result": "robots_denegado"}
    return None


def trusted_host(market, url):
    # No caller-defined origin ever reaches the network. Shared storefront
    # domains and independent shops enter via external evidence only.
    if market == "shopify":
        return False
    domain = MARKETS[market].domain
    extra = {"mercadolibre": {"articulo.mercadolibre.com.mx", "listado.mercadolibre.com.mx"},
             "rakuten": {"search.rakuten.co.jp"}, "yahoo_shopping": {"shopping.yahoo.co.jp"}}
    return urlsplit(url).hostname in {domain, "www." + domain} | extra.get(market, set())


def cards(html, base, market):
    rows = {}
    for a in BeautifulSoup(html, "html.parser").select("a[href]"):
        try:
            m, url, direct = listing(urljoin(base, a["href"]))
        except ValueError:
            continue
        title = a.get_text(" ", strip=True) or a.get("aria-label", "")
        if m == market and direct and title:
            rows.setdefault(identity(url), {"url": url, "titulo": title[:300]})
        if len(rows) == 50:
            break
    return list(rows.values())


def details(html, url):
    doc = BeautifulSoup(html, "html.parser")
    rows = []
    requested = urlsplit(identity(url))
    for product in products_jsonld(doc):
        offers = product.get("offers")
        for offer in offers if isinstance(offers, list) else [offers]:
            if not isinstance(offer, dict) or offer.get("@type") != "Offer":
                continue
            link = offer.get("url") or product.get("url")
            if not isinstance(link, str):
                continue
            try:
                _, offer_url, direct = listing(urljoin(url, link))
            except ValueError:
                continue
            # A product page may embed recommendations or a default variant.
            # Only accept an offer explicitly linked to the requested listing.
            resolved = urlsplit(identity(offer_url))
            variant_link = (not requested.query and resolved._replace(query="") == requested and
                            set(parse_qs(resolved.query)) == {"variant"})
            if not direct or not (resolved == requested or variant_link):
                continue
            name = product.get("name")
            currency = offer.get("priceCurrency")
            if not isinstance(name, str) or not name or not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
                continue
            try:
                price = catalog.number(offer.get("price"))
            except ValueError:
                continue
            avail = str(offer.get("availability", "")).split("/")[-1]
            condition = str(offer.get("itemCondition", "")).split("/")[-1]
            r = {"url": offer_url, "titulo": name[:300], "precio": str(price), "moneda": currency,
                 "stock": {"InStock": "disponible", "OutOfStock": "agotado", "SoldOut": "vendido",
                           "Discontinued": "eliminado"}.get(avail, "desconocido")}
            for k, v in (("marca", product.get("brand")), ("modelo", product.get("model") or product.get("mpn")),
                         ("vendedor", offer.get("seller")), ("variante", offer.get("sku") or product.get("sku")),
                         ("condicion", condition), ("referencia", product.get("gtin") or product.get("gtin13"))):
                v = v.get("name") if isinstance(v, dict) else v
                if isinstance(v, str) and v:
                    r[k] = v[:180]
            shipping = offer.get("shippingDetails")
            if isinstance(shipping, dict) and isinstance(shipping.get("shippingRate"), dict):
                rate = shipping["shippingRate"]
                if rate.get("currency") == currency and rate.get("value") is not None and not shipping.get("shippingDestination"):
                    try:
                        r["envio"] = str(catalog.number(rate["value"]))
                    except ValueError:
                        pass
            rows.append(r)
    return rows[:50]


def ml_item(url):
    p = urlsplit(url)
    candidates = [*parse_qs(p.query).get("item_id", []), *parse_qs(p.query).get("wid", [])]
    match = re.search(r"(?:^|/)MLM-(\d+)(?:-|/|$)", p.path, re.I)
    if match:
        candidates.append("MLM" + match[1])
    return next((s.upper() for s in candidates if re.fullmatch(r"MLM\d+", s, re.I)), None)


def ml_rows(body, item_id):
    item = json.loads(body)
    if item.get("id") != item_id or item.get("site_id") != "MLM":
        return []
    market, url, direct = listing(item["permalink"])
    if market != "mercadolibre" or not direct or ml_item(url) != item_id:
        return []
    if item.get("variations"):
        return []  # Item-level price and availability do not verify a variation.
    attrs = {x.get("id"): x.get("value_name") for x in item.get("attributes", [])}
    status, quantity = item.get("status"), item.get("available_quantity")
    stock = "desconocido"
    if status in ("closed", "inactive", "paused") or quantity == 0:
        stock = "agotado"
    elif status == "active" and isinstance(quantity, int) and quantity > 0:
        stock = "disponible"
    vals = {"url": url, "titulo": item["title"], "stock": stock, "precio": item.get("price"),
            "moneda": item.get("currency_id"), "condicion": item.get("condition"), "marca": attrs.get("BRAND"),
            "modelo": attrs.get("MODEL"), "vendedor": str(item["seller_id"]) if item.get("seller_id") else None}
    return [{k: v for k, v in vals.items() if v is not None}]


def ml_token():
    # Keychain access is opt-in. Nothing from stderr/stdout is logged.
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "BuenFin.MercadoLibre",
                        "-a", "buenfin", "-w"], capture_output=True, timeout=4, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def run_one(guard, enabled, market, url, stage):
    group = GROUP.get(market, market)
    api = stage == "detail" and market == "mercadolibre" and "ml_api" in enabled and ml_item(url)
    jp_api = stage=="search" and market in japan_api.ENDPOINT and market+"_api" in enabled
    if not api and not jp_api and market not in enabled:
        return [], {"result": "pendiente_permiso"}
    if not url.startswith("https://") or not trusted_host(market, url):
        return [], {"result": "descubrimiento_externo"}
    key = "v030:" + ("api:" if api or jp_api else "") + url
    hit = guard.cached(group, stage, key)
    if hit:
        return hit[0]["rows"], {"result": "cache", "observado": hit[0]["at"]}
    woo = woo_public.endpoint(stage, url) if market == "akeeni" else None
    if jp_api:
        request = japan_api.request(market,url)
        if not request:
            return [], {"result":"pendiente_credencial"}
        endpoint,headers = request
        body,event = access(guard,group,endpoint,api_headers=headers)
    elif api:
        token = ml_token()
        if not token:
            return [], {"result": "pendiente_credencial"}
        body, event = access(guard, group, "https://api.mercadolibre.com/items/" + api, token)
    else:
        denial = permitted(guard, group, woo or url)
        if denial:
            return [], denial
        body, event = access(guard, group, woo or url)
    if body is None:
        if stage == "detail" and not woo and event.get("status") in (404, 410):
            return [{"url": url, "stock": "eliminado"}], dict(event, observado=time.time())
        return [], event
    if jp_api:
        rows = japan_api.rows(market,body)
    elif api:
        rows = ml_rows(body, api)
    elif woo:
        rows = woo_public.parse(body, stage, url)
    elif market in SHOP_STORES and stage == "search":
        data = json.loads(body)["resources"]["results"]["products"]
        rows = []
        for p in data[:20]:
            # Predictive search may append analytics. The handle is the
            # documented storefront path component, independent of those tags.
            if not re.fullmatch("[a-zA-Z0-9_-]+", p.get("handle", "")):
                continue
            rows.append({"url": "https://"+urlsplit(url).netloc+"/products/"+p["handle"], "titulo": p["title"][:300]})
    elif stage == "detail":
        rows = details(body, url)
    else:
        rows = cards(body, url, market)
    at = time.time()
    if market in SHOP_STORES and stage == "detail" and not rows:
        ajax = url.split("?")[0].rstrip("/") + ".js"
        denial = permitted(guard, group, ajax)
        if denial:
            return [], denial
        variants, variant_event = access(guard, group, ajax)
        if variants is None:
            return [], variant_event
        rows = shopify_public.variants(body, variants, url)
        at = time.time()
    if rows:
        guard.save(group, stage, key, {"rows": rows, "at": at})
    return rows, {"result": "ok" if rows else "sin_evidencia", "observado": at}


def batch(jobs):
    enabled = allowed()
    guard = StoreGuard(catalog.DATA / "access.sqlite3")
    # Work for a given guard (including all Amazon regions) stays sequential.
    groups = {}
    for market, url, stage in dict.fromkeys(jobs):
        groups.setdefault(GROUP.get(market, market), []).append((market, url, stage))

    def worker(group):
        reports = []
        for market, url, stage in group:
            start = time.monotonic()
            READS.set(0)
            try:
                rows, event = run_one(guard, enabled, market, url, stage)
                with catalog.database() as c:
                    ids = [catalog.record(c, row, "ficha_local" if stage == "detail" else "busqueda_local",
                                          stage == "detail", event.get("observado")) for row in rows]
                    if stage == "detail" and any(r.get("stock") == "eliminado" for r in rows) and event.get("status") in (404, 410):
                        prior = c.execute("SELECT payload FROM offer WHERE market=? AND json_extract(payload,'$.url')=?", (market,url)).fetchall()
                        for old in prior:
                            old = json.loads(old[0])
                            record = {k: old[k] for k in ("url", "titulo", "vendedor", "variante", "condicion") if k in old}
                            catalog.record(c, dict(record, stock="eliminado"), "ficha_local", True, event["observado"])
            except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
                event, ids = {"result": "respuesta_invalida"}, []
            elapsed = round(time.monotonic() - start, 3)
            with catalog.database() as c:
                c.execute("INSERT INTO performance(market,at,result,seconds,hits,requests) VALUES (?,?,?,?,?,?)", (market,time.time(),event["result"],elapsed,len(ids),READS.get()))
            reports.append({"tienda": market, "url": url, "etapa": stage, "resultado": event["result"],
                            "segundos": elapsed, "consultas_http": READS.get(), "ids": list(dict.fromkeys(ids))})
        return reports

    with ThreadPoolExecutor(max_workers=3) as pool:
        return [r for group in pool.map(worker, groups.values()) for r in group]
