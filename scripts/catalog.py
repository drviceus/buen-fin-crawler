"""Private SQLite catalog. Caller-supplied evidence is always provisional."""
import hashlib
import json
import os
import re
import sqlite3
import time
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from landed_cost import number
from marketplaces import MARKETS, identity, listing

DATA = Path(__file__).resolve().parents[1] / ".buen-fin-local"
FRESH = 600
OUT = {"agotado", "vendido", "eliminado"}
MONEY = ("precio", "envio", "impuestos", "comision", "consolidacion")


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if not unicodedata.combining(c))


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
            yield conn
    finally:
        conn.close()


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
    key = signature([identity(url), fold(r.get("vendedor", "")), r.get("variante", ""), r.get("condicion", "")])
    r.update(id=key, tienda=market, ficha=direct, comprobada=bool(verified and direct))
    payload = json.dumps(r, ensure_ascii=False, sort_keys=True)
    # Replaying an undated external observation cannot make it fresh again.
    event = signature([r, at if verified else r.get("observado")])
    if not conn.execute("INSERT OR IGNORE INTO observation VALUES (?,?,?,?)", (key, event, at, payload)).rowcount:
        return key
    words = fold(" ".join(str(r.get(k, "")) for k in ("titulo", "marca", "modelo", "referencia", "variante", "caracteristicas", "url", "categoria")))
    conn.execute("""INSERT INTO offer VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                 words=excluded.words, at=excluded.at, payload=excluded.payload WHERE excluded.at >= offer.at""",
                 (key, market, words, at, payload))
    return key


def view(row, target=None):
    r = json.loads(row["payload"])
    at = row["at"]
    r["fecha"] = datetime.fromtimestamp(at, timezone.utc).isoformat()
    r["estado"] = "pendiente"
    title = fold(r.get("titulo", ""))
    r["senales"] = []
    if re.search(r"\b(replica|imitacion|knockoff|counterfeit)\b|コピー品", title):
        r["senales"].append("posible_imitacion")
    if re.search(r"\b(compatible with|compatible con|replacement for|repuesto para|funda para)\b|交換用", title):
        r["senales"].append("posible_accesorio")
    if target and target.get("modelo"):
        actual, wanted = r.get("modelo", ""), target["modelo"]
        compact = lambda s: re.sub(r"[\s-]", "", fold(s))
        if actual and compact(actual) != compact(wanted):
            variants = fold(actual).startswith(fold(wanted) + "_") or fold(actual).startswith(fold(wanted) + "-")
            r["senales"].append("variante_por_confirmar" if variants else "modelo_distinto")
        elif not actual:
            r["senales"].append("modelo_pendiente")
        else:
            r["referencia_exacta"] = True
    if target and target.get("marca") and fold(r.get("marca", "")) != fold(target["marca"]):
        r["senales"].append("marca_distinta" if r.get("marca") else "marca_pendiente")
    if target:
        evidence = fold(" ".join(str(r.get(k, "")) for k in ("titulo", "marca", "modelo", "referencia",
                                                             "variante", "caracteristicas", "categoria", "condicion", "url")))
        for field in ("descripcion", "referencia", "caracteristicas", "categoria"):
            if target.get(field) and not all(t in evidence for t in fold(target[field]).split()):
                r["senales"].append(field + "_pendiente")
    if r.get("stock") in OUT or {"marca_distinta", "modelo_distinto"}.intersection(r["senales"]):
        r["estado"] = "descartada"
    elif (r["comprobada"] and 0 <= time.time() - at < FRESH and r.get("stock") == "disponible"
          and r.get("precio") and number(r["precio"]) > 0 and r.get("moneda") and not r["senales"]):
        r["estado"] = "verificada"
    return r


def queries(target):
    base = " ".join(target[k] for k in ("marca", "modelo", "descripcion", "categoria", "caracteristicas", "referencia") if target.get(k))
    variants = [base, *target.get("alternativas", [])]
    if target.get("marca"):
        variants.extend(target.get(k) for k in ("modelo", "referencia", "descripcion"))
    return list(dict.fromkeys(x for x in variants if x))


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
              AND relevance > 0 ORDER BY relevance DESC, at DESC, id LIMIT ? OFFSET ?"""
    rows = conn.execute(sql, [*words, *markets, *index_values, limit + 1, offset]).fetchall()
    return [view(row, target) for row in rows[:limit]], len(rows) > limit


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
            found, more = lookup(c, target, markets, limit, offset)
            qs = queries(target)
            products.append({"producto": target, "consultas": qs, "observaciones": found, "hay_mas": more,
                             "ampliacion": sum(r["estado"] != "descartada" for r in found) < limit,
                             "rutas": {m: MARKETS[m].discovery(qs[0]) for m in priority if m in MARKETS}})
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
