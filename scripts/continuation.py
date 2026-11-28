"""Persist the external work that the ChatGPT client coordinates between calls."""
import json
import time
import uuid

import catalog
from marketplaces import MARKETS, listing
from search_terms import language, queries, market_relevant, classify
import discovery
import aggregate_sources


def schema(c):
    aggregate_sources.schema(c)
    c.execute("""CREATE TABLE IF NOT EXISTS run031(id TEXT PRIMARY KEY, at REAL NOT NULL, args TEXT NOT NULL, local TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS task031(run TEXT, id TEXT, product INTEGER, market TEXT,
                 query TEXT, state TEXT DEFAULT 'pendiente', receipt TEXT, PRIMARY KEY(run,id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS verify031(run TEXT, task TEXT, url TEXT, offer TEXT,
                 PRIMARY KEY(run,task,url,offer))""")
    c.execute("""CREATE TABLE IF NOT EXISTS receipt031(run TEXT, task TEXT, hash TEXT, at REAL, provider TEXT,
                 outcome TEXT, seconds REAL, PRIMARY KEY(run,task,hash))""")
    c.execute("""CREATE TABLE IF NOT EXISTS yield031(run TEXT, task TEXT, source TEXT, offer TEXT,
                 at REAL, relevance TEXT, PRIMARY KEY(run,task,source,offer))""")
    c.execute("""CREATE TABLE IF NOT EXISTS task_offer031(run TEXT, task TEXT, offer TEXT,
                 PRIMARY KEY(run,task,offer))""")


def start(args, reports):
    run = uuid.uuid4().hex
    markets = list(dict.fromkeys(args.get("tiendas",list(MARKETS)+["independiente"])))
    with catalog.database() as c:
        schema(c)
        c.execute("INSERT INTO run031 VALUES (?,?,?,?)",(run,time.time(),json.dumps(args),json.dumps(reports)))
        for i, target in enumerate(args["productos"]):
            for market in markets:
                if not market_relevant(target, market):
                    continue
                q = queries(target,market)
                domain = MARKETS[market].domain if market in MARKETS else None
                # Broaden phrases on demand after an unsuccessful first pass.
                query = " ".join(filter(None,("site:"+domain if domain else "",q[0])))
                key = catalog.signature([i,market,query])
                c.execute("INSERT INTO task031(run,id,product,market,query) VALUES (?,?,?,?,?)",
                          (run,key,i,market,query))
            if args.get("agregadores") and "independiente" in markets:
                aggregate_sources.enqueue(c,run,i,target)
            if args.get("modo") == "descubrimiento" and "independiente" in markets:
                learned = discovery.directory(c,target)
                discovery.enqueue(c,run,i,target,[x["dominio"] for x in learned],limit=3)
    return run


def request_for(row,target):
    m = row["market"]
    lang = language(m)
    q = row["query"]
    domain = MARKETS[m].domain if m in MARKETS else discovery.scoped_domain(q) or ""
    if m in {"independiente","agregador"}:
        lang = {"JP":"ja","MX":"es","US":"en"}.get(target.get("mercado"),lang)
    plain = q.removeprefix("site:"+domain+" ").strip()
    choices = {"web":{"query":q}, "tinyfish.search":{"query":plain,"language":lang,
               **({"include_domains":domain} if domain else {})}}
    if m in {"independiente","shopify"} and not discovery.scoped_domain(q):
        choices["shop.search_catalog"] = {"catalog":{"query":plain,"context":{"language":lang}}}
    extra = {"tipo":"senal_agregada","dominio":domain,"instruccion":"Registrar señales del agregador; resolver enlaces de comerciantes por separado."} if m=="agregador" else {}
    return {"tarea":row["id"],"producto":row["product"],"tienda":m,"estado":row["state"],
            "ejecutar_una":choices,"alternativas":queries(target,m)[1:4],**extra}


def pending(run, offset=0):
    with catalog.database() as c:
        schema(c)
        row = c.execute("SELECT * FROM run031 WHERE id=?",(run,)).fetchone()
        if row is None:
            raise ValueError("Continuación desconocida.")
        args, local = json.loads(row["args"]), json.loads(row["local"])
        aggregate = aggregate_sources.summary(c,run)
        counts = dict(c.execute("SELECT state,count(*) FROM task031 WHERE run=? GROUP BY state",(run,)))
        pending_rows = c.execute("""SELECT * FROM task031 WHERE run=? AND state IN ('pendiente','parcial','error')
               ORDER BY CASE state WHEN 'error' THEN 2 WHEN 'parcial' THEN 1 ELSE 0 END,
               CASE market WHEN 'agregador' THEN 0 ELSE 1 END, rowid LIMIT 9 OFFSET ?""",(run,offset)).fetchall()
        verified_rows = c.execute("""SELECT v.task,v.url,t.product,o.* FROM verify031 v JOIN task031 t
                  ON t.run=v.run AND t.id=v.task JOIN offer o ON o.id=v.offer WHERE v.run=?""",(run,)).fetchall()
        returned = c.execute("""SELECT DISTINCT t.market FROM task031 t JOIN receipt031 r ON t.run=r.run AND t.id=r.task
                                WHERE t.run=?""",(run,)).fetchall()
        evidence = c.execute("""SELECT DISTINCT t.product,t.market,o.* FROM task031 t JOIN task_offer031 x
              ON x.run=t.run AND x.task=t.id JOIN offer o ON o.id=x.offer WHERE t.run=?""",(run,)).fetchall()
    stats = {}
    for r in local:
        stat = stats.setdefault(r["tienda"],{"ids":set(),"consultas_http":0,"operaciones":0,"segundos":0.0,"consultas_desconocidas":0})
        stat["ids"].update(r["ids"])
        stat["operaciones"] += 1
        stat["segundos"] += r["segundos"]
        stat["consultas_http"] += r.get("consultas_http") or 0
        stat["consultas_desconocidas"] += r.get("consultas_http") is None
    for stat in stats.values():
        stat["publicaciones_unicas"] = len(stat.pop("ids"))
    domains = sorted({discovery.host(json.loads(r["payload"])["url"]) for r in evidence})
    found = {r["id"] for r in evidence}
    verified = {r["id"] for r in verified_rows if catalog.view(r,args["productos"][r["product"]])["estado"]=="verificada"}
    rejected, useful = set(),set()
    for r in evidence:
        v = catalog.view(r,args["productos"][r["product"]])
        if v["estado"] == "verificada":
            verified.add(r["id"])
        if v["coincidencia"] == "falso_positivo":
            rejected.add(r["id"])
        elif v["estado"] != "descartada":
            useful.add(r["id"])
    return {"continuacion":run, "tareas_por_estado":counts, **aggregate,
            "pendientes":[request_for(r,args["productos"][r["product"]]) for r in pending_rows[:8]],
            "siguiente_desplazamiento_tareas":offset+8 if len(pending_rows)>8 else None,
            "tiendas_con_lectura_http_local":sorted({r["tienda"] for r in local if (r.get("consultas_http") or 0)>0}),
            "tiendas_con_consulta_externa_reportada":sorted({r["market"] for r in returned}),
            "dominios_con_publicaciones_incorporadas":domains,
            "ofertas_externas_unicas":len(found),"externas_utiles":len(useful),"externas_verificadas":len(verified),
            "falsos_positivos_externos":len(rejected),"por_tienda_local":stats,"cobertura_local":local,
            "instruccion":"ChatGPT ejecuta una opción por tarea e incorpora fuente, continuacion, tarea, resultado y fichas. Usa TinyFish solo con modalidad gratuita confirmada."},args


def ingest(args):
    run, task = args.get("continuacion"),args.get("tarea")
    if bool(run) != bool(task):
        raise ValueError("Indica continuacion y tarea juntas.")
    outcome = args.get("resultado","con_resultados")
    from provider_rows import normalize
    records = normalize(args)
    if bool(records) != (outcome in ("con_resultados","parcial")):
        raise ValueError("Usa con_resultados con fichas, o sin_resultados/error con una lista vacía.")
    with catalog.database() as c:
        schema(c)
        if run:
            row = c.execute("SELECT t.*,r.args FROM task031 t JOIN run031 r ON r.id=t.run WHERE t.run=? AND t.id=?",(run,task)).fetchone()
            if row is None:
                raise ValueError("La tarea no pertenece a esta continuación.")
            if row["market"] == "agregador":
                return aggregate_sources.ingest(c,row,args,records)
            for offer in records:
                m,cleaned,_ = listing(offer["url"])
                scope = discovery.scoped_domain(row["query"]) if row["market"] == "independiente" else None
                if scope and not (discovery.host(cleaned) == scope or discovery.host(cleaned).endswith("."+scope)):
                    raise ValueError("La ficha no pertenece al dominio de esta tarea.")
                if row["market"] not in ("independiente",m) and not (row["market"]=="shopify" and args["fuente"].casefold()=="shop"):
                    raise ValueError("La ficha no pertenece a la tienda de esta tarea.")
            fingerprint = catalog.signature(args)
            replay = c.execute("SELECT 1 FROM receipt031 WHERE run=? AND task=? AND hash=?",(run,task,fingerprint)).fetchone()
            if row["state"] not in ("pendiente","parcial","error") and not replay and not args.get("adjuntar_evidencia"):

                raise ValueError("La tarea ya tiene un resultado diferente.")
        offers = []
        for r in records:
            market,_,direct = listing(r["url"])
            if run and json.loads(row["args"]).get("agregadores") and aggregate_sources.domain_for(r["url"]):
                continue  # Aggregator signals belong to a distinct task, never the offer table.
            if "resultados_web" in args and market!="independiente" and not direct:
                continue
            offers.append(r)
        ids = list(dict.fromkeys(catalog.record(c,r,args["fuente"]) for r in offers))
        if run:
            receipt = {"fuente":args["fuente"],"firma":fingerprint,"segundos":args.get("segundos"),
                       "nota":args.get("nota"),"fecha_recepcion":time.time(),"costo_proveedor":0}
            if not replay:
                c.execute("INSERT OR IGNORE INTO receipt031 VALUES (?,?,?,?,?,?,?)",(run,task,fingerprint,time.time(),
                          args["fuente"],outcome,args.get("segundos")))
                c.execute("UPDATE task031 SET state=?, receipt=? WHERE run=? AND id=?",(outcome,json.dumps(receipt),run,task))
                c.executemany("INSERT OR IGNORE INTO task_offer031 VALUES (?,?,?)",[(run,task,i) for i in ids])
                saved = json.loads(row["args"])
                target = saved["productos"][row["product"]]
                views = [catalog.view(c.execute("SELECT * FROM offer WHERE id=?",(i,)).fetchone(),target) for i in ids]
                c.executemany("""INSERT OR REPLACE INTO yield031 VALUES (?,?,?,?,?,?)""",
                              [(run,task,args["fuente"],v["id"],receipt["fecha_recepcion"],
                                "falso_positivo" if v["coincidencia"]=="falso_positivo" else
                                "util" if v["estado"]!="descartada" else "descartada") for v in views])
                if (saved.get("modo") == "descubrimiento" and row["market"] == "independiente"
                        and not discovery.scoped_domain(row["query"])):
                    domains = []
                    for v in views:
                        if (v["estado"] != "descartada" and (v.get("referencia_exacta") or not v["senales"]) and discovery.candidate(v)):
                            domains.append(discovery.host(v["url"]))
                    discovery.enqueue(c,run,row["product"],target,domains[:3])
                # A no-result exact-model query may try one alternate phrase,
                # not cycle through broad category-only queries.
                attempts = c.execute("SELECT COUNT(*) FROM task031 WHERE run=? AND product=? AND market=? AND (? != 'independiente' OR query NOT LIKE 'site:%')",
                                     (run,row["product"],row["market"],row["market"])).fetchone()[0]
                if not (row["market"]=="independiente" and discovery.scoped_domain(row["query"])) and outcome not in ("error","parcial") and attempts < 2 and not any(v["estado"]!="descartada" for v in views):
                    prefix = "site:"+MARKETS[row["market"]].domain+" " if row["market"] in MARKETS else ""
                    for phrase in queries(target,row["market"])[:4]:
                        q = prefix+phrase
                        new = catalog.signature([row["product"],row["market"],q])
                        if c.execute("INSERT OR IGNORE INTO task031(run,id,product,market,query) VALUES (?,?,?,?,?)",
                                     (run,new,row["product"],row["market"],q)).rowcount:
                            break
        selected = list(dict.fromkeys(r["url"] for r in offers))[:6]
        if run and json.loads(row["args"]).get("modo") == "descubrimiento":
            target = json.loads(row["args"])["productos"][row["product"]]
            shortlist_rows = [catalog.view(c.execute("SELECT * FROM offer WHERE id=?",(i,)).fetchone(),target) for i in ids]
            selected = discovery.shortlist(shortlist_rows)
        return {"continuacion":run,"recibidas":len(records),"sin_ficha":len(records)-len(offers),"publicaciones_distintas":len(ids),"ids":ids,
                "siguiente":"verificar_fichas" if selected else "buscar_lote",
                "argumentos_verificar":{"urls":selected,
                    **({"continuacion":run,"tarea":task} if run else {})} if selected else None}

def verification_target(run,task,urls):
    with catalog.database() as c:
        schema(c)
        r = c.execute("""SELECT r.args,t.product FROM run031 r JOIN task031 t ON r.id=t.run
                      WHERE r.id=? AND t.id=?""",(run,task)).fetchone()
        if not r:
            raise ValueError("Continuación o tarea desconocida.")
        known = {json.loads(o[0])["url"] for o in c.execute("""SELECT o.payload FROM task_offer031 x JOIN offer o
                    ON o.id=x.offer WHERE x.run=? AND x.task=?""",(run,task))}
        if any(listing(u)[1] not in known for u in urls):
            raise ValueError("Verifica los enlaces incorporados en esta tarea.")
        return json.loads(r["args"])["productos"][r["product"]]


def link_verification(run,task,reports):
    with catalog.database() as c:
        schema(c)
        for report in reports:
            c.executemany("INSERT OR IGNORE INTO verify031 VALUES (?,?,?,?)",
                          [(run,task,report["url"],i) for i in report.get("ids",[])])
