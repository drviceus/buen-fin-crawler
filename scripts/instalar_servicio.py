"""Preflight, activate and check the BuenFin per-user launchd service."""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
from urllib.error import URLError

from login_tunnel import ACCOUNT, LABEL, SERVICE, plist

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".buen-fin-local"
HEALTH = LOCAL / "tunnel-health.url"


def loopback_port(url):
    p = urlsplit(url)
    if (p.scheme!="http" or p.hostname not in {"localhost","127.0.0.1","::1"}
            or not p.port or p.username or p.password):
        raise ValueError("La URL de salud debe ser HTTP local con puerto.")
    return p.port


def old_running(url):
    loopback_port(url)
    try:
        with build_opener(ProxyHandler({})).open(url.rstrip("/")+"/healthz",timeout=2):
            return True
    except URLError as exc:
        if isinstance(exc.reason,ConnectionRefusedError):
            return False
        raise RuntimeError("No se pudo determinar el estado del proceso anterior.") from None


def ready(binary, path):
    if not path.is_file():
        return False
    port = loopback_port(path.read_text().strip())
    result = subprocess.run([str(binary),"health","--port",str(port),"--require-control-plane-poll"],
                            capture_output=True,timeout=8)
    return result.returncode==0


def prepare(binary,profile):
    if not profile.is_file() or not binary.is_file() or not os.access(binary,os.X_OK):
        raise ValueError("Falta el perfil YAML del túnel o su ejecutable.")
    LOCAL.mkdir(mode=0o700,exist_ok=True)
    value = plist(binary,profile)
    value["WorkingDirectory"] = str(ROOT)
    value["StandardOutPath"] = str(LOCAL / "tunnel.log")
    value["StandardErrorPath"] = str(LOCAL / "tunnel.log")
    value["ProgramArguments"].extend(["--health-file",str(HEALTH)])
    encoded = plistlib.dumps(value)
    subprocess.run(["/usr/bin/plutil","-lint","-"],input=encoded,check=True,stdout=subprocess.DEVNULL)
    return encoded


def activate(encoded, binary, previous_url):
    dest = Path.home()/"Library/LaunchAgents"/(LABEL+".plist")
    gui = "gui/"+str(os.getuid())
    service = gui+"/"+LABEL
    if subprocess.run(["launchctl","print",service],capture_output=True).returncode==0:
        if ready(binary,HEALTH):
            print("El agente ya está activo y conectado.")
            return
        raise RuntimeError("El agente existente necesita diagnóstico.")
    if old_running(previous_url):
        raise RuntimeError("El túnel anterior sigue activo. Termina la sesión anterior antes del relevo.")
    # Authenticate to the login Keychain before changing the supervisor.
    check = subprocess.run(["/usr/bin/security","find-generic-password","-s",SERVICE,"-a",ACCOUNT,"-w"],
                           capture_output=True,timeout=10)
    if check.returncode or not check.stdout.strip():
        raise RuntimeError("Falta acceso a BuenFin.Tunnel en el llavero de inicio de sesión.")
    del check
    dest.parent.mkdir(exist_ok=True)
    if dest.exists() and dest.read_bytes()!=encoded:
        raise RuntimeError("Hay otra definición de launchd con ese nombre.")
    created = not dest.exists()
    if created:
        with os.fdopen(os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
            f.write(encoded)
    HEALTH.unlink(missing_ok=True)
    bootstrapped = False
    try:
        subprocess.run(["launchctl","bootstrap",gui,str(dest)],check=True,capture_output=True)
        bootstrapped = True
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if ready(binary,HEALTH):
                print("launchd activo. El túnel confirmó una consulta al plano de control.")
                return
            time.sleep(1)
        raise RuntimeError("El túnel no confirmó disponibilidad.")
    except BaseException:
        if bootstrapped:
            subprocess.run(["launchctl","bootout",service],check=True,capture_output=True)
        if created:
            dest.unlink()
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("accion",choices=("preparar","activar","estado"))
    p.add_argument("--profile-file",type=Path)
    p.add_argument("--bin",type=Path,default=Path("/opt/homebrew/bin/tunnel-client"))
    p.add_argument("--url-anterior",help="URL base de salud del túnel manual actual.")
    a = p.parse_args()
    if a.accion=="estado":
        label = "gui/"+str(os.getuid())+"/"+LABEL
        if subprocess.run(["launchctl","print",label],capture_output=True).returncode or not ready(a.bin,HEALTH):
            sys.exit("El túnel gestionado por launchd aún no confirma disponibilidad.")
        print("Túnel disponible.")
        return
    if not a.profile_file:
        p.error("Indica --profile-file.")
    encoded = prepare(a.bin.absolute(),a.profile_file.expanduser().resolve())
    if a.accion=="preparar":
        available = subprocess.run(["/usr/bin/security","find-generic-password","-s",SERVICE,"-a",ACCOUNT],
                                   capture_output=True).returncode==0
        print("Plist válido. Credencial presente:" ,available)
        return
    if not a.url_anterior:
        p.error("Indica --url-anterior con el puerto del túnel manual.")
    activate(encoded,a.bin,a.url_anterior)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError,ValueError,subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
