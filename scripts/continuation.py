"""Persist the external work that the ChatGPT client coordinates between calls."""
import json
import time
import uuid

import catalog
from marketplaces import MARKETS, listing
from search_terms import language, queries


def schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS run031(id TEXT PRIMARY KEY, at REAL NOT NULL, args TEXT NOT NULL, local TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS task031(run TEXT, id TEXT, product INTEGER, market TEXT,
                 query TEXT, state TEXT DEFAULT 'pendiente', receipt TEXT, PRIMARY KEY(run,id))""")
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
                q = queries(target,market)
                domain = MARKETS[market].domain if market in MARKETS else None
                # Broaden phrases on demand after an unsuccessful first pass.
                query = " ".join(filter(None,("site:"+domain if domain else "",q[0])))
                key = catalog.signature([i,market,query])
                c.execute("INSERT INTO task031(run,id,product,market,query) VALUES (?,?,?,?,?)",
                          (run,key,i,market,query))
    return run


def request_for(row,target):
    m = row["market"]
    lang = language(m)
    q = row["query"]
    domain = MARKETS[m].domain if m in MARKETS else ""
    plain = q.removeprefix("site:"+domain+" ").strip()
    choices = {"web":{"query":q}, "tinyfish.search":{"query":plain,"language":lang,
               **({"include_domains":domain} if domain else {})}}
    if m in {"independiente","shopify"}:
        choices["shop.search_catalog"] = {"catalog":{"query":plain,"context":{"language":lang}}}
    return {"tarea":row["id"],"producto":row["product"],"tienda":m,"estado":row["state"],
            "ejecutar_una":choices,"alternativas":queries(target,m)[1:4]}


def pending(run, offset=0):
    with catalog.database() as c:
        schema(c)
        row = c.execute("SELECT * FROM run031 WHERE id=?",(run,)).fetchone()
        if row is None:
            raise ValueError("Continuación desconocida.")
        args, local = json.loads(row["args"]), json.loads(row["local"])
        counts = dict(c.execute("SELECT state,count(*) FROM task031 WHERE run=? GROUP BY state",(run,)))
        pending_rows = c.execute("""SELECT * FROM task031 WHERE run=? AND state IN ('pendiente','error')
               ORDER BY CASE state WHEN 'error' THEN 1 ELSE 0 END, rowid LIMIT 9 OFFSET ?""",(run,offset)).fetchall()
        returned = c.execute("""SELECT t.market, t.receipt FROM task031 t WHERE run=? AND receipt IS NOT NULL""",(run,)).fetchall()
        evidence = c.execute("""SELECT DISTINCT t.product,t.market,o.* FROM task031 t JOIN task_offer031 x
              ON x.run=t.run AND x.task=t.id JOIN offer o ON o.id=x.offer WHERE t.run=?""",(run,)).fetchall()
    found = {r["id"] for r in evidence}
    verified, rejected, useful = set(),set(),set()
    for r in evidence:
        v = catalog.view(r,args["productos"][r["product"]])
        if v["estado"] == "verificada":
            verified.add(r["id"])
        if v["coincidencia"] == "falso_positivo":
            rejected.add(r["id"])
        elif v["estado"] != "descartada":
            useful.add(r["id"])
    return {"continuacion":run, "tareas_por_estado":counts,
            "pendientes":[request_for(r,args["productos"][r["product"]]) for r in pending_rows[:8]],
            "siguiente_desplazamiento_tareas":offset+8 if len(pending_rows)>8 else None,
            "tiendas_con_lectura_http_local":sorted({r["tienda"] for r in local if (r.get("consultas_http") or 0)>0}),
            "tiendas_con_consulta_externa_reportada":sorted({r["market"] for r in returned}),
            "ofertas_externas_unicas":len(found),"externas_utiles":len(useful),"externas_verificadas":len(verified),
            "falsos_positivos_externos":len(rejected),"cobertura_local":local,
            "instruccion":"ChatGPT ejecuta una opción por tarea e incorpora fuente, continuacion, tarea, resultado y fichas. Usa TinyFish solo con modalidad gratuita confirmada."},args


def ingest(args):
    run, task = args.get("continuacion"),args.get("tarea")
    if bool(run) != bool(task):
        raise ValueError("Indica continuacion y tarea juntas.")
    outcome = args.get("resultado","con_resultados")
    from provider_rows import normalize
    records = normalize(args)
    if bool(records) != (outcome=="con_resultados"):
        raise ValueError("Usa con_resultados con fichas, o sin_resultados/error con una lista vacía.")
    with catalog.database() as c:
        schema(c)
        if run:
            row = c.execute("SELECT * FROM task031 WHERE run=? AND id=?",(run,task)).fetchone()
            if row is None:
                raise ValueError("La tarea no pertenece a esta continuación.")
            for offer in records:
                m,_,_ = listing(offer["url"])
                if row["market"] not in ("independiente",m) and not (row["market"]=="shopify" and args["fuente"].casefold()=="shop"):
                    raise ValueError("La ficha no pertenece a la tienda de esta tarea.")
            fingerprint = catalog.signature(args)
            previous = json.loads(row["receipt"]) if row["receipt"] else {}
            if row["state"] not in ("pendiente","error") and previous.get("firma") != fingerprint:
                raise ValueError("La tarea ya tiene un resultado diferente.")
        ids = list(dict.fromkeys(catalog.record(c,r,args["fuente"]) for r in records))
        if run:
            receipt = {"fuente":args["fuente"],"firma":fingerprint,"segundos":args.get("segundos"),
                       "nota":args.get("nota"),"fecha_recepcion":time.time(),"costo_proveedor":0}
            if previous.get("firma") != fingerprint:
                c.execute("UPDATE task031 SET state=?, receipt=? WHERE run=? AND id=?",(outcome,json.dumps(receipt),run,task))
                c.executemany("INSERT OR IGNORE INTO task_offer031 VALUES (?,?,?)",[(run,task,i) for i in ids])
        return {"continuacion":run,"recibidas":len(records),"publicaciones_distintas":len(ids),"ids":ids,
                "siguiente":"verificar_fichas" if ids else "buscar_lote"}
