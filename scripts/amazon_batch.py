"""Use the existing Amazon MX guarded crawler, with its production budgets."""
import time
import catalog
from marketplaces import listing, identity


def run(target, discovery_only=False):
    from buenfin_mcp import search
    from store_guard import StoreGuard, MAX_NAVIGATIONS
    started = time.monotonic()
    report = {"tienda":"amazon_mx","etapa":"crawler_historico","ids":[],"consultas_http":0}
    guard = StoreGuard(catalog.DATA / "access.sqlite3")
    state = guard.status()["stores"].get("amazon",{})
    if state.get("paused") or state.get("busy"):
        return dict(report,resultado="paused" if state.get("paused") else "busy",segundos=0)
    if state.get("navigations_last_hour",0)>=MAX_NAVIGATIONS:
        return dict(report,resultado="rate_limited",segundos=0)
    try:
        answer = search({"marca":target["marca"],"modelo":target["modelo"],"paginas":1},include_cards=True,
                        **({"max_details":0} if discovery_only else {}))
    except (OSError,RuntimeError,ValueError) as exc:
        return dict(report,resultado="error_crawler",error=str(exc)[:200],consultas_http=None,
                    segundos=round(time.monotonic()-started,3))
    ids = set()
    report["consultas_http"] = sum(e.get("source")=="live" for e in answer["audit"] if e.get("stage") in ("search","detail"))
    with catalog.database() as c:
        for row in answer["tarjetas"]+answer["other_details"]+answer["candidates"]:
            try:
                m,url,direct = listing(row["url"])
            except ValueError:
                continue
            if m!="amazon_mx" or not direct:
                continue
            record = {"url":url}
            if row.get("title"):
                record["titulo"] = row["title"]
            for a,b in (("marca","brand"),("vendedor","seller"),("moneda","currency"),("precio","price"),("envio","shipping"),
                        ("observado","checked_at"),("condicion","condition")):
                if row.get(b) is not None:
                    record[a] = row[b]
            record["stock"] = {True:"disponible",False:"agotado"}.get(row.get("stock"),"desconocido")
            ids.add(catalog.record(c,record,"amazon_crawler"))
    if discovery_only:
        report["etapa"] = "descubrimiento"
        report["fichas_abiertas"] = sum(e.get("stage")=="detail" for e in answer["audit"])
    report.update(ids=sorted(ids),resultado=answer["coverage"].get("amazon","incomplete"),
                  segundos=round(time.monotonic()-started,3))
    return report


def verify(target, urls):
    """Selectively inspect known ASIN pages using the guarded historical crawler."""
    from buenfin_mcp import search
    start = time.monotonic()
    urls = list(dict.fromkeys(urls))
    jobs = []
    for raw in urls:
        m, url, direct = listing(raw)
        if m != "amazon_mx" or not direct:
            raise ValueError("Se requiere una ficha Amazon México.")
        jobs.append(url)
    # The crawler's own guard enforces robots, pauses, cache and shared budget.
    try:
        answer = search({"marca":target["marca"],"modelo":target["modelo"],"paginas":1},
                        max_details=0, seed_urls=jobs)
    except (OSError,RuntimeError,ValueError):
        return [{"tienda":"amazon_mx","url":u,"etapa":"detail","resultado":"error_crawler",
                 "ids":[],"consultas_http":None,"segundos":round(time.monotonic()-start,3)} for u in jobs]
    reports = []
    # Only the crawler's eligible candidates may establish positive verification.
    eligible = {identity(r["url"]):r for r in answer["candidates"]}
    details = {identity(r["url"]):r for r in answer["other_details"]}
    details.update(eligible)
    audit = [e for e in answer["audit"] if e.get("stage")=="detail"]
    with catalog.database() as c:
        for url in jobs:
            key = identity(url)
            row = details.get(key)
            event = next((e for e in audit if e.get("url") and identity(e["url"])==key),{})
            ids = []
            if row and event:
                record = {"url":row["url"],"titulo":row.get("title") or target["modelo"],
                          "stock":{True:"disponible",False:"agotado"}.get(row.get("stock"),"desconocido")}
                for a,b in (("marca","brand"),("vendedor","seller"),("precio","price"),("moneda","currency"),
                            ("envio","shipping"),("condicion","condition"),("observado","checked_at")):
                    if row.get(b) is not None:
                        record[a] = row[b]
                # Do not infer seller, timestamp, or model from the requested target.
                if row.get("match"):
                    record["modelo"] = target["modelo"]
                verified = bool(key in eligible and event.get("result")=="ok" and
                                row.get("seller") and row.get("checked_at"))
                ids.append(catalog.record(c,record,"ficha_local" if verified else "amazon_crawler",verified))
            reports.append({"tienda":"amazon_mx","url":url,"etapa":"detail","resultado":event.get("result","sin_evidencia"),
                            "ids":ids,"consultas_http":int(event.get("source")=="live"),
                            "segundos":round(time.monotonic()-start,3) if not reports else 0})
    return reports
