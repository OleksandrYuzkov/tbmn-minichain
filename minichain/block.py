"""Заголовок блоку, блок і Proof of Work."""
import time
from dataclasses import asdict, dataclass, field

from .crypto import canonical, sha256
from .merkle import merkle_root
from .tx import Transaction


@dataclass
class BlockHeader:
    index: int
    timestamp: float
    prev_hash: str
    merkle_root: str
    difficulty: int
    nonce: int = 0

    def hash(self) -> str:
        return sha256(canonical(asdict(self)))


def meets_target(block_hash: str, difficulty: int) -> bool:
    """Складність = кількість нульових бітів на початку хешу (4 біти = один шістнадцятковий нуль)."""
    return int(block_hash, 16) < 1 << (256 - difficulty)


def work(difficulty: int) -> int:
    """Очікувана кількість спроб для знаходження блоку."""
    return 1 << difficulty


@dataclass
class Block:
    header: BlockHeader
    transactions: list[Transaction] = field(default_factory=list)

    @property
    def hash(self) -> str:
        return self.header.hash()

    def compute_merkle(self) -> str:
        return merkle_root([tx.txid for tx in self.transactions])

    def to_dict(self) -> dict:
        return {"header": asdict(self.header), "hash": self.hash,
                "transactions": [tx.to_dict() for tx in self.transactions]}

    @classmethod
    def from_dict(cls, d: dict) -> "Block":
        return cls(BlockHeader(**d["header"]), [Transaction.from_dict(t) for t in d["transactions"]])


def mine(header: BlockHeader, should_stop=None) -> tuple[BlockHeader, int]:
    """Підбирає nonce, поки хеш не стане меншим за ціль. Повертає заголовок і кількість спроб."""
    target = 1 << (256 - header.difficulty)
    tries = 0
    while True:
        tries += 1
        if int(header.hash(), 16) < target:
            return header, tries
        header.nonce += 1
        if should_stop and tries % 5000 == 0 and should_stop():
            return header, tries


def new_header(index: int, prev_hash: str, txs: list[Transaction], difficulty: int) -> BlockHeader:
    return BlockHeader(index, round(time.time(), 3), prev_hash, merkle_root([t.txid for t in txs]), difficulty)
