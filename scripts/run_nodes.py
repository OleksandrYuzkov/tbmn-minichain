"""Запуск N вузлів окремими процесами на портах 5001, 5002, ... ; кожен знає всіх інших. Ctrl+C зупиняє всі."""
import argparse
import os
import subprocess
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=3)
    ap.add_argument("--base-port", type=int, default=5001)
    ap.add_argument("--difficulty", type=int, default=14)
    ap.add_argument("--fresh", action="store_true", help="видалити збережені ланцюги перед стартом")
    a = ap.parse_args()
    ports = [a.base_port + i for i in range(a.n)]
    if a.fresh:
        for p in ports:
            path = os.path.join("data", f"chain_{p}.json")
            if os.path.exists(path):
                os.remove(path)
    env = dict(os.environ, PYTHONPATH=os.getcwd(), PYTHONIOENCODING="utf-8")
    procs = []
    for p in ports:
        peers = ",".join(f"http://127.0.0.1:{q}" for q in ports if q != p)
        procs.append(subprocess.Popen([sys.executable, "-m", "minichain.node", "--port", str(p),
                                       "--peers", peers, "--difficulty", str(a.difficulty)], env=env))
    print(f"запущено {a.n} вузлів: " + ", ".join(f"http://127.0.0.1:{p}" for p in ports), flush=True)
    try:
        while all(pr.poll() is None for pr in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for pr in procs:
            pr.terminate()


if __name__ == "__main__":
    main()
