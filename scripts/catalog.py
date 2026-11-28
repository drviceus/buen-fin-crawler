"""Private SQLite catalog. Caller-supplied evidence is always provisional."""
import hashlib
import json
import os
import re
import sqlite3
import time
from search_terms import classify, fold, queries, market_relevant
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from landed_cost import number
from marketplaces import MARKETS, SHOP_STORES, identity, listing
from urllib.parse import parse_qs, urlsplit, urlunsplit

DATA = Path(__file__).resolve().parents[1] / ".buen-fin-local"
FRESH = 600
OUT = {"agotado", "vendido", "eliminado"}
MONEY = ("precio", "envio", "impuestos", "comision", "consolidacion")


def signature(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


@contextmanager
def database():
    DATA.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = DATA / "catalogo.sqlite3"
    os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS offer(id TEXT PRIMARY KEY, market TEXT, words TEXT, at REAL, payload TEXT);
        CREATE TABLE IF NOT EXISTS observation(id TEXT, event TEXT, at REAL, payload TEXT, PRIMARY KEY(id,event));
        CREATE INDEX IF NOT EXISTS observation_time ON observation(id,at DESC);
        CREATE INDEX IF NOT EXISTS offer_market ON offer(market);
        CREATE TABLE IF NOT EXISTS searches(at REAL, request TEXT, hits INTEGER);
        CREATE TABLE IF NOT EXISTS performance(market TEXT, at REAL, result TEXT, seconds REAL, hits INTEGER, requests INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS performance_at ON performance(at);
        """)
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS catalog_meta (name TEXT PRIMARY KEY)")
            if not conn.execute("SELECT 1 FROM catalog_meta WHERE name='substring_index'").fetchone():
                try:
                    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS offer_fts USING fts5(words, content='offer',content_rowid='rowid',tokenize='trigram')")
                except sqlite3.OperationalError as exc:
                    if "tokenizer" not in str(exc) and "no such module" not in str(exc):
                        raise
                else:
                    if conn.execute("INSERT OR IGNORE INTO catalog_meta VALUES ('substring_index')").rowcount:
                        conn.execute("INSERT INTO offer_fts(offer_fts) VALUES ('rebuild')")
                        conn.execute("""CREATE TRIGGER offer_insert AFTER INSERT ON offer BEGIN
                                      INSERT INTO offer_fts(rowid,words) VALUES(new.rowid,new.words); END""")
                        conn.execute("""CREATE TRIGGER offer_update AFTER UPDATE OF words ON offer BEGIN
                                      INSERT INTO offer_fts(offer_fts,rowid,words) VALUES('delete',old.rowid,old.words);
                                      INSERT INTO offer_fts(rowid,words) VALUES(new.rowid,new.words); END""")
            if conn.execute("INSERT OR IGNORE INTO catalog_meta VALUES ('tie_storefronts_031')").rowcount:
                for row in conn.execute("SELECT id,payload FROM offer WHERE market='independiente'").fetchall():
                    old = json.loads(row["payload"])
                    key = listing(old["url"])[0]
                    if key in SHOP_STORES:
                        conn.execute("UPDATE offer SET market=?,payload=json_set(payload,'$.tienda',?,'$.ficha',1) WHERE id=?",
                                     (key,key,row["id"]))
            conn.execute("CREATE TABLE IF NOT EXISTS store_variant031(identity TEXT PRIMARY KEY,id TEXT NOT NULL)")
            if conn.execute("INSERT OR IGNORE INTO catalog_meta VALUES ('store_variant_keys_031')").rowcount:
                for row in conn.execute("SELECT id,market,payload FROM offer WHERE market IN (%s) ORDER BY at DESC" %
                                        ",".join("?" for _ in SHOP_STORES),tuple(SHOP_STORES)):
                    r = json.loads(row["payload"])
                    conn.execute("INSERT OR IGNORE INTO store_variant031 VALUES (?,?)",
                                 (offer_key(row["market"],r["url"],r),row["id"]))
            yield conn
    finally:
        conn.close()


def offer_key(market,url,r):
    seller = fold(r.get("vendedor", ""))
    variant = r.get("variante", "")
    canonical = identity(url)
    if market in SHOP_STORES:
        parts = urlsplit(url)
        url_variant = parse_qs(parts.query).get("variant", [])
        if len(url_variant)==1 and url_variant[0].isdigit():
            # Only merge the same direct variant and merchant. A different
            # seller or condition still has a separate price and history.
            variant = url_variant[0]
            canonical = urlunsplit(("https",SHOP_STORES[market][0],parts.path,parts.query,""))
            owner = fold(SHOP_STORES[market][1])
            if not seller or re.sub(r"[^a-z0-9]", "", seller)==re.sub(r"[^a-z0-9]", "", owner):
                seller = owner
    return signature([canonical, seller, variant, r.get("condicion", "")])


def record(conn, raw, source, verified=False, timestamp=None):
    market, url, direct = listing(raw["url"])
    r = dict(raw, url=url, fuente=source)
    for field in MONEY:
        if r.get(field) is not None:
            r[field] = format(number(r[field]), "f")
    at = time.time() if timestamp is None else timestamp
    if r.get("observado"):
        when = datetime.fromisoformat(r["observado"].replace("Z", "+00:00"))
        if when.tzinfo is None or when.timestamp() > at + 5:
            raise ValueError("Se requiere una fecha de observación válida con zona horaria.")
        at = min(at, when.timestamp())
    key = offer_key(market,url,r)
    if market in SHOP_STORES:
        existing = conn.execute("SELECT id FROM store_variant031 WHERE identity=?", (key,)).fetchone()
        if existing:
            key = existing[0]
    r.update(id=key, tienda=market, ficha=direct, comprobada=bool(verified and direct))
    payload = json.dumps(r, ensure_ascii=False, sort_keys=True)
    # Replaying an undated external observation cannot make it fresh again.
    event = signature([r, at if verified else r.get("observado")])
    if not conn.execute("INSERT OR IGNORE INTO observation VALUES (?,?,?,?)", (key, event, at, payload)).rowcount:
        return key
    words = fold(" ".join(str(r.get(k, "")) for k in ("titulo", "marca", "modelo", "referencia", "variante", "caracteristicas", "url", "categoria")))
    conn.execute("""INSERT INTO offer VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                 words=excluded.words, at=excluded.at, payload=excluded.payload WHERE excluded.at >= offer.at
                 AND ((json_extract(offer.payload,'$.comprobada') = 0 AND json_extract(offer.payload,'$.observado') IS NULL) OR
                      json_extract(excluded.payload,'$.comprobada') = 1 OR
                      json_extract(excluded.payload,'$.observado') IS NOT NULL)""",
                 (key, market, words, at, payload))
    return key


def view(row, target=None):
    r = json.loads(row["payload"])
    at = row["at"]
    r["fecha"] = datetime.fromtimestamp(at, timezone.utc).isoformat()
    r["estado"] = "pendiente"
    # External observations remain reports, never local verification.
    # Ingestion time is not the time a provider saw the page.
    r["nivel_evidencia"] = ("local" if r.get("comprobada") else
        {"ficha_abierta":"ficha_externa_reportada","catalogo":"catalogo_externo","indice":"indice"}.get(r.get("tipo_evidencia"),"sin_clasificar"))
    r["vigencia_evidencia"] = ("reciente" if 0 <= time.time()-at < FRESH else "historica") if r.get("comprobada") or r.get("observado") else "fecha_fuente_desconocida"
    signals, exact, incompatible = classify(r, target or {})
    r["senales"] = signals
    if exact:
        r["referencia_exacta"] = True
    false_positive = incompatible or bool({"marca_distinta", "modelo_distinto"}.intersection(signals))
    r["coincidencia"] = "falso_positivo" if false_positive else "alternativa" if signals else "exacta" if exact else "pertinencia_por_evaluar"
    if r.get("stock") in OUT or false_positive:
        r["estado"] = "descartada"
    elif (r["comprobada"] and 0 <= time.time() - at < FRESH and r.get("stock") == "disponible"
          and r.get("precio") and number(r["precio"]) > 0 and r.get("moneda") and not r["senales"]):
        r["estado"] = "verificada"
    return r


def lookup(conn, target, markets, limit, offset=0):
    words = list(dict.fromkeys(w for q in queries(target) for w in fold(q).split()))[:40]
    substantive = [w for w in words if len(w) > 1 or not w.isascii()]
    words = substantive or words
    if not words:
        raise ValueError("Indica una descripción, una referencia o palabras clave.")
    score = " + ".join("(instr(words, ?) > 0)" for _ in words)
    placeholders = ",".join("?" for _ in markets)
    index_clause = ""
    index_values = []
    if min(map(len, words)) >= 3 and conn.execute("SELECT 1 FROM catalog_meta WHERE name='substring_index'").fetchone():
        index_clause = "AND rowid IN (SELECT rowid FROM offer_fts WHERE offer_fts MATCH ?)"
        index_values = [" OR ".join('"' + w.replace('"', '""') + '"' for w in words)]
    sql = f"""SELECT *, ({score}) AS relevance FROM offer WHERE market IN ({placeholders}) {index_clause}
              AND relevance > 0 ORDER BY relevance DESC, at DESC, id"""
    observations, excluded = [], []
    # Hide historical duplicate display keys without rewriting IDs/history.
    # Distinct sellers, conditions and explicit variants remain separate.
    seen_amazon = set()
    for row in conn.execute(sql,[*words,*markets,*index_values]):
        value = view(row,target)
        if value["estado"] == "descartada":
            if len(excluded)<8:
                excluded.append(value)
            continue
        if row["market"].startswith("amazon_"):
            key = offer_key(row["market"],value["url"],value)
            if key in seen_amazon:
                continue
            seen_amazon.add(key)
        if offset:
            offset -= 1
            continue
        observations.append(value)
        if len(observations)>limit:
            break
    return observations[:limit],len(observations)>limit,excluded


def plan(args, log=True):
    markets = list(dict.fromkeys(args.get("tiendas", list(MARKETS) + ["independiente"])))
    limit = args.get("limite", 8)
    offset = args.get("desplazamiento", 0)
    with database() as c:
        yields = dict(c.execute("SELECT market, SUM(hits)*1.0/count(*) FROM performance WHERE at>? GROUP BY market",
                                (time.time()-7*86400,)).fetchall())
        priority = sorted(markets, key=lambda m: -yields.get(m, 0))
        products = []
        for target in args["productos"]:
            found, more, excluded = lookup(c, target, markets, limit, offset)
            qs = queries(target)
            products.append({"producto": target, "consultas": qs, "observaciones": found, "hay_mas": more, "descartadas_muestra":excluded,
                             "ampliacion": sum(r["estado"] != "descartada" for r in found) < limit,
                             "rutas": {m: MARKETS[m].discovery(queries(target,m)[0]) for m in priority if m in MARKETS and market_relevant(target,m)}})
        if args.get("modo") == "descubrimiento":
            from discovery import directory
            for product in products:
                product["comercios_aprendidos"] = directory(c,product["producto"])
        if log:
            c.execute("INSERT INTO searches VALUES (?,?,?)", (time.time(), json.dumps(args, ensure_ascii=False),
                                                          sum(len(p["observaciones"]) for p in products)))
    return {"productos": products, "consultas_de_red": 0, "origen": "catalogo_local"}


def ingest(args):
    with database() as c:
        ids = [record(c, r, args["fuente"]) for r in args["fichas"]]
    return {"recibidas": len(ids), "publicaciones_distintas": len(set(ids)), "ids": list(dict.fromkeys(ids))}


def history(args):
    with database() as c:
        rows = c.execute("SELECT at,payload FROM observation WHERE id=? ORDER BY at DESC, rowid DESC LIMIT ?",
                         (args["id"], args.get("limite", 20))).fetchall()
    return {"observaciones": [view(r) for r in rows]}
