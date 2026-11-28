"""Read-only registered catalog APIs. No key is persisted in a URL or report."""
import json
import subprocess
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from marketplaces import listing

ENDPOINT = {"yahoo_shopping":"https://shopping.yahooapis.jp/ShoppingWebService/V3/itemSearch",
            "rakuten":"https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20260701"}


def secret(service):
    r = subprocess.run(["/usr/bin/security","find-generic-password","-a","buenfin","-s",service,"-w"],
                       capture_output=True,text=True,timeout=4)
    return r.stdout.strip() if r.returncode == 0 else None


def request(market, route):
    parts = urlsplit(route)
    if market == "rakuten":
        keyword = unquote(parts.path.removeprefix("/search/mall/").rstrip("/"))
        app, key = secret("BuenFin.Rakuten.AppID"),secret("BuenFin.Rakuten.AccessKey")
        if not app or not key:
            return None
        params = {"applicationId":app,"keyword":keyword,"hits":30,"formatVersion":2,"format":"json"}
        headers = {"accessKey":key}
    else:
        app = secret("BuenFin.YahooShopping.ClientID")
        if not app:
            return None
        params = {"appid":app,"query":parse_qs(parts.query)["p"][0],"results":50}
        headers = {}
    return ENDPOINT[market]+"?"+urlencode(params),headers


def rows(market, body):
    data = json.loads(body)
    results = []
    for item in data["Items" if market=="rakuten" else "hits"]:
        if market=="rakuten":
            link,title,price = item.get("itemUrl"),item.get("itemName"),item.get("itemPrice")
            seller,reference,stock = item.get("shopName"),item.get("itemCode"),item.get("availability")
        else:
            link,title,price = item.get("url"),item.get("name"),item.get("price")
            seller,reference,stock = item.get("seller",{}).get("name"),item.get("janCode") or item.get("code"),item.get("inStock")
        try:
            origin,url,direct = listing(link)
        except ValueError:
            continue
        if market!=origin or not direct or not title:
            continue
        vals = {"url":url,"titulo":title[:300],"precio":price,"moneda":"JPY","referencia":reference,
                "vendedor":seller,"condicion":{"new":"nuevo","used":"usado"}.get(item.get("condition")),"tipo_evidencia":"catalogo","stock":{1:"disponible",0:"agotado"}.get(stock,"desconocido")}
        results.append({k:v for k,v in vals.items() if v is not None})
    return results
