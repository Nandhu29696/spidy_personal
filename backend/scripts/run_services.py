"""Run SPIDY as three services on one machine (tracker W79; ADR 0047).

    python scripts/run_services.py [--host 127.0.0.1] [--port 8001]

Starts, each as its own process, with SPIDY_EVENT_BUS=kafka:

- api: `uvicorn app.main:app` with SPIDY_WORKER_MODE=off (no worker inside);
- worker: `python -m app.worker` (schedules, jobs, and the outbox relay to Kafka);
- notifications: `python -m app.services.notifications` (consumes Kafka, queues jobs).

They share the database and the settings in backend/.env. Kafka must already
be running at SPIDY_KAFKA_BOOTSTRAP (default localhost:9092); the script
checks before starting anything. Each line of output is prefixed with the
service's name. Ctrl+C stops all three; if one exits, the others are stopped.

This is for running locally. On a host, each service is its own process with
the same command (see SPIDY_DEPLOYMENT_GUIDE.md).
"""

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def _kafka_reachable(bootstrap: str) -> bool:
    for server in bootstrap.split(","):
        host, _, port = server.strip().rpartition(":")
        try:
            with socket.create_connection((host or "localhost", int(port or 9092)), timeout=3):
                return True
        except (OSError, ValueError):
            continue
    return False


def _pump(name: str, stream) -> None:
    for line in iter(stream.readline, ""):
        sys.stdout.write(f"[{name:<13}] {line}")
        sys.stdout.flush()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()

    from app.core.config import get_settings

    bootstrap = os.environ.get("SPIDY_KAFKA_BOOTSTRAP") or get_settings().kafka_bootstrap
    if not _kafka_reachable(bootstrap):
        print(f"Kafka is not reachable at {bootstrap}. Start it first (runapp.txt, 'Kafka'), "
              "or run the API alone with the default SPIDY_EVENT_BUS=outbox.", file=sys.stderr)
        return 2

    env = {**os.environ, "SPIDY_EVENT_BUS": "kafka", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    services = {
        "api": ([sys.executable, "-m", "uvicorn", "app.main:app", "--host", args.host, "--port", str(args.port)],
                {"SPIDY_WORKER_MODE": "off"}),
        "worker": ([sys.executable, "-m", "app.worker"], {}),
        "notifications": ([sys.executable, "-m", "app.services.notifications"], {}),
    }
    procs: dict[str, subprocess.Popen] = {}
    for name, (cmd, extra) in services.items():
        procs[name] = subprocess.Popen(cmd, cwd=BACKEND, env={**env, **extra}, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        threading.Thread(target=_pump, args=(name, procs[name].stdout), daemon=True).start()
    print(f"[run_services ] api on http://{args.host}:{args.port}, worker and notifications on Kafka {bootstrap}; "
          "Ctrl+C stops all three", flush=True)

    code = 0
    try:
        while True:
            exited = {n: p.returncode for n, p in procs.items() if p.poll() is not None}
            if exited:
                print(f"[run_services ] {', '.join(f'{n} exited ({c})' for n, c in exited.items())}; stopping the rest",
                      flush=True)
                code = 1
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs.values():
            if p.poll() is None:
                p.terminate()
        for p in procs.values():
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
