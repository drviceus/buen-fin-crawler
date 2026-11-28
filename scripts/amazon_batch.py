"""Use the existing Amazon MX guarded crawler, with its production budgets."""
import time
import catalog
from marketplaces import listing


def run(target):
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
        answer = search({"marca":target["marca"],"modelo":target["modelo"],"paginas":1},include_cards=True)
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
    report.update(ids=sorted(ids),resultado=answer["coverage"].get("amazon","incomplete"),
                  segundos=round(time.monotonic()-started,3))
    return report
