"""Regional discovery and offer URL adapters. No network calls on import."""
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit


@dataclass(frozen=True)
class Market:
    key: str
    domain: str
    path: str
    search: str = ""

    def discovery(self, query):
        if self.search:
            return self.search.format(q=quote(query, safe=""))
        return "site:" + self.domain + " " + query


# Merchant-owned Shopify storefronts with public predictive search and product pages.
SHOP_STORES = {
    "seiko_mx": ("seikomexico.com", "Seiko México"),
    "otaa": ("otaa.com", "OTAA"),
    "tie_store": ("thetiestore.co.uk", "The Tie Store"),
    "frederick_thomas": ("frederickthomas.co.uk", "Frederick Thomas"),
}

AMAZON = r"/(?:dp|gp/product)/[A-Z0-9]{10}(?:/|$)"
MARKETS = {m.key: m for m in (
    Market("amazon_mx", "amazon.com.mx", AMAZON, "https://www.amazon.com.mx/s?k={q}"),
    Market("amazon_us", "amazon.com", AMAZON, "https://www.amazon.com/s?k={q}"),
    Market("amazon_jp", "amazon.co.jp", AMAZON, "https://www.amazon.co.jp/s?k={q}"),
    Market("mercadolibre", "mercadolibre.com.mx", r"/(?:p/MLM\d+|MLM-\d+)", "https://listado.mercadolibre.com.mx/{q}"),
    Market("liverpool", "liverpool.com.mx", r"/tienda/pdp/.+", "https://www.liverpool.com.mx/tienda?s={q}"),
    Market("walmart", "walmart.com.mx", r"/ip/.+", "https://www.walmart.com.mx/search?q={q}"),
    Market("palacio", "elpalaciodehierro.com", r"/[^/]+\.html$", "https://www.elpalaciodehierro.com/search?q={q}"),
    Market("coppel", "coppel.com", r"(?:/p/|-p[m]?[-/])[^/]+"),
    Market("sears", "sears.com.mx", r"/producto/\d+"),
    Market("costco", "costco.com.mx", r"/p/\d+"),
    Market("cyberpuerta", "cyberpuerta.mx", r"/.+\.html$"),
    Market("ebay", "ebay.com", r"/itm/(?:[^/]+/)?\d+(?:/|$)", "https://www.ebay.com/sch/i.html?_nkw={q}"),
    Market("aliexpress", "aliexpress.com", r"/item/\d+\.html"),
    Market("mercari", "jp.mercari.com", r"/(?:item/m\d+|shops/product/[\w-]+)", "https://jp.mercari.com/search?keyword={q}"),
    Market("rakuten", "item.rakuten.co.jp", r"^/[^/]+/[^/]+/?$", "https://search.rakuten.co.jp/search/mall/{q}/"),
    Market("rakuma", "item.fril.jp", r"^/[a-f0-9]{16,}/?$"),
    Market("yahoo_shopping", "store.shopping.yahoo.co.jp", r"^/[^/]+/[^/]+\.html$", "https://shopping.yahoo.co.jp/search?p={q}"),
    Market("yahoo_auctions", "auctions.yahoo.co.jp", r"/(?:jp/)?auction/[a-z]?\d+", "https://auctions.yahoo.co.jp/search/search?p={q}"),
    Market("yahoo_flea", "paypayfleamarket.yahoo.co.jp", r"/item/[\w-]+"),
    Market("kakaku", "kakaku.com", r"/item/[\w-]+"),
    Market("shinei", "net-shinei.co.jp", r"/(?:item/detail(?:\.php)?|products/detail)(?:/|$)"),
    Market("zenmarket", "zenmarket.jp", r"/(?:[\w-]+/)?(?:auction|item|product)\.aspx"),
    Market("buyee", "buyee.jp", r"/item/(?:yahoo/auction/|[^/]+/)[^/]+"),
    Market("canon_mx", "tiendacanon.com.mx", r"/(?:es_mx/)?p/[^/]+"),
    *(Market(key, domain, r"/products/[^/]+/?$", "https://" +
             ("www." if key in {"tie_store","otaa"} else "") + domain +
             "/search/suggest.json?q={q}&resources%5Btype%5D=product") for key,(domain,_) in SHOP_STORES.items()),
    Market("seiko_jp", "seikowatches.com", r"/[a-z]{2,6}-[a-z]{2}/products/[^/]+/[^/]+"),
    Market("nordstrom", "nordstrom.com", r"/s/(?:[^/]+/)?\d+"),
    Market("akeeni", "akeeni.com", r"/products?/[^/]+/?$", "https://akeeni.com/wp-json/wc/store/v1/products?search={q}&per_page=20"),
    Market("shopify", "myshopify.com", r"/products/[^/]+/?$"),
)}
TRACKING = {"_gsid", "tag", "ref", "ref_", "gclid", "fbclid", "qid", "sprefix", "crid", "dib", "dib_tag", "sr", "ufe", "referrer", "tracking_id", "matt_tool", "__mk_es_mx", "keywords", "language", "linkcode", "linkid", "hvadid", "mcid", "scid", "sc2id"}
PUBLIC_KEYS = {"variant", "sku", "skuid", "item_id", "wid", "m", "smid", "seller", "sellerid",
               "var", "th", "psc", "color", "size", "id", "code", "item", "itemcode", "quantity",
               "sku_id", "offeringid", "variation", "variation_id", "pid", "c", "s", "shp", "page"}


def listing(raw):
    if not isinstance(raw, str) or len(raw) > 2048 or re.search(r"[\s\\\x00-\x1f]", raw):
        raise ValueError("Enlace inválido.")
    p = urlsplit(raw)
    host = p.hostname or ""
    if p.scheme != "https" or p.username is not None or p.password is not None or p.port is not None:
        raise ValueError("Se requiere un enlace HTTPS público sin cuenta ni puerto.")
    if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,24}", host) or host.endswith((".localhost", ".local", ".internal", ".test")):
        raise ValueError("Dominio comercial inválido.")
    market = next((m for m in MARKETS.values() if host == m.domain or host.endswith("." + m.domain)), None)
    pairs = parse_qsl(p.query, keep_blank_values=True, max_num_fields=50)
    public = []
    for k, v in pairs:
        if k.lower().startswith("utm_") or k.lower() in TRACKING:
            continue
        if k.lower() not in PUBLIC_KEYS and not (market and market.key == "akeeni" and k.lower() in
                {"body","spring","bcc","plate","airtag","phone","wrap","font","graphic","scale","section"}):
            raise ValueError("El enlace incluye parámetros no identificados. Usa la URL pública de la ficha.")
        public.append((k, v))
    url = urlunsplit(("https", host, p.path or "/", urlencode(sorted(public)), ""))
    direct = bool(market and re.search(market.path, p.path, re.I))
    return (market.key if market else "independiente"), url, direct


def identity(url):
    p = urlsplit(url)
    asin = re.search(AMAZON, p.path, re.I)
    if asin and any(p.hostname in (m.domain, "www." + m.domain) for m in MARKETS.values() if m.path == AMAZON):
        # ASIN already identifies the selected product. Keep seller and
        # explicit variant selectors, remove presentation-only th/psc.
        pairs = [(k,v) for k,v in parse_qsl(p.query, keep_blank_values=True)
                 if k.lower() not in {"th","psc"}]
        return urlunsplit(("https", p.hostname.removeprefix("www."), "/dp/" + asin[0].strip("/").split("/")[-1].upper(), urlencode(sorted(pairs)), ""))
    return url
