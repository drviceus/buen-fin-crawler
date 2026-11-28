"""Join public Shopify product variants with currency declared on the same storefront."""
import json
import re
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit, urlunsplit
from bs4 import BeautifulSoup
from marketplaces import listing, SHOP_STORES


def variants(html, body, url):
    doc = BeautifulSoup(html, "html.parser")
    currency = doc.select_one('meta[property="og:price:currency"], meta[property="product:price:currency"]')
    market, _, direct = listing(url)
    if not direct or market not in SHOP_STORES or not currency or currency.get("content") not in {"USD","GBP","MXN","AUD","CAD","EUR"}:
        return []
    p = urlsplit(url)
    params = parse_qs(p.query)
    if set(params) - {"variant"}:
        return []
    data = json.loads(body)
    if data.get("handle") != p.path.rstrip("/").split("/")[-1]:
        return []
    rows = []
    for v in data.get("variants", []):
        vid = str(v.get("id", ""))
        if not vid.isdigit() or params and [vid] != params.get("variant"):
            continue
        if type(v.get("price")) is not int or v["price"] < 0:
            continue
        sku = str(v.get("sku") or "")
        name = str(data.get("title", ""))
        row = {"url": urlunsplit(("https", p.netloc, p.path, "variant="+vid, "")),
               "titulo": name[:300], "vendedor": SHOP_STORES[market][1], "marca": data.get("vendor", ""),
               "variante": str(v.get("public_title") or vid), "moneda": currency["content"],
               "precio": str(Decimal(v["price"]).scaleb(-2)),
               "stock": {True:"disponible", False:"agotado"}.get(v.get("available"),"desconocido")}
        if sku:
            row["referencia"] = sku
            if sku.casefold() == name.strip().casefold():
                row["modelo"] = sku
        if re.search("pre.?order|back.?order|preventa|sobre pedido", name+" "+str(v.get("title","")), re.I):
            row["stock"] = "desconocido"
        rows.append(row)
    return rows
