"""Generate a per-user launchd job or run the existing secure tunnel profile."""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys

LABEL = "local.buenfin.tunnel"
SERVICE = "BuenFin.Tunnel"
ACCOUNT = "buenfin"


def plist(binary, profile):
    return {"Label": LABEL,
            "ProgramArguments": [str(Path(sys.executable).absolute()), str(Path(__file__).resolve()), "run",
                                 "--bin", str(binary), "--profile-file", str(profile)],
            "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 60,
            "ProcessType": "Background", "Umask": 0o077}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["render", "run"])
    p.add_argument("--bin", type=Path, default=Path("/opt/homebrew/bin/tunnel-client"))
    p.add_argument("--profile-file", type=Path, required=True)
    args = p.parse_args()
    binary = args.bin.expanduser().absolute()
    profile = args.profile_file.expanduser().absolute()
    if not binary.is_file() or not os.access(binary, os.X_OK) or not profile.is_file():
        p.error("Indica el ejecutable y el archivo de perfil existentes.")
    if args.action == "render":
        sys.stdout.buffer.write(plistlib.dumps(plist(binary, profile)))
        return
    env = {k: os.environ[k] for k in ("HOME", "PATH", "USER", "LANG", "TMPDIR") if k in os.environ}
    result = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"],
                            capture_output=True, text=True, timeout=10)
    if result.returncode or not result.stdout.strip():
        sys.exit("El llavero de inicio de sesión debe permitir leer la credencial BuenFin.Tunnel.")
    env["CONTROL_PLANE_API_KEY"] = result.stdout.strip()
    os.execve(str(binary), [str(binary), "run", "--profile-file", str(profile)], env)


if __name__ == "__main__":
    main()

