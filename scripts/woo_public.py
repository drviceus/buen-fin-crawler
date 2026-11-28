"""Read publicly documented WooCommerce Store API products for AKEENi."""
import json
import re
from decimal import Decimal
from urllib.parse import quote, urlsplit
from marketplaces import identity, listing

API = "https://akeeni.com/wp-json/wc/store/v1/products"


def endpoint(stage, url):
    if stage == "search":
        return url if url.startswith(API + "?search=") else None
    p = urlsplit(url)
    match = re.fullmatch(r"/product/([a-z0-9-]+)/?", p.path)
    if match and not p.query:
        return API + "?slug=" + quote(match[1])
    return None


def parse(body, stage, requested):
    rows = []
    values = json.loads(body)
    if not isinstance(values, list):
        raise ValueError("Respuesta de catálogo inválida.")
    for item in values:
        market, url, direct = listing(item["permalink"])
        if market != "akeeni" or not direct or stage == "detail" and identity(requested).rstrip("/") != identity(url).rstrip("/"):
            continue
        prices = item["prices"]
        minor = prices["currency_minor_unit"]
        if type(minor) is not int or not 0 <= minor <= 6 or not str(prices.get("price", "")).isdigit():
            continue
        row = {"url": url, "titulo": item["name"][:300], "vendedor": "AKEENi", "marca": "AKEENi",
               "moneda": prices["currency_code"], "precio": str(Decimal(prices["price"]).scaleb(-minor))}
        if item.get("sku"):
            row["referencia"] = item["sku"]
        if item.get("is_in_stock") is False:
            row["stock"] = "agotado"
        elif (item.get("is_in_stock") is True and item.get("is_purchasable") is True and
              not item.get("is_on_backorder") and item.get("type") == "simple" and not prices.get("price_range")):
            row["stock"] = "disponible"
        else:
            row["stock"] = "desconocido"
        rows.append(row)
    return rows

