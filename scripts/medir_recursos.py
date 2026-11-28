"""Sample a persistent stdio MCP child and optionally the existing tunnel PID."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def tunnel(pid):
    if not pid:
        return None
    p = subprocess.run(["/bin/ps","-p",str(pid),"-o","pid=,rss=,time=,comm="],capture_output=True,text=True)
    if p.returncode or not p.stdout.strip():
        raise RuntimeError("El sistema no permitió medir el PID del túnel.")
    n,rss,elapsed,comm = p.stdout.split(None,3)
    if Path(comm.strip()).name!="tunnel-client":
        raise ValueError("El PID indicado no es tunnel-client.")
    seconds = 0.
    for part in elapsed.split(":"):
        seconds = 60*seconds+float(part)
    return {"pid":int(n),"rss_mib":round(int(rss)/1024,2),"cpu_segundos":seconds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid-tunel",type=int)
    parser.add_argument("--reposo",type=int,choices=range(1,61),default=10)
    args = parser.parse_args()
    with subprocess.Popen([sys.executable,str(ROOT/"scripts/buenfin_mcp.py")],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
        def rpc(name,params):
            proc.stdin.write(json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/call",
                             "params":{"name":name,"arguments":params}})+"\n")
            proc.stdin.flush()
            r = json.loads(proc.stdout.readline())["result"]
            if r.get("isError"):
                raise RuntimeError(r["content"][0]["text"])
            return json.loads(r["content"][0]["text"])

        def snapshot():
            return time.monotonic(),rpc("metricas_buenfin",{})["proceso_mcp"],tunnel(args.pid_tunel)

        def phase(before,after):
            wall = after[0]-before[0]
            out = {"segundos":round(wall,3),"mcp_pico_mib":after[1]["memoria_pico_mib"],
                   "mcp_cpu_porcentaje":round(100*(after[1]["cpu_segundos"]-before[1]["cpu_segundos"])/wall,2)}
            if before[2] and after[2]:
                out.update(tunel_rss_mib=after[2]["rss_mib"],tunel_cpu_porcentaje=round(100*(
                           after[2]["cpu_segundos"]-before[2]["cpu_segundos"])/wall,2))
            return out

        try:
            before = snapshot()
            time.sleep(args.reposo)
            idle = snapshot()
            target = {"marca":"AKEENi","modelo":"XSTO","categoria":"cartera"}
            search = rpc("buscar_lote",{"productos":[target],"tiendas":["akeeni"],"limite":2})
            detail = rpc("verificar_fichas",{"urls":["https://akeeni.com/product/xsto-wallet/"],"producto":target})
            after = snapshot()
            print(json.dumps({"reposo":phase(before,idle),"busqueda":phase(idle,after),
                "consultas_http":sum((r.get("consultas_http") or 0) for r in search["cobertura"]+detail["cobertura"]),
                "resultados":[r["resultado"] for r in search["cobertura"]+detail["cobertura"]]},ensure_ascii=False))
        finally:
            proc.stdin.close()


if __name__=="__main__":
    main()
