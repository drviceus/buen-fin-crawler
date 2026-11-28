"""Exercise the actual stdio transport. --comercial reads two public storefronts."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comercial", action="store_true")
    args = parser.parse_args()
    cmd = [sys.executable, str(ROOT / "scripts/buenfin_mcp.py")]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        counter = 0

        def rpc(method, params):
            nonlocal counter
            counter += 1
            req = {"jsonrpc":"2.0","id":counter,"method":method,"params":params}
            proc.stdin.write(json.dumps(req)+"\n")
            proc.stdin.flush()
            reply = json.loads(proc.stdout.readline())
            if reply.get("id") != counter or "result" not in reply:
                raise RuntimeError("Respuesta MCP inválida.")
            return reply["result"]

        def call(name, arguments):
            result = rpc("tools/call", {"name":name,"arguments":arguments})
            if result.get("isError"):
                raise RuntimeError(result["content"][0]["text"])
            return json.loads(result["content"][0]["text"])

        try:
            init = rpc("initialize", {"protocolVersion":"2025-11-25","capabilities":{},
                                     "clientInfo":{"name":"buenfin-check","version":"0.3.1"}})
            proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
            proc.stdin.flush()
            names = [tool["name"] for tool in rpc("tools/list", {})["tools"]]
            if init["serverInfo"]["version"] != "0.3.1" or "planificar_busqueda" not in names:
                raise RuntimeError("La instancia no expone el contrato 0.3.1.")
            plan = call("planificar_busqueda", {"productos":[{"descripcion":"中古 着物"},{"descripcion":"XSTO"}],"limite":1})
            if len(plan["productos"]) != 2:
                raise RuntimeError("Respuesta de planificación incompleta.")
            print(json.dumps({"version":init["serverInfo"]["version"], "herramientas":names}, ensure_ascii=False))
            if args.comercial:
                call("buscar_lote", {"productos":[{"descripcion":"XSTO"}],"tiendas":["akeeni"]})
                urls = ["https://akeeni.com/product/xsto-wallet/", "https://seikomexico.com/products/srpk87"]
                checks = call("verificar_fichas", {"urls":urls})["cobertura"]
                print(json.dumps(checks,ensure_ascii=False,indent=2))
                if not all(any(r["estado"] == "verificada" for r in c["observaciones"]) for c in checks):
                    raise SystemExit("Prueba comercial incompleta. Revisa el resultado por fuente.")
        finally:
            proc.stdin.close()


if __name__ == "__main__":
    main()
