"""Federated discovery through public, externally searched deal sources.
No network, no automatic access grant, and no aggregator result becomes an offer.
"""
import json
import re
import time
from urllib.parse import urlsplit
from marketplaces import listing
from search_terms import queries

# Ordered starting pool, not a measured ranking or an API-access guarantee.
SOURCES = {
    "MX": [
        ("promodescuentos.com","PromoDescuentos","comunidad"),
        ("preciazo.mx","Preciazo","comparador"),
        ("savenero.com","Savenero","historial"),
        ("kazador.mx","Kazador","historial"),
        ("comparaelige.com","ComparaElige","comparador"),
        ("ofertillas.com","Ofertillas","comunidad"),
        ("ofertometromx.com","Ofertómetro MX","ofertas"),
        ("ofertasperronasmx.com.mx","Ofertas Perronas","comunidad"),
        ("preciometro.com","Preciómetro","comparador"),
        ("kompra.mx","Kompra","comparador"),
        ("ofertasia.mx","OfertasIA","ofertas"),
        ("liquidapromos.com.mx","LiquidaPromos","comunidad"),
    ],
    "JP": [
        ("shopping.yahoo.co.jp","Yahoo Shopping comparador","comparador"),
        ("kakaku.com","Kakaku","comparador"),
    ],
}
BY_DOMAIN = {d:(name,kind) for rows in SOURCES.values() for d,name,kind in rows}

def domain_for(url):
    host = urlsplit(url).hostname or ""
    # Yahoo product store pages belong to merchants, not to its comparison site.
    if host == "store.shopping.yahoo.co.jp" or host.endswith(".store.shopping.yahoo.co.jp"):
        return None
    return next((d for d in BY_DOMAIN if host == d or host.endswith("."+d)),None)

def routes(target):
    region=target.get("mercado","MX")
    rows=SOURCES.get(region, SOURCES["MX"]+SOURCES["JP"] if region=="global" else [])
    # Identity-bearing search only, never fan out on generic aliases when model known.
    base=queries(target,"independiente")[0]
    return [{"dominio":d,"nombre":n,"tipo":k,"query":"site:"+d+" "+base,
             "modo_acceso":"busqueda_externa","resultado_esperado":"senal_no_oferta"}
            for d,n,k in rows]

def schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS signal034(
        run TEXT, task TEXT, url TEXT, domain TEXT, at REAL, payload TEXT,
        PRIMARY KEY(run,task,url))""")

def enqueue(c,run,product,target):
    import catalog
    for route in routes(target):
        q=route["query"]
        key=catalog.signature([product,"agregador",q])
        c.execute("INSERT OR IGNORE INTO task031(run,id,product,market,query) VALUES (?,?,?,?,?)",
                  (run,key,product,"agregador",q))

def ingest(c,row,args,records):
    import catalog
    run,task=args["continuacion"],args["tarea"]
    scope=row["query"].split(" ",1)[0].removeprefix("site:")
    if scope not in BY_DOMAIN:
        raise ValueError("Agregador desconocido.")
    if "variantes_shop" in args:
        raise ValueError("Utiliza resultados_web o fichas de señales.")
    clean=[]
    for raw in records:
        _,url,_=listing(raw["url"])
        if domain_for(url)!=scope:
            raise ValueError("La señal no pertenece al agregador de la tarea.")
        # A single signal retains reported evidence, never seller verification.
        r={k:raw[k] for k in ("titulo","evidencia","tipo_evidencia","observado",
                             "precio","moneda","promociones","stock") if k in raw}
        clean.append(dict(r,url=url,dominio=scope,fuente=args["fuente"],
                          estado="senal_pendiente",vigencia="fecha_fuente_no_acreditada" if not raw.get("observado") else "fecha_reportada"))
    fingerprint=catalog.signature(args)
    replay=c.execute("SELECT 1 FROM receipt031 WHERE run=? AND task=? AND hash=?",(run,task,fingerprint)).fetchone()
    if row["state"] not in ("pendiente","parcial","error") and not replay and not args.get("adjuntar_evidencia"):
        raise ValueError("La tarea ya tiene un resultado diferente.")
    at=time.time()
    outcome=args.get("resultado","con_resultados")
    if not replay:
        for r in clean:
            c.execute("INSERT OR REPLACE INTO signal034 VALUES (?,?,?,?,?,?)",
                      (run,task,r["url"],scope,at,json.dumps(r,ensure_ascii=False)))
        c.execute("INSERT OR IGNORE INTO receipt031 VALUES (?,?,?,?,?,?,?)",
                  (run,task,fingerprint,at,args["fuente"],outcome,args.get("segundos")))
        c.execute("UPDATE task031 SET state=?,receipt=? WHERE run=? AND id=?",
                  (outcome,json.dumps({"fuente":args["fuente"],"firma":fingerprint,"nota":args.get("nota"),
                                       "fecha_recepcion":at,"segundos":args.get("segundos")}),run,task))
    return {"continuacion":run,"recibidas":len(records),"senales_distintas":len({r["url"] for r in clean}),
            "publicaciones_distintas":0,"ids":[],"siguiente":"resolver_senales" if clean else "buscar_lote",
            "argumentos_verificar":None,"instruccion":"Abrir señales pertinentes, localizar ficha original del comercio y registrar en tarea de tienda o independiente; nunca considerar una señal como oferta comprable."}

def summary(c,run):
    rows=c.execute("SELECT DISTINCT domain,url FROM signal034 WHERE run=?",(run,)).fetchall()
    signals=c.execute("SELECT payload FROM signal034 WHERE run=? ORDER BY at DESC LIMIT 20",(run,)).fetchall()
    return {"senales_agregadas_unicas":len(rows),"agregadores_con_senales":sorted({r[0] for r in rows}),
            "senales_muestra":[json.loads(r[0]) for r in signals]}
