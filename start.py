"""One-command local setup and supervised service launcher."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
import venv

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
NPM = shutil.which("npm.cmd" if os.name == "nt" else "npm")
INBOX = ROOT / "task2-inbox-agent"
WEB = ROOT / "frontend"


def run(command, cwd):
    subprocess.run(command, cwd=cwd, check=True)


def fingerprint(files):
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def setup():
    if sys.version_info < (3,11) or not NPM or not shutil.which("node"):
        raise SystemExit("Install Python 3.11+ and Node 24 with npm.")
    if int(subprocess.check_output(["node","-p","process.versions.node.split('.')[0]"],text=True)) < 24:
        raise SystemExit("Install Node 24 or later for the inbox SQLite driver.")
    if not PYTHON.exists():
        venv.EnvBuilder(with_pip=True).create(VENV)
    stamps = VENV / "consultant-setup"
    stamps.mkdir(exist_ok=True)
    # Reinstall only when the dependency manifest changes.
    for folder, manifest, cmd, artifact in [
        (ROOT, "requirements.txt", [str(PYTHON),"-m","pip","install","-r","requirements.txt"],PYTHON),
        (INBOX, "package-lock.json", [NPM,"ci"],INBOX/"node_modules"),
        (WEB, "package-lock.json", [NPM,"ci"],WEB/"node_modules"),
    ]:
        stamp = stamps / folder.name
        value = fingerprint([folder/manifest])
        if not (artifact.exists() and stamp.exists() and stamp.read_text()==value):
            run(cmd,folder)
            stamp.write_text(value)
    for folder in [INBOX, WEB]:
        run([NPM,"run","build"],folder)


def python_service(module,port):
    return [str(PYTHON),"-m","uvicorn",module,"--host","127.0.0.1","--port",str(port)]


def wait_for_services(processes, ports):
    """Announce the dashboard only once its backing services answer health checks."""
    local = build_opener(ProxyHandler({}))
    pending = set(ports)
    deadline = time.monotonic() + 90
    while pending:
        if any(proc.poll() is not None for proc in processes):
            raise SystemExit("A service exited during startup. Check its output above.")
        if time.monotonic() > deadline:
            raise SystemExit(f"Services failed to start on ports {sorted(pending)}.")
        for port in list(pending):
            try:
                with local.open(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                    health = json.load(response)
                    if response.status == 200 and isinstance(health, dict) and health.get("status") == "ok":
                        pending.remove(port)
            except (URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
                pass
        if pending:
            time.sleep(0.2)


def serve():
    from dotenv import load_dotenv
    load_dotenv(ROOT/".env")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH","")
    env["DATA_DIR"] = str(Path(env.get("DATA_DIR",ROOT/"data")).resolve())
    # An offset lets an isolated verification checkout run beside a working desk.
    offset = int(env.get("CONSULTANT_PORT_OFFSET", "0"))
    desk_port = int(env.get("PORT", "5173"))
    ports = [8001 + offset, 8002 + offset, 8003 + offset, desk_port + offset]
    if min(ports) < 1 or max(ports) > 65535:
        raise SystemExit("CONSULTANT_PORT_OFFSET places a service outside the valid port range.")
    knowledge, inbox, meetings, desk = ports
    env["KNOWLEDGE_URL"] = f"http://127.0.0.1:{knowledge}"
    env.setdefault("KNOWLEDGE_PUBLIC_URL", env["KNOWLEDGE_URL"])
    env["INBOX_URL"] = f"http://127.0.0.1:{inbox}"
    env["MEETINGS_URL"] = f"http://127.0.0.1:{meetings}"
    processes = []
    commands = [
        (ROOT / "task1-knowledge-brain", python_service("main:app", knowledge)),
        (INBOX, ["node", "dist/server.js"]),
        (ROOT / "task3-meeting-to-scope", python_service("main:app", meetings)),
    ]
    for port in ports:
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1",port))
            except OSError:
                raise SystemExit(f"Port {port} is already in use.")
    try:
        for cwd, cmd in commands:
            processes.append(subprocess.Popen(cmd,cwd=cwd,env={**env,"PORT":str(inbox),"HOST":"127.0.0.1"}))
        # A bookmarked URL should never serve a dashboard with a half-started backend.
        wait_for_services(processes, (knowledge, inbox, meetings))
        gateway = [str(PYTHON), "-m", "uvicorn", "gateway:app", "--host",
                   env.get("CONSULTANT_BIND_HOST", "127.0.0.1"), "--port", str(desk)]
        processes.append(subprocess.Popen(gateway, cwd=ROOT, env=env))
        wait_for_services(processes, (desk,))
        print(f"Consultant desk: http://127.0.0.1:{desk}",flush=True)
        while True:
            for proc in processes:
                if proc.poll() is not None:
                    raise SystemExit(f"Service {proc.args} stopped ({proc.returncode}).")
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for proc in processes:
            if proc.poll() is None:
                if os.name == "nt":
                    # Also stop the Python child that the venv launcher spawns on Windows.
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    proc.terminate()
        for proc in processes:
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve",action="store_true",help="Start already-built services using repository venv.")
    parser.add_argument("--setup-only",action="store_true")
    args = parser.parse_args()
    if args.serve:
        serve()
    else:
        setup()
        if not args.setup_only:
            # Keep the console attached on Windows and propagate the supervisor's exit status.
            try:
                sys.exit(subprocess.call([str(PYTHON),str(ROOT/"start.py"),"--serve"]))
            except KeyboardInterrupt:
                pass

