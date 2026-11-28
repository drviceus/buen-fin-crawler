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
                                     "clientInfo":{"name":"buenfin-check","version":"0.3.4"}})
            proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
            proc.stdin.flush()
            names = [tool["name"] for tool in rpc("tools/list", {})["tools"]]
            if init["serverInfo"]["version"] != "0.3.4" or len(set(names)) != 10 or not {"planificar_busqueda", "incorporar_lote"} <= set(names):
                raise RuntimeError("La instancia no expone el contrato 0.3.4.")
            plan = call("planificar_busqueda", {"productos":[{"descripcion":"中古 着物"},{"descripcion":"XSTO"}],"limite":1,"modo":"descubrimiento","agregadores":True})
            if len(plan["productos"]) != 2 or "comercios_aprendidos" not in plan["productos"][0] or "fuentes_agregadas" not in plan["productos"][0]:
                raise RuntimeError("Respuesta de planificación incompleta.")
            print(json.dumps({"version":init["serverInfo"]["version"], "herramientas":names}, ensure_ascii=False))
            if args.comercial:
                wallet = {"marca":"AKEENi","modelo":"XSTO","categoria":"cartera"}
                seiko = {"marca":"Seiko","modelo":"SRPK87"}
                batch = call("buscar_lote", {"productos":[wallet],"tiendas":["akeeni"]})
                result = batch["productos"][0]
                if not any(o["coincidencia"]=="exacta" for o in result["observaciones"]):
                    raise SystemExit("La búsqueda real de XSTO no produjo una cartera exacta. " +
                                     str([r["resultado"] for r in batch["cobertura"]]))
                if any("phone mount" in o.get("titulo","").casefold() for o in result["observaciones"]):
                    raise SystemExit("Un accesorio apareció entre las carteras.")
                for target,url in ((wallet,"https://akeeni.com/product/xsto-wallet/"),
                                   (seiko,"https://seikomexico.com/products/srpk87")):
                    report = call("verificar_fichas", {"urls":[url],"producto":target})["cobertura"][0]
                    exact = [o for o in report["observaciones"] if o["estado"]=="verificada" and o["referencia_exacta"]]
                    print(json.dumps({"fuente":report.get("tienda"),"resultado":report.get("resultado"),
                          "consultas_http":report.get("consultas_http"),"exactas_verificadas":len(exact)},ensure_ascii=False))
                    if not exact:
                        raise SystemExit("La ficha comercial sigue pendiente.")
                    comparison = call("comparar_costos",{"ofertas":[{"id":exact[0]["id"]}],"producto":target})
                    print(json.dumps(comparison["ofertas"][0],ensure_ascii=False))
        finally:
            proc.stdin.close()


if __name__ == "__main__":
    main()
