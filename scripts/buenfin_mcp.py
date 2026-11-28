"""BuenFin MCP bridge (stdio, Python 3.9+).
The tunnel authenticates the caller. Never expose this server through an
unauthenticated public transport. The catalog and price history are private to this Mac.
"""
import datetime
import json
import os
from pathlib import Path
import platform
import re
import signal
import subprocess
import sys
import tempfile
import uuid
from store_guard import StoreGuard
import commerce_tools
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / "bin" / "python3"
CRAWLER = ROOT / "scripts" / "crawler.py"
VERSION = "0.3.3"
PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28")
TOOLS = [
    {"name": "estado_buenfin", "description": "Comprueba que el puente BuenFin se ejecuta localmente. No consulta tiendas.", "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}, "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "buscar_productos", "description": "Busca un modelo comercial en Amazon México mediante el crawler local. Devuelve candidatos, fichas descartadas o pendientes y cobertura; no compra ni confirma impuestos. Una referencia por llamada. Los filtros son textos literales, no expresiones regulares.", "inputSchema": {"type": "object", "properties": {
        "marca": {"type": "string", "minLength": 1, "maxLength": 80},
        "modelo": {"type": "string", "minLength": 1, "maxLength": 100},
        "paginas": {"type": "integer", "minimum": 1, "maximum": 2, "default": 1},
        "incluir": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 80}, "maxItems": 12, "description": "Al menos uno de estos textos debe aparecer en el título, si se indican."},
        "excluir": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 80}, "maxItems": 24, "description": "Descartar títulos que contengan cualquiera de estos textos."}
    }, "required": ["marca", "modelo"], "additionalProperties": False}, "annotations": {"readOnlyHint": True, "openWorldHint": True}}
]

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def safe_text(value, limit):
    if not isinstance(value, str):
        raise ValueError("Se requiere texto.")
    value = value.strip()
    if not value or len(value) > limit or value.startswith("-") or any(ord(c) < 32 for c in value):
        raise ValueError("Texto vacío, demasiado largo o inválido.")
    return value

def terms(values, limit):
    if not isinstance(values, list) or len(values) > limit:
        raise ValueError("Lista de filtros inválida.")
    return [safe_text(x, 80) for x in values]

def arguments(a):
    if not isinstance(a, dict) or set(a) - {"marca", "modelo", "paginas", "incluir", "excluir"}:
        raise ValueError("Parámetros no autorizados.")
    marca, modelo = safe_text(a.get("marca"), 80), safe_text(a.get("modelo"), 100)
    pages = a.get("paginas", 1)
    if type(pages) is not int or not 1 <= pages <= 2:
        raise ValueError("paginas debe ser 1 o 2.")
    include, exclude = terms(a.get("incluir", []), 12), terms(a.get("excluir", []), 24)
    return marca, modelo, pages, include, exclude

def child_environment():
    # Explicit allowlist: never forward tunnel credentials or API keys.
    keys = ("HOME", "USER", "LOGNAME", "PATH", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "PLAYWRIGHT_BROWSERS_PATH", "SSL_CERT_FILE", "SSL_CERT_DIR")
    return {k: os.environ[k] for k in keys if k in os.environ}

def summary(r):
    fields = ("store", "url", "title", "brand", "seller", "price", "currency", "shipping", "total_before_unconfirmed_taxes", "stock", "condition", "flags", "checked_at", "match", "source", "cache_age_seconds")
    return {k: r.get(k) for k in fields}

def search(a, include_cards=False, max_details=5, seed_urls=None):
    marca, modelo, pages, include, exclude = arguments(a)
    if not PYTHON.is_file() or not CRAWLER.is_file():
        raise RuntimeError("No se encontró el crawler o su entorno .venv.")
    receipt = str(uuid.uuid4())
    with tempfile.TemporaryDirectory(prefix="buenfin-mcp-") as tmp:
        output = Path(tmp) / "result.json"
        cmd = [str(PYTHON), str(CRAWLER), "--brand", marca, "--models", modelo,
               "--stores", "amazon", "--pages", str(0 if seed_urls else pages), "--max-details", str(max_details),
               "--timeout", "8", "--delay", "1.5", "--output", str(output)]
        if seed_urls:
            seed = Path(tmp) / "seeds.json"
            seed.write_text(json.dumps([{"store":"amazon","model":modelo,"url":url} for url in seed_urls]), encoding="utf-8")
            cmd.extend(["--seed-file",str(seed)])
        if include:
            cmd.extend(["--title-include", "|".join(re.escape(x) for x in include)])
        if exclude:
            cmd.extend(["--title-exclude", "|".join(re.escape(x) for x in exclude)])
        # No shell, no user-controlled paths, no inherited API credentials.
        with subprocess.Popen(cmd, cwd=str(ROOT), env=child_environment(),
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, start_new_session=True) as proc:
            try:
                status = proc.wait(timeout=85)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                raise RuntimeError("Tiempo máximo de 85 s. Búsqueda incompleta; prueba una página.")
        if status != 0 or not output.is_file():
            raise RuntimeError("El crawler no completó la búsqueda (código %s)." % status)
        report = json.loads(output.read_text(encoding="utf-8"))
    candidates = report["candidates"]
    urls = {r["url"] for r in candidates}
    return {**({"tarjetas":report.get("discovered",[])} if include_cards else {}), "receipt": receipt, "execution": "local", "platform": platform.system(),
            "architecture": platform.machine(), "checked_at": report.get("checked_at"),
            "marca": marca, "modelo": modelo, "coverage": report["coverage"],
            "guard": report.get("guard"),
            "paid_api_calls": report["paid_api_calls"],
            "candidates": [summary(r) for r in candidates],
            "other_details": [summary(r) for r in report["results"] if r["url"] not in urls],
            "discovered_count": len(report.get("discovered", [])),
            "audit": report["audit"],
            "limitations": ["Cobertura limitada a Amazon México y al presupuesto de fichas de esta llamada.",
                            "Coincidencias por modelo pueden incluir accesorios; verificar identidad y filtros.",
                            "source=cache identifica una observación anterior; no implica disponibilidad actual.",
                            "Impuestos, vendedor, condición y envío desconocidos no deben darse por confirmados."]}

def result(value, is_error=False):
    return {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, allow_nan=False)}], "isError": is_error}

def dispatch(method, p):
    if method == "initialize":
        requested = p.get("protocolVersion")
        return {"protocolVersion": requested if requested in PROTOCOLS else "2025-11-25",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "buenfin-mac", "version": VERSION}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS + commerce_tools.definitions()}
    if method == "tools/call":
        try:
            name, a = p.get("name"), p.get("arguments", {})
            if name == "estado_buenfin" and a == {}:
                return result({"receipt": str(uuid.uuid4()), "execution": "local",
                               "platform": platform.system(), "architecture": platform.machine(),
                               "checked_at": now(), "crawler_installed": CRAWLER.is_file() and PYTHON.is_file(),
                               "version": VERSION, "paid_api_calls": 0, "guard": StoreGuard().status()})
            if name in commerce_tools.REGISTRY:
                return result(commerce_tools.call(name, a))
            if name == "buscar_productos":
                return result(search(a))
            return result({"error": "Herramienta o argumentos no autorizados."}, True)
        except (ValueError, RuntimeError, OSError, KeyError, sqlite3.Error) as exc:
            return result({"error": str(exc), "coverage": "incomplete"}, True)
    raise LookupError("Method not found")

def main():
    # JSON-RPC newline framing. stdout is reserved for protocol messages.
    for line in sys.stdin:
        req = None
        try:
            req = json.loads(line)
            if not isinstance(req, dict) or req.get("jsonrpc") != "2.0":
                raise ValueError("Invalid request")
            if "id" not in req:
                continue
            payload = dispatch(req.get("method"), req.get("params") or {})
            reply = {"jsonrpc": "2.0", "id": req["id"], "result": payload}
        except LookupError:
            reply = {"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32601, "message": "Method not found"}}
        except Exception:
            reply = {"jsonrpc": "2.0", "id": req.get("id") if isinstance(req, dict) else None,
                     "error": {"code": -32603, "message": "Invalid request or internal error"}}
        print(json.dumps(reply, ensure_ascii=False, allow_nan=False), flush=True)

if __name__ == "__main__":
    if PYTHON.is_file() and Path(sys.prefix) != PYTHON.parent.parent:
        os.execve(str(PYTHON), [str(PYTHON), str(Path(__file__).resolve())], child_environment())
    main()
