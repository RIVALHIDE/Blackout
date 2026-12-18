"""Manage the loopback-only Blackout Shield deployment on Linux."""

import argparse
import errno
import fcntl
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".blackout" / "local"
MANIFEST = STATE / "services.json"
ADDRESS = "127.0.0.1"
SERVICES = {"backend": (8000, "/api/benchmarks"), "frontend": (3000, "/")}


def owned_process(record):
    try:
        environment = Path(f"/proc/{record['pid']}/environ").read_bytes().split(b"\0")
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        return False
    return f"BLACKOUT_SERVICE_INSTANCE={record['token']}".encode() in environment


def service_url(name):
    port, path = SERVICES[name]
    return f"http://{ADDRESS}:{port}{path}"


def healthy(name):
    try:
        with urlopen(service_url(name), timeout=1) as response:
            return response.status == 200
    except (URLError, OSError):
        return False


def load():
    return json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}


def terminate(records):
    for record in reversed(list(records.values())):
        if owned_process(record):
            os.kill(record["pid"], signal.SIGTERM)
    deadline = monotonic() + 12
    while monotonic() < deadline and any(owned_process(record) for record in records.values()):
        sleep(0.2)


def check_port(name, port):
    with socket.socket() as listener:
        # Match the servers' socket reuse so a recent shutdown does not block startup.
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((ADDRESS, port))
            listener.listen()
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                raise RuntimeError(f"{name} cannot listen on port {port} because it is in use.") from exc
            raise RuntimeError(f"{name} cannot listen on port {port}. {exc.strerror or exc}") from exc


def start():
    records = load()
    if records and all(owned_process(record) and healthy(name) for name, record in records.items()) and len(records) == len(SERVICES):
        print("Blackout Shield is already running at http://127.0.0.1:3000")
        return
    terminate(records)
    for name, (port, _) in SERVICES.items():
        check_port(name, port)

    runtime = ROOT / ".blackout" / "runtime" / "bin" / "python"
    if not runtime.exists():
        runtime = ROOT / ".venv" / "bin" / "python"
    if not runtime.exists() or not (ROOT / "frontend" / ".next" / "BUILD_ID").exists():
        raise RuntimeError("Install backend dependencies and build the frontend before starting.")
    commands = {
        "backend": ([str(runtime), "-m", "uvicorn", "backend.main:app", "--host", ADDRESS, "--port", "8000"], ROOT),
        "frontend": (["node", "node_modules/next/dist/bin/next", "start", "--hostname", ADDRESS, "--port", "3000"], ROOT / "frontend"),
    }
    launched = {}
    try:
        for name, (command, cwd) in commands.items():
            token = secrets.token_hex(20)
            env = {
                **os.environ, "BLACKOUT_SERVICE_INSTANCE": token, "BLACKOUT_DATA_DIR": str(ROOT / ".blackout"),
                "NEXT_TELEMETRY_DISABLED": "1", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
            }
            with (STATE / f"{name}.log").open("a") as log:
                process = subprocess.Popen(command, cwd=cwd, env=env, start_new_session=True,
                                           stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            launched[name] = {"pid": process.pid, "token": token}
            deadline = monotonic() + 30
            while not healthy(name):
                if monotonic() >= deadline or process.poll() is not None:
                    raise RuntimeError(f"{name} failed to start. See {STATE / (name + '.log')}.")
                sleep(0.3)
        temporary = MANIFEST.with_suffix(".tmp")
        temporary.write_text(json.dumps(launched))
        temporary.replace(MANIFEST)
    except BaseException:
        terminate(launched)
        raise
    print("Blackout Shield is running at http://127.0.0.1:3000")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "status", "stop"))
    args = parser.parse_args()
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == "start":
            start()
        elif args.command == "stop":
            records = load()
            terminate(records)
            if any(owned_process(record) for record in records.values()):
                raise RuntimeError("A local service is still shutting down. Retry stop.")
            MANIFEST.unlink(missing_ok=True)
            print("Local Blackout Shield services stopped.")
        else:
            records = load()
            statuses = {name: name in records and owned_process(records[name]) and healthy(name) for name in SERVICES}
            for name, running in statuses.items():
                print(f"{name}: {'running' if running else 'stopped'} ({service_url(name)})")
            if not all(statuses.values()):
                sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as exc:
        sys.exit(str(exc))
