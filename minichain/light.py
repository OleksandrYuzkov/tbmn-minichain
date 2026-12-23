"""Легкий клієнт: зберігає лише заголовки і перевіряє включення транзакції доказом Меркла."""
from .block import BlockHeader, meets_target, work
from .merkle import verify_proof
from .node import http_json


class LightClient:
    def __init__(self):
        self.headers: list[BlockHeader] = []

    def load_headers(self, raw: list[dict]) -> None:
        """Перевіряє зв'язність і Proof of Work кожного заголовка, решту правил не знає."""
        headers = [BlockHeader(**h) for h in raw]
        for prev, cur in zip(headers, headers[1:]):
            if cur.prev_hash != prev.hash():
                raise ValueError(f"заголовок {cur.index} не посилається на {prev.index}")
            if not meets_target(cur.hash(), cur.difficulty):
                raise ValueError(f"заголовок {cur.index} без достатньої роботи")
        self.headers = headers

    def total_work(self) -> int:
        return sum(work(h.difficulty) for h in self.headers)

    def verify_tx(self, txid: str, block_index: int, proof: list) -> bool:
        if block_index >= len(self.headers):
            return False
        return verify_proof(txid, proof, self.headers[block_index].merkle_root)


def check_remote(node_url: str, txid: str) -> tuple[bool, dict]:
    lc = LightClient()
    lc.load_headers(http_json("GET", node_url + "/headers")["headers"])
    pr = http_json("GET", node_url + f"/proof/{txid}")
    return lc.verify_tx(txid, pr["block_index"], pr["proof"]), pr
