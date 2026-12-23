"""Консольне керування вузлом: гаманці, транзакції, майнінг, ланцюг, баланс, перевірка, сусіди, синхронізація."""
import argparse
import json
import sys
import urllib.error
from pathlib import Path

from .crypto import Wallet
from .node import http_json
from .tx import make_tx

WALLETS = Path("wallets")


def load_wallet(name: str) -> Wallet:
    path = WALLETS / f"{name}.json"
    if not path.exists():
        sys.exit(f"гаманець {name} не знайдено, створіть: python -m minichain.cli wallet {name}")
    return Wallet.from_hex(json.loads(path.read_text())["private"])


def resolve_addr(value: str) -> str:
    path = WALLETS / f"{value}.json"
    return json.loads(path.read_text())["address"] if path.exists() else value


def call(method, url, body=None):
    try:
        return http_json(method, url, body, timeout=120)
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())
    except urllib.error.URLError as e:
        sys.exit(f"вузол {url} недоступний: {e.reason}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="minichain", description="Керування вузлом minichain")
    ap.add_argument("--node", default="http://127.0.0.1:5001")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("wallet", help="створити гаманець").add_argument("name")
    s = sub.add_parser("send", help="надіслати транзакцію")
    s.add_argument("sender")
    s.add_argument("recipient")
    s.add_argument("amount", type=int)
    s.add_argument("--fee", type=int, default=1)
    s.add_argument("--nonce", type=int, default=None)
    sub.add_parser("mine", help="намайнити блок").add_argument("miner")
    c = sub.add_parser("chain", help="показати ланцюг")
    c.add_argument("--full", action="store_true")
    sub.add_parser("balance", help="баланс адреси").add_argument("who")
    sub.add_parser("validate", help="перевірити ланцюг")
    sub.add_parser("peer", help="додати сусіда").add_argument("url")
    sub.add_parser("sync", help="синхронізуватися з мережею")
    sub.add_parser("status", help="стан вузла")
    sub.add_parser("mempool", help="черга транзакцій")
    n = sub.add_parser("network", help="підключити або відключити вузол від мережі")
    n.add_argument("state", choices=["on", "off"])
    a = ap.parse_args(argv)
    node = a.node.rstrip("/")

    if a.cmd == "wallet":
        WALLETS.mkdir(exist_ok=True)
        path = WALLETS / f"{a.name}.json"
        if path.exists():
            sys.exit(f"гаманець {a.name} уже існує")
        w = Wallet()
        path.write_text(json.dumps({"private": w.private_hex, "public": w.public_hex, "address": w.address}))
        print(f"гаманець {a.name}: адреса {w.address}")
    elif a.cmd == "send":
        w = load_wallet(a.sender)
        nonce = a.nonce
        if nonce is None:
            info = call("GET", f"{node}/balance/{w.address}")
            nonce = info["nonce"] + info["pending"] + 1
        tx = make_tx(w, resolve_addr(a.recipient), a.amount, a.fee, nonce)
        r = call("POST", f"{node}/tx", {"tx": tx.to_dict()})
        print(f"прийнято, txid {r['txid']}" if r.get("accepted") else f"ВІДХИЛЕНО: {r.get('error')}")
    elif a.cmd == "mine":
        r = call("POST", f"{node}/mine", {"miner": resolve_addr(a.miner)})
        if "block" not in r:
            sys.exit(f"помилка: {r.get('error')}")
        h = r["block"]["header"]
        print(f"блок #{h['index']} {r['block']['hash'][:24]}... nonce {h['nonce']}, "
              f"складність {h['difficulty']}, транзакцій {len(r['block']['transactions']) - 1}")
    elif a.cmd == "chain":
        for b in call("GET", f"{node}/chain")["chain"]:
            h = b["header"]
            print(f"#{h['index']:<3} {b['hash'][:20]}  prev {h['prev_hash'][:12]}  diff {h['difficulty']:<2} "
                  f"nonce {h['nonce']:<8} txs {len(b['transactions'])}")
            if a.full:
                for t in b["transactions"]:
                    print(f"      {t['sender'][:10]} -> {t['recipient'][:10]}  {t['amount']} (fee {t['fee']}, nonce {t['nonce']})")
    elif a.cmd == "balance":
        r = call("GET", f"{node}/balance/{resolve_addr(a.who)}")
        print(f"{a.who}: баланс {r['balance']}, nonce {r['nonce']}, у черзі {r['pending']}")
    elif a.cmd == "validate":
        r = call("GET", f"{node}/validate")
        print(("OK: " if r["valid"] else "ПОМИЛКА: ") + r["message"])
    elif a.cmd == "peer":
        print("сусіди:", ", ".join(call("POST", f"{node}/peers", {"peer": a.url})["peers"]))
    elif a.cmd == "sync":
        for line in call("POST", f"{node}/sync")["result"]:
            print(line)
    elif a.cmd == "status":
        s = call("GET", f"{node}/status")
        print(f"{s['url']}: висота {s['height']}, tip {s['tip'][:16]}, робота {s['work']}, "
              f"мемпул {s['mempool']}, мережа {'on' if s['online'] else 'OFF'}, сусіди {len(s['peers'])}")
    elif a.cmd == "mempool":
        for t in call("GET", f"{node}/mempool")["txs"]:
            print(f"{t['txid'][:12]} {t['sender'][:10]} -> {t['recipient'][:10]} {t['amount']} fee {t['fee']} nonce {t['nonce']}")
    elif a.cmd == "network":
        r = call("POST", f"{node}/network", {"online": a.state == "on"})
        print("мережа:", "on" if r["online"] else "off")


if __name__ == "__main__":
    main()
