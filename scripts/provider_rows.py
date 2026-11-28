"""Accept compact public fields from Shop UCP variants and search hits."""
from decimal import Decimal

# Amount exponents for supported provider currencies. Unknown units remain pending.
UNITS = {"USD":2,"MXN":2,"CAD":2,"EUR":2,"GBP":2,"AUD":2,"JPY":0,"KRW":0,"KWD":3}


def normalize(args):
    fields = [k for k in ("fichas","variantes_shop","resultados_web") if k in args]
    if len(fields)!=1:
        raise ValueError("Proporciona fichas, variantes_shop o resultados_web.")
    rows = args[fields[0]]
    if fields[0]=="fichas":
        return rows
    if fields[0]=="variantes_shop" and args["fuente"].casefold()!="shop":
        raise ValueError("Las variantes UCP requieren fuente Shop.")
    records = []
    for item in rows:
        record = {"url":item["url"],"titulo":item["title"]}
        if "observado" in item:
            record["observado"] = item["observado"]
        # Preserve the supplied structured projection and original labels, while
        # removing tracking parameters before storage. Never accept checkout URLs.
        from marketplaces import listing
        record["evidencia_original"] = dict(item,url=listing(item["url"])[1])
        if fields[0]=="resultados_web":
            record["tipo_evidencia"] = item.get("tipo_evidencia","indice")
            if item.get("snippet"):
                record["evidencia"] = item["snippet"]
        else:
            record["tipo_evidencia"] = "catalogo"
            record["variante"] = item["id"]
            if item.get("seller"):
                record["vendedor"] = item["seller"]["name"]
            p = item.get("price",{})
            if p.get("currency") in UNITS:
                record.update(moneda=p["currency"],precio=str(Decimal(p["amount"]).scaleb(-UNITS[p["currency"]])))
            available = item.get("availability",{}).get("available")
            record["stock"] = {True:"disponible",False:"agotado"}.get(available,"desconocido")
        records.append(record)
    return records
