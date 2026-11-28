"""MCP contracts with the same validation on stdio and direct Python calls."""
import re
import sys
import resource
import time
import catalog
from landed_cost import quote
from marketplaces import MARKETS, SHOP_STORES, listing
from search_terms import queries, market_relevant
from concurrent.futures import ThreadPoolExecutor
import continuation
import amazon_batch
import discovery
import aggregate_sources


def obj(props, required=()):
    return {"type": "object", "properties": props, "additionalProperties": False, "required": list(required)}


def arr(items, limit, minimum=1):
    return {"type": "array", "items": items, "minItems": minimum, "maxItems": limit}


def string(limit=180, pattern=None):
    schema = {"type": "string", "minLength": 1, "maxLength": limit}
    if pattern:
        schema["pattern"] = pattern
    return schema


def integer(lo, hi):
    return {"type": "integer", "minimum": lo, "maximum": hi}


def option(values):
    return {"type": "string", "enum": list(values)}


def validate(value, schema, path="argumentos"):
    t = schema["type"]
    ok = True
    if t == "object":
        ok = isinstance(value, dict) and all(k in value for k in schema.get("required", []))
        if ok:
            for k, val in value.items():
                sub = schema.get("properties", {}).get(k, schema.get("additionalProperties"))
                if not isinstance(sub, dict):
                    ok = False
                    break
                validate(val, sub, path + "." + k)
    elif t == "array":
        ok = isinstance(value, list) and schema["minItems"] <= len(value) <= schema["maxItems"]
        if ok:
            for val in value:
                validate(val, schema["items"], path)
    elif t == "string":
        ok = (isinstance(value, str) and bool(value.strip()) and len(value) <= schema.get("maxLength", 300)
              and not any(ord(ch) < 32 for ch in value) and ("enum" not in schema or value in schema["enum"])
              and ("pattern" not in schema or re.fullmatch(schema["pattern"], value)))
    elif t == "integer":
        ok = type(value) is int and schema["minimum"] <= value <= schema["maximum"]
    elif t == "boolean":
        ok = type(value) is bool
    elif t == "number":
        ok = type(value) in (float, int) and schema["minimum"] <= value <= schema["maximum"]
    if not ok:
        raise ValueError("Valor inválido en " + path)


TARGET = obj({**{k: string() for k in ("marca", "modelo", "descripcion", "categoria", "caracteristicas", "referencia")},
              "alternativas": arr(string(), 8), "mercado": option(["MX","JP","US","global"])})
TIENDA = option([*MARKETS, "independiente"])
SEARCH = obj({"productos": arr(TARGET, 8), "tiendas": arr(TIENDA, len(MARKETS)+1),
              "limite": integer(1, 30), "desplazamiento": integer(0, 100000),
              "modo": option(["descubrimiento","completo"]), "agregadores":{"type":"boolean"}}, ["productos"])
BATCH = obj(dict(SEARCH["properties"], continuacion=string(32,"[0-9a-f]{32}"),
                 desplazamiento_tareas=integer(0,10000)))
MONEY = {"type": "number", "minimum": 0, "maximum": 10**12}
ID = string(64, "[0-9a-f]{64}")
URL = string(2048)
OFFER = obj({"url": URL, **{k: string(300) for k in ("titulo", "marca", "modelo", "referencia", "categoria",
             "caracteristicas", "vendedor", "variante", "condicion")}, "observado": string(40),
             "promociones": arr(obj({"descripcion": string(), "condicion": string(), "importe": MONEY}, ["descripcion"]), 8),
             "evidencia":string(1200), "tipo_evidencia":option(["indice","catalogo","ficha_abierta"]),
             "moneda": string(3, "[A-Z]{3}"), "stock": option(["disponible","agotado","vendido","eliminado","desconocido"]),
             **{k: MONEY for k in catalog.MONEY}}, ["url"])
COSTS = obj({**{k: MONEY for k in ("envio","impuestos","comision","consolidacion","descuento","cupon_condicional")},
             "condicion": string(), "paquete": obj({k: MONEY for k in ("importe","peso_unidad","peso_total")},
                                                   ["importe","peso_unidad","peso_total"])})
FX = obj({"mxn_por_unidad": MONEY, "fecha": string(10)}, ["mxn_por_unidad", "fecha"])


def plan_read_only(args):
    plan = catalog.plan(args, log=False)
    for i, product in enumerate(plan["productos"]):
        routes = []
        for market in args.get("tiendas",list(MARKETS)+["independiente"]):
            if not market_relevant(product["producto"], market):
                continue
            q = queries(product["producto"],market)[0]
            prefix = "site:"+MARKETS[market].domain+" " if market in MARKETS else ""
            key = catalog.signature([i,market,prefix+q])
            routes.append(continuation.request_for({"id":key,"product":i,"market":market,
                          "query":prefix+q,"state":"generada"},product["producto"]))
        product["consultas_externas_muestra"] = routes[:4]
        product["rutas_generadas"] = len(routes)
        if args.get("agregadores"):
            product["fuentes_agregadas"] = aggregate_sources.routes(product["producto"])
    return plan


def search(args):
    from live_sources import allowed, batch
    if args.get("continuacion"):
        if set(args) - {"continuacion","desplazamiento_tareas"}:
            raise ValueError("Para reanudar usa solo la continuación y el desplazamiento de tareas.")
        status, saved = continuation.pending(args["continuacion"],args.get("desplazamiento_tareas",0))
        return dict(status,productos=catalog.plan(saved,log=False)["productos"],llamadas_de_pago=0)
    if not args.get("productos"):
        raise ValueError("Indica productos o continuacion.")
    preliminary = catalog.plan(args, log=False)
    sources = allowed()
    explicit = "tiendas" in args
    first, expansion, legacy = [], [], []
    for product in preliminary["productos"]:
        target = product["producto"]
        for market in product["rutas"]:
            if not market_relevant(target, market):
                continue
            if market not in sources and market+"_api" not in sources and not (market=="amazon_mx" and "amazon_crawler" in sources):
                continue
            terms = queries(target,market)
            if market == "amazon_mx":
                if explicit and target.get("marca") and target.get("modelo"):
                    legacy.append(target)
                continue
            routes = [MARKETS[market].discovery(q) for q in terms]
            jobs = [(market,url,"search") for url in routes if url.startswith("https://")]
            if jobs:
                first.append(jobs[0])
                expansion.extend((jobs[0],job) for job in jobs[1:])
    first = list(dict.fromkeys(first))
    # The legacy Amazon crawler has its own guard. Run it concurrently
    # only with distinct domains; no Amazon regional workers overlap.
    def amazon_worker():
        if args.get("modo") == "descubrimiento":
            return amazon_batch.run(legacy[0], discovery_only=True)
        return amazon_batch.run(legacy[0])

    def initial_batch():
        return batch(first[:6]) if first else []

    concurrent = bool(legacy and first and not any(j[0].startswith("amazon_") for j in first))
    if concurrent:
        with ThreadPoolExecutor(max_workers=2) as pool:
            amazon_future = pool.submit(amazon_worker)
            reports = initial_batch()
            amazon_report = amazon_future.result()
    else:
        reports = initial_batch()
        amazon_report = None
    empty = {(r["tienda"],r["url"],"search") for r in reports if r["resultado"] in ("ok","sin_evidencia","cache") and not r["ids"]}
    more = list(dict.fromkeys(job for parent,job in expansion if parent in empty and job not in first))
    budget = max(0,6-len(reports))
    if budget and more:
        reports.extend(batch(more[:budget]))
    if legacy:
        reports.append(amazon_report if concurrent else amazon_worker())
    final = catalog.plan(args)
    run = continuation.start(args,reports)
    status,_ = continuation.pending(run)
    return dict(status, productos=final["productos"], cobertura=reports, modo=args.get("modo","completo"),
                consultas_de_fuente_pendientes=max(0,len(first)-6)+max(0,len(more)-budget)+max(0,len(legacy)-1),
                llamadas_de_pago=0)


def verify(args):
    from live_sources import batch
    run,task = args.get("continuacion"),args.get("tarea")
    if bool(run)!=bool(task):
        raise ValueError("Indica continuacion y tarea juntas.")
    target = continuation.verification_target(run,task,args["urls"]) if run else args.get("producto")
    from live_sources import allowed
    jobs, pending, amazon = [], [], []
    authorized = allowed()
    for raw in dict.fromkeys(args["urls"]):
        m, url, direct = listing(raw)
        if direct and m == "amazon_mx" and "amazon_crawler" in authorized and target and target.get("marca") and target.get("modelo"):
            amazon.append(url)
        elif direct:
            jobs.append((m, url, "detail"))
        else:
            pending.append({"url": url, "resultado": "enlace_sin_adaptador_de_ficha"})
    if amazon and jobs and not any(j[0].startswith("amazon_") for j in jobs):
        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(amazon_batch.verify,target,amazon)
            reports = batch(jobs) + future.result() + pending
    else:
        reports = batch(jobs) + (amazon_batch.verify(target,amazon) if amazon else []) + pending
    with catalog.database() as c:
        for report in reports:
            ids = report.get("ids", [])
            rows = [c.execute("SELECT * FROM offer WHERE id=?", (i,)).fetchone() for i in ids]
            report["observaciones"] = [catalog.view(row, target) for row in rows if row]
    if run:
        continuation.link_verification(run,task,reports)
    comparable = [{"id":v["id"]} for r in reports for v in r["observaciones"] if v["estado"]=="verificada"]
    return {"cobertura":reports,"siguiente_comparar_costos":{"ofertas":comparable} if comparable else None}


def compare(args):
    rows = []
    with catalog.database() as c:
        for case in args["ofertas"]:
            row = c.execute("SELECT * FROM offer WHERE id=?", (case["id"],)).fetchone()
            if not row:
                raise ValueError("Publicación desconocida.")
            offer = catalog.view(row, args.get("producto"))
            costs = quote(offer, case.get("costos", {}), args.get("cambios", {}))
            rows.append({"id": case["id"], "url": offer["url"], "estado": offer["estado"], "nivel_evidencia":offer["nivel_evidencia"], "vigencia_evidencia":offer["vigencia_evidencia"], "precio_publicado":offer.get("precio"), **costs})
    from decimal import Decimal
    rows.sort(key=lambda r: ({"verificada": 0, "pendiente": 1, "descartada": 2}[r["estado"]],
                             r["total_mxn"] is None, Decimal(r["total_mxn"] or 0)))
    return {"ofertas": rows}


def metrics(args):
    with catalog.database() as c:
        since = time.time()-86400
        stats = c.execute("""SELECT market AS tienda, result AS resultado, COUNT(*) AS operaciones,
              SUM(hits) AS observaciones, SUM(requests) AS consultas_http, ROUND(SUM(seconds),3) AS segundos FROM performance
              WHERE at >= ? GROUP BY market,result""", (since,)).fetchall()
        searches = c.execute("SELECT at,request,hits FROM searches ORDER BY rowid DESC LIMIT 8").fetchall()
        continuation.schema(c)
        external = c.execute("""SELECT r.provider AS fuente,t.market AS tienda,count(*) AS consultas,
                  sum(r.outcome='error') AS errores, round(sum(r.seconds),3) AS segundos_reportados,
                  count(r.seconds) AS consultas_cronometradas FROM receipt031 r JOIN task031 t
                  ON r.run=t.run AND r.task=t.id WHERE r.at>=? GROUP BY r.provider,t.market""",(since,)).fetchall()
        sources = c.execute("""SELECT y.source AS fuente,t.market AS tienda,y.relevance AS evaluacion,
                  COUNT(DISTINCT y.offer) AS publicaciones_unicas FROM yield031 y JOIN task031 t
                  ON y.run=t.run AND y.task=t.id WHERE y.at>=? GROUP BY y.source,t.market,y.relevance""",(since,)).fetchall()
        recent = c.execute("SELECT id AS continuacion,at AS fecha_epoch FROM run031 ORDER BY at DESC LIMIT 8").fetchall()
        n = c.execute("SELECT count(*) FROM offer").fetchone()[0]
        signals = [dict(r) for r in c.execute("SELECT domain AS dominio,COUNT(DISTINCT url) AS senales FROM signal034 WHERE at>=? GROUP BY domain",(since,))]
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return {"proceso_mcp":{"cpu_segundos":usage.ru_utime+usage.ru_stime,
                           "memoria_pico_mib":round(usage.ru_maxrss/(1024**2 if sys.platform=="darwin" else 1024),2)},
            "continuaciones_recientes":[dict(r) for r in recent], "rendimiento_externo_24h":[dict(r) for r in sources],
            "publicaciones_unicas": n, "senales_agregadas_24h":signals, "ultimas_24h": [dict(r) for r in stats],
            "consultas_externas_24h":[dict(r) for r in external],"costo_adicional_proveedores":0,
            "busquedas_recientes": [dict(r) for r in searches]}


WEB_HIT = obj({"url":URL,"title":string(300),"snippet":string(1200),"observado":string(40),
               "tipo_evidencia":option(["indice","ficha_abierta"])},["url","title"])
SHOP_VARIANT = obj({"url":URL,"title":string(300),"id":string(180),"observado":string(40),
    "price":obj({"amount":integer(0,10**12),"currency":string(3,"[A-Z]{3}")},["amount","currency"]),
    "seller":obj({"name":string(180)},["name"]),
    "availability":obj({"available":{"type":"boolean"}},["available"])},["url","title","id"])
IMPORT = obj({"fuente":string(80),"fichas":arr(OFFER,100,0),"variantes_shop":arr(SHOP_VARIANT,100,0),
              "resultados_web":arr(WEB_HIT,100,0),"continuacion":string(32,"[0-9a-f]{32}"),"tarea":ID,
              "resultado":option(["con_resultados","parcial","sin_resultados","error"]),"nota":string(300),"adjuntar_evidencia":{"type":"boolean"},
              "segundos":{"type":"number","minimum":0,"maximum":86400}},["fuente"])

# Preserve the existing single-task interface. A separate batch call accepts
# a bounded list of the same validated receipts, with independent transactions.
IMPORT_BATCH = obj({"tareas": arr(IMPORT, 24)}, ["tareas"])


def import_batch(args):
    from sqlite3 import Error as SQLiteError
    results = []
    for item in args["tareas"]:
        try:
            answer = continuation.ingest(item)
            results.append({"tarea": item.get("tarea"), "ok": True, "resultado": answer})
        except (ValueError, KeyError, RuntimeError, SQLiteError) as exc:
            results.append({"tarea": item.get("tarea"), "ok": False, "error": str(exc)[:300]})
    return {"procesadas": len(results), "correctas": sum(r["ok"] for r in results),
            "resultados": results}


REGISTRY = {
    "planificar_busqueda": (plan_read_only, SEARCH, "Busca en el historial local y prepara rutas por tienda para varios productos, referencias o descripciones. Sin red.", False),
    "buscar_lote": (search, BATCH, "Busca en el Mac. modo=descubrimiento evita detalles Amazon hasta seleccionar ASIN; agregadores=true con independiente añade fuentes de ofertas y comparadores como señales separadas. Ejecuta búsquedas externas en ChatGPT, registra con incorporar_lote y reanuda por continuacion.", True),
    "incorporar_fichas": (continuation.ingest, IMPORT,
                          "Registra la fuente, tarea, continuación y resultado, incluso sin hallazgos. Admite variantes_shop, resultados_web o fichas. Devuelve los argumentos de verificación.", False),
    "incorporar_lote": (import_batch, IMPORT_BATCH, "Registra hasta 24 recibos de tareas externas en una llamada, cada uno con su resultado y evidencia. No consulta tiendas.", False),
    "verificar_fichas": (verify, obj({"urls": arr(URL, 6), "producto": TARGET,"continuacion":string(32,"[0-9a-f]{32}"),"tarea":ID}, ["urls"]),
                         "Consulta fichas permitidas y guarda evidencia fechada, variantes y cobertura.", True),
    "comparar_costos": (compare, obj({"ofertas": arr(obj({"id": ID,"costos": COSTS}, ["id"]), 50),
                       "producto": TARGET, "cambios": {"type": "object","additionalProperties":FX}}, ["ofertas"]),
                       "Compara costo por unidad en MXN; documenta moneda, cambio, costos ausentes y cupones condicionales.", False),
    "historial_precios": (catalog.history, obj({"id": ID, "limite": integer(1,100)}, ["id"]), "Recupera las observaciones de una publicación.", False),
    "metricas_buenfin": (metrics, obj({}), "Devuelve rendimiento por tienda y búsquedas recientes del catálogo privado.", False),
}


def definitions():
    read_only = {"planificar_busqueda", "comparar_costos", "historial_precios", "metricas_buenfin"}
    return [{"name": name, "description": desc,"inputSchema": schema,
             "annotations": {"readOnlyHint": name in read_only, "destructiveHint": False, "openWorldHint": network}}
            for name, (_, schema, desc, network) in REGISTRY.items()]


def call(name, args):
    fn, schema, _, _ = REGISTRY[name]
    validate(args, schema)
    return fn(args)
