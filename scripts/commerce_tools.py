"""MCP contracts with the same validation on stdio and direct Python calls."""
import re
import time
import catalog
from landed_cost import quote
from marketplaces import MARKETS, listing


def obj(props, required=()):
    return {"type": "object", "properties": props, "additionalProperties": False, "required": list(required)}


def arr(items, limit):
    return {"type": "array", "items": items, "minItems": 1, "maxItems": limit}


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
    elif t == "number":
        ok = type(value) in (float, int) and schema["minimum"] <= value <= schema["maximum"]
    if not ok:
        raise ValueError("Valor inválido en " + path)


TARGET = obj({**{k: string() for k in ("marca", "modelo", "descripcion", "categoria", "caracteristicas", "referencia")},
              "alternativas": arr(string(), 8)})
TIENDA = option([*MARKETS, "independiente"])
SEARCH = obj({"productos": arr(TARGET, 8), "tiendas": arr(TIENDA, len(MARKETS)+1),
              "limite": integer(1, 30), "desplazamiento": integer(0, 100000)}, ["productos"])
MONEY = {"type": "number", "minimum": 0, "maximum": 10**12}
ID = string(64, "[0-9a-f]{64}")
URL = string(2048)
OFFER = obj({"url": URL, **{k: string(300) for k in ("titulo", "marca", "modelo", "referencia", "categoria",
             "caracteristicas", "vendedor", "variante", "condicion")}, "observado": string(40),
             "promociones": arr(obj({"descripcion": string(), "condicion": string(), "importe": MONEY}, ["descripcion"]), 8),
             "moneda": string(3, "[A-Z]{3}"), "stock": option(["disponible","agotado","vendido","eliminado","desconocido"]),
             **{k: MONEY for k in catalog.MONEY}}, ["url"])
COSTS = obj({**{k: MONEY for k in ("envio","impuestos","comision","consolidacion","descuento","cupon_condicional")},
             "condicion": string(), "paquete": obj({k: MONEY for k in ("importe","peso_unidad","peso_total")},
                                                   ["importe","peso_unidad","peso_total"])})
FX = obj({"mxn_por_unidad": MONEY, "fecha": string(10)}, ["mxn_por_unidad", "fecha"])


def plan_read_only(args):
    return catalog.plan(args, log=False)


def search(args):
    from live_sources import allowed, batch
    preliminary = catalog.plan(args, log=False)
    sources = allowed()
    jobs = []
    for p in preliminary["productos"]:
        if not p["ampliacion"]:
            continue
        for m in p["rutas"]:
            specialist = {"akeeni": ("akeeni", "xsto"), "seiko_mx": ("seiko", "srpk", "srpe", "sbsa")}
            if m in specialist and "tiendas" not in args and not any(
                    token in q.casefold() for token in specialist[m] for q in p["consultas"]):
                continue
            if m in sources:
                for query in p["consultas"]:
                    route = MARKETS[m].discovery(query)
                    if route.startswith("https://"):
                        jobs.append((m, route, "search"))
    # Round-robin by query depth so alternatives do not exhaust the first store.
    jobs = list(dict.fromkeys(jobs))
    from itertools import zip_longest
    by_source = {}
    for job in jobs:
        by_source.setdefault(job[0], []).append(job)
    ordered = [j for row in zip_longest(*by_source.values()) for j in row if j]
    reports = batch(ordered[:6]) if ordered else []
    final = catalog.plan(args)
    return {"productos": final["productos"], "cobertura": reports, "consultas_de_fuente_pendientes": max(0,len(jobs)-6),
            "llamadas_de_pago": 0}


def verify(args):
    from live_sources import batch
    jobs, pending = [], []
    for raw in dict.fromkeys(args["urls"]):
        m, url, direct = listing(raw)
        if direct:
            jobs.append((m, url, "detail"))
        else:
            pending.append({"url": url, "resultado": "enlace_sin_adaptador_de_ficha"})
    reports = batch(jobs) + pending
    with catalog.database() as c:
        for report in reports:
            ids = report.get("ids", [])
            rows = [c.execute("SELECT * FROM offer WHERE id=?", (i,)).fetchone() for i in ids]
            report["observaciones"] = [catalog.view(row, args.get("producto")) for row in rows if row]
    return {"cobertura": reports}


def compare(args):
    rows = []
    with catalog.database() as c:
        for case in args["ofertas"]:
            row = c.execute("SELECT * FROM offer WHERE id=?", (case["id"],)).fetchone()
            if not row:
                raise ValueError("Publicación desconocida.")
            offer = catalog.view(row, args.get("producto"))
            costs = quote(offer, case.get("costos", {}), args.get("cambios", {}))
            rows.append({"id": case["id"], "url": offer["url"], "estado": offer["estado"], **costs})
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
        n = c.execute("SELECT count(*) FROM offer").fetchone()[0]
    return {"publicaciones_unicas": n, "ultimas_24h": [dict(r) for r in stats],
            "busquedas_recientes": [dict(r) for r in searches]}


REGISTRY = {
    "planificar_busqueda": (plan_read_only, SEARCH, "Busca en el historial local y prepara rutas por tienda para varios productos, referencias o descripciones. Sin red.", False),
    "buscar_lote": (search, SEARCH, "Descubre en el catálogo y amplía con fuentes localmente autorizadas. Devuelve cobertura y rutas externas.", True),
    "incorporar_fichas": (catalog.ingest, obj({"fuente": string(80), "fichas": arr(OFFER, 100)}, ["fuente","fichas"]),
                          "Incorpora enlaces u observaciones de Shop, ChatGPT, TinyFish u otra fuente al catálogo privado. Evidencia externa pendiente.", False),
    "verificar_fichas": (verify, obj({"urls": arr(URL, 6), "producto": TARGET}, ["urls"]),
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
