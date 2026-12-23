"""Демонстрація мережі: три вузли, синхронізація, транзакції, штучне розгалуження і його розв'язання.
Перед запуском: python scripts/run_nodes.py --fresh (в іншому терміналі)."""
import os
import shutil
import subprocess
import sys
import time

N1, N2, N3 = (f"http://127.0.0.1:{p}" for p in (5001, 5002, 5003))
ENV = dict(os.environ, PYTHONPATH=os.getcwd(), PYTHONIOENCODING="utf-8")
SHORT = {N1: "n1", N2: "n2", N3: "n3"}


def cli(node, *args):
    cmd = ["python", "-m", "minichain.cli"] + (["--node", node] if node else []) + list(args)
    shown = "minichain" + (f" --node {SHORT[node]}" if node else "") + " " + " ".join(args)
    print(f"$ {shown}")
    out = subprocess.run(cmd, env=ENV, capture_output=True, text=True, encoding="utf-8")
    print((out.stdout + out.stderr).rstrip())
    return out.stdout


def part(name):
    print(f"\n# {name}")


def main(section):
    if section in ("sync", "all"):
        shutil.rmtree("wallets", ignore_errors=True)
        part("1. Стан трьох вузлів після старту")
        for n in (N1, N2, N3):
            cli(n, "status")
        part("2. Гаманці та майнінг на n1")
        cli(None, "wallet", "alice")
        cli(None, "wallet", "bob")
        cli(N1, "mine", "alice")
        time.sleep(1)
        part("3. Транзакція через n2 поширюється на n1 і n3")
        cli(N2, "send", "alice", "bob", "20", "--fee", "2")
        time.sleep(1)
        cli(N1, "mempool")
        cli(N3, "mempool")
        part("4. Блок, намайнений на n3, приймають усі")
        cli(N3, "mine", "bob")
        time.sleep(1)
        for n in (N1, N2, N3):
            cli(n, "status")
        cli(N1, "balance", "alice")
        cli(N2, "balance", "bob")
        cli(N3, "chain", "--full")
    if section in ("fork", "all"):
        part("5. Штучне розгалуження: n3 відключено від мережі")
        cli(N3, "network", "off")
        cli(N1, "send", "alice", "bob", "5", "--fee", "1")
        cli(N1, "mine", "alice")
        cli(N3, "mine", "bob")
        cli(N3, "mine", "bob")
        time.sleep(1)
        for n in (N1, N2, N3):
            cli(n, "status")
        part("6. n3 повертається в мережу: вузли обирають ланцюг з більшою роботою")
        cli(N3, "network", "on")
        time.sleep(3)
        for n in (N1, N2, N3):
            cli(n, "status")
        cli(N1, "mempool")
        part("7. Транзакцію з відкинутого блоку включено в наступний блок")
        cli(N2, "mine", "alice")
        time.sleep(1)
        cli(N1, "balance", "bob")
        for n in (N1, N2, N3):
            cli(n, "validate")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "all")
