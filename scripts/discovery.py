"""Local discovery directory. No network; observed domains never grant access."""
import json
import re
from urllib.parse import urlsplit
from marketplaces import MARKETS, identity, listing
from search_terms import fold, translate, classify, queries

def host(url):
    return urlsplit(url).hostname.removeprefix("www.")

def known(domain):
    return any(domain == m.domain or domain.endswith("." + m.domain) for m in MARKETS.values())

def candidate(row):
    url = row.get("url", "")
    from aggregate_sources import domain_for
    if domain_for(url):
        return False
    try:
        market, cleaned, direct = listing(url)
    except ValueError:
        return False
    path = urlsplit(cleaned).path.casefold()
    # Unknown domains are leads only. Require a specific product-shaped URL
    # or a reported opened product page; never store search/home pages as shops.
    if not path.strip("/") or path.endswith((".pdf", ".jpg", ".png")) or re.search(r"(?:^|/)(?:search|blog|compare|category|categories|collections)/?$", path):
        return False
    if market != "independiente":
        return direct
    return bool(re.search(r"/(?:products?|product-detail|p|ip|itm|item|articulo)/|/(?:p|product)$|\.html$",path)
                or row.get("tipo_evidencia") == "ficha_abierta")

def directory(conn, target, limit=12):
    """Recover matching historical sources; distinct listings, not raw receipts."""
    import catalog
    # Reuse the indexed catalog search rather than scanning the whole history.
    # Bound the sample and keep only positive evidence of identity or category.
    rows, _, _ = catalog.lookup(conn,target,list(MARKETS)+["independiente"],200)
    result = {}
    category = translate(target.get("categoria",""),"en")
    for r in rows:
        if not candidate(r):
            continue
        domain = host(r["url"])
        if known(domain):
            continue
        signals, exact, incompatible = classify(r,target)
        same_category = bool(category and category in translate(r.get("categoria","")+" "+r.get("titulo",""),"en"))
        if incompatible or not (exact or same_category):
            continue
        item = result.setdefault(domain,{"dominio":domain,"urls":set(),"exactas":set(),"fuentes":set(),"ultima_observacion":""})
        key = identity(r["url"])
        item["urls"].add(key)
        if exact:
            item["exactas"].add(key)
        item["fuentes"].add(r.get("fuente","desconocida"))
        item["ultima_observacion"] = max(item["ultima_observacion"],r.get("fecha",""))
    ranked = sorted(result.values(),key=lambda x:(len(x["exactas"]),len(x["urls"]),x["ultima_observacion"]),reverse=True)
    return [{"dominio":x["dominio"],"publicaciones_historicas":len(x["urls"]),
             "coincidencias_exactas":len(x["exactas"]),"fuentes":sorted(x["fuentes"]),
             "ultima_observacion":x["ultima_observacion"],
             "acceso":"solo_descubrimiento_externo"} for x in ranked[:limit]]

def scoped_domain(query):
    match = re.match(r"^site:([a-z0-9.-]+) ",query)
    return match[1] if match else None

def enqueue(conn, run, product, target, domains, limit=5):
    """Bound automatic expansion; known stores are not duplicated."""
    import catalog
    base = queries(target,"independiente")[0]
    existing = conn.execute("SELECT query FROM task031 WHERE run=? AND product=? AND market='independiente'",(run,product)).fetchall()
    scoped = {scoped_domain(r[0]) for r in existing} - {None}
    added = 0
    for domain in dict.fromkeys(domains):
        if len(scoped) >= limit:
            break
        if domain in scoped or known(domain) or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,24}",domain):
            continue
        query = "site:"+domain+" "+base
        key = catalog.signature([product,"independiente",query])
        added += conn.execute("INSERT OR IGNORE INTO task031(run,id,product,market,query) VALUES (?,?,?,?,?)",
                              (run,key,product,"independiente",query)).rowcount
        scoped.add(domain)
    return added


def shortlist(rows, limit=6):
    """Prioritize useful distinct URLs without comparing unlike currencies."""
    from decimal import Decimal, InvalidOperation
    groups = {}
    for row in rows:
        if row.get("estado") == "descartada" or not candidate(row):
            continue
        if row.get("estado") == "verificada":
            continue
        level = {"ficha_abierta":0,"catalogo":1,"indice":2}.get(row.get("tipo_evidencia"),3)
        try:
            price = Decimal(row["precio"])
        except (KeyError,TypeError,InvalidOperation):
            price = Decimal("Infinity")
        priority = (0 if row.get("referencia_exacta") else 1, level, price)
        groups.setdefault(row.get("moneda") or "?",[]).append((priority,row))
    for group in groups.values():
        group.sort(key=lambda x:x[0])
    result, seen = [], set()
    while groups and len(result) < limit:
        for currency in list(groups):
            group = groups[currency]
            while group:
                _, row = group.pop(0)
                key = identity(row["url"])
                if key not in seen:
                    result.append(row["url"])
                    seen.add(key)
                    break
            if not group:
                del groups[currency]
            if len(result) >= limit:
                break
    return result
