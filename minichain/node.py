"""Вузол мережі: ланцюг + мемпул + сусіди, REST API на стандартному http.server."""
import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .block import Block, mine, new_header
from .chain import BLOCK_REWARD, Blockchain, ChainError, Params
from .mempool import Mempool, TxRejected
from .merkle import merkle_proof
from .tx import Transaction, coinbase

EXPLORER = Path(__file__).with_name("explorer.html")


def http_json(method: str, url: str, body=None, timeout=5.0):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class Node:
    def __init__(self, port: int, data_dir: Path, params: Params | None = None, peers=()):
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        self.params = params or Params()
        self.path = Path(data_dir) / f"chain_{port}.json"
        self.chain = Blockchain.load(self.path, self.params)
        self.mempool = Mempool()
        self.peers: set[str] = set(peers)
        self.online = True
        self.lock = threading.RLock()
        self.log: list[str] = []

    def note(self, text: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] :{self.port} {text}"
        self.log.append(line)
        self.log = self.log[-200:]
        print(line, flush=True)

    def _send(self, path: str, body) -> None:
        if not self.online:
            return
        for peer in list(self.peers):
            threading.Thread(target=self._post_quiet, args=(peer + path, body), daemon=True).start()

    def _post_quiet(self, url, body):
        try:
            http_json("POST", url, body)
        except (urllib.error.URLError, OSError, ValueError):
            pass

    def submit_tx(self, tx: Transaction, from_peer=False) -> str:
        if from_peer and not self.online:
            raise TxRejected("вузол відключено від мережі")
        with self.lock:
            txid = self.mempool.add(tx, self.chain)
        self.note(f"транзакцію {txid[:12]} прийнято в мемпул ({tx.amount} від {tx.sender[:8]} до {tx.recipient[:8]})")
        self._send("/tx", {"tx": tx.to_dict(), "from_peer": True})
        return txid

    def mine_block(self, miner: str) -> Block:
        with self.lock:
            txs = self.mempool.select(self.params.max_block_txs)
            fees = sum(t.fee for t in txs)
            cb = coinbase(miner, BLOCK_REWARD + fees, self.chain.height + 1)
            all_txs = [cb] + txs
            header = new_header(self.chain.height + 1, self.chain.tip.hash, all_txs, self.chain.next_difficulty())
            prev_tip = self.chain.tip.hash
        start = time.perf_counter()
        header, tries = mine(header, should_stop=lambda: self.chain.tip.hash != prev_tip)
        block = Block(header, all_txs)
        with self.lock:
            if self.chain.tip.hash != prev_tip:
                raise ChainError("поки майнили, ланцюг змінився; блок застарів")
            self.chain.add_block(block)
            self.mempool.rebuild(self.chain)
            self.chain.save(self.path)
        self.note(f"намайнено блок #{header.index} {block.hash[:16]} за {time.perf_counter() - start:.2f} с, "
                  f"спроб {tries}, транзакцій {len(txs)}, складність {header.difficulty}")
        self._send("/block", {"block": block.to_dict(), "origin": self.url})
        return block

    def receive_block(self, data: dict, origin: str | None) -> str:
        if not self.online:
            return "вузол відключено від мережі"
        block = Block.from_dict(data)
        with self.lock:
            if any(b.hash == block.hash for b in self.chain.blocks):
                return "блок уже відомий"
            if block.header.prev_hash == self.chain.tip.hash:
                try:
                    self.chain.add_block(block)
                except ChainError as e:
                    self.note(f"блок від {origin} відхилено: {e}")
                    return f"відхилено: {e}"
                self.mempool.rebuild(self.chain)
                self.chain.save(self.path)
                self.note(f"прийнято блок #{block.header.index} {block.hash[:16]} від {origin}")
                result = "додано"
            else:
                result = None
        if result:
            self._send("/block", {"block": data, "origin": self.url})
            return result
        if origin:
            return self.sync_from(origin)
        return "блок не продовжує наш ланцюг"

    def resolve(self, blocks: list[Block], source: str) -> str:
        """Переходить на ланцюг кандидата, якщо він коректний і має більшу сумарну роботу."""
        try:
            candidate = Blockchain.validate_blocks(blocks, self.params)
        except ChainError as e:
            self.note(f"ланцюг від {source} відхилено: {e}")
            return f"ланцюг відхилено: {e}"
        with self.lock:
            ours, theirs = self.chain.total_work(), candidate.total_work()
            if theirs <= ours:
                return f"залишаємо свій ланцюг (робота {ours} >= {theirs})"
            fork = 0
            while (fork < len(self.chain.blocks) and fork < len(candidate.blocks)
                   and self.chain.blocks[fork].hash == candidate.blocks[fork].hash):
                fork += 1
            orphaned = [t for b in self.chain.blocks[fork:] for t in b.transactions]
            dropped = len(self.chain.blocks) - fork
            self.chain = candidate
            back = self.mempool.rebuild(self.chain, orphaned)
            self.chain.save(self.path)
        self.note(f"перехід на ланцюг {source}: робота {ours} -> {theirs}, висота {candidate.height}, "
                  f"відкинуто блоків {dropped}, повернуто в мемпул транзакцій {back}")
        self._send("/block", {"block": self.chain.tip.to_dict(), "origin": self.url})
        return f"перехід на ланцюг {source}: відкинуто {dropped} блоків, повернуто {back} транзакцій"

    def announce(self) -> None:
        """Розсилає сусідам свою вершину; ті, у кого менше роботи, підтягнуть наш ланцюг."""
        self._send("/block", {"block": self.chain.tip.to_dict(), "origin": self.url})

    def sync_from(self, peer: str) -> str:
        try:
            data = http_json("GET", peer + "/chain", timeout=10)
        except (urllib.error.URLError, OSError, ValueError) as e:
            return f"{peer} недоступний: {e}"
        return self.resolve([Block.from_dict(d) for d in data["chain"]], peer)

    def sync(self) -> list[str]:
        if not self.online:
            return ["вузол відключено від мережі"]
        return [f"{p}: {self.sync_from(p)}" for p in sorted(self.peers)]

    def status(self) -> dict:
        return {"url": self.url, "height": self.chain.height, "tip": self.chain.tip.hash,
                "work": self.chain.total_work(), "difficulty": self.chain.next_difficulty(),
                "mempool": len(self.mempool), "peers": sorted(self.peers), "online": self.online}

    def proof(self, txid: str) -> dict | None:
        block, idx = self.chain.find_tx(txid)
        if block is None:
            return None
        return {"block_index": block.header.index, "block_hash": block.hash, "tx_index": idx,
                "proof": merkle_proof([t.txid for t in block.transactions], idx)}


def make_handler(node: Node):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _reply(self, code: int, body, ctype="application/json"):
            raw = body.encode() if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            parts = [p for p in self.path.split("?")[0].split("/") if p]
            route = parts[0] if parts else ""
            if route == "":
                return self._reply(200, EXPLORER.read_text(encoding="utf-8"), "text/html")
            if route == "status":
                return self._reply(200, node.status())
            if route == "chain":
                return self._reply(200, {"chain": node.chain.to_list()})
            if route == "headers":
                return self._reply(200, {"headers": [b.to_dict()["header"] for b in node.chain.blocks]})
            if route == "mempool":
                return self._reply(200, {"txs": [t.to_dict() | {"txid": t.txid} for t in node.mempool.txs.values()]})
            if route == "balance" and len(parts) == 2:
                a = parts[1]
                return self._reply(200, {"address": a, "balance": node.chain.balance(a),
                                         "nonce": node.chain.state.nonce(a),
                                         "pending": len(node.mempool.pending_of(a))})
            if route == "validate":
                ok, msg = node.chain.validate()
                return self._reply(200, {"valid": ok, "message": msg})
            if route == "proof" and len(parts) == 2:
                pr = node.proof(parts[1])
                return self._reply(200 if pr else 404, pr or {"error": "транзакцію не знайдено"})
            if route == "peers":
                if len(parts) == 2 and parts[1] == "status":
                    out = []
                    for p in sorted(node.peers):
                        try:
                            out.append(http_json("GET", p + "/status", timeout=2))
                        except (urllib.error.URLError, OSError, ValueError):
                            out.append({"url": p, "error": "недоступний"})
                    return self._reply(200, {"peers": out})
                return self._reply(200, {"peers": sorted(node.peers)})
            if route == "log":
                return self._reply(200, {"log": node.log})
            return self._reply(404, {"error": "невідомий маршрут"})

        def do_POST(self):
            route = self.path.strip("/")
            body = self._body()
            try:
                if route == "tx":
                    txid = node.submit_tx(Transaction.from_dict(body["tx"]), body.get("from_peer", False))
                    return self._reply(200, {"accepted": True, "txid": txid})
                if route == "mine":
                    b = node.mine_block(body["miner"])
                    return self._reply(200, {"block": b.to_dict()})
                if route == "block":
                    return self._reply(200, {"result": node.receive_block(body["block"], body.get("origin"))})
                if route == "peers":
                    peer = body["peer"].rstrip("/")
                    if peer != node.url:
                        node.peers.add(peer)
                        if body.get("mutual", True):
                            node._post_quiet(peer + "/peers", {"peer": node.url, "mutual": False})
                    return self._reply(200, {"peers": sorted(node.peers)})
                if route == "sync":
                    return self._reply(200, {"result": node.sync()})
                if route == "network":
                    node.online = bool(body["online"])
                    node.note("вузол " + ("підключено до мережі" if node.online else "ВІДКЛЮЧЕНО від мережі"))
                    if node.online:
                        node.announce()
                    return self._reply(200, {"online": node.online})
            except TxRejected as e:
                node.note(f"транзакцію відхилено: {e}")
                return self._reply(400, {"accepted": False, "error": str(e)})
            except (ChainError, KeyError, TypeError, ValueError) as e:
                return self._reply(400, {"error": str(e)})
            return self._reply(404, {"error": "невідомий маршрут"})

    return Handler


def main():
    ap = argparse.ArgumentParser(description="Вузол minichain")
    ap.add_argument("--port", type=int, default=5001)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--peers", default="", help="адреси сусідів через кому")
    ap.add_argument("--data", default="data")
    ap.add_argument("--difficulty", type=int, default=12)
    ap.add_argument("--public-url", default=None)
    a = ap.parse_args()
    peers = [p.strip().rstrip("/") for p in a.peers.split(",") if p.strip()]
    node = Node(a.port, Path(a.data), Params(difficulty=a.difficulty), peers)
    if a.public_url:
        node.url = a.public_url
    node.note(f"старт, висота {node.chain.height}, сусіди: {', '.join(peers) or 'немає'}")
    ThreadingHTTPServer((a.host, a.port), make_handler(node)).serve_forever()


if __name__ == "__main__":
    main()
