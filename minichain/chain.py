"""Ланцюг блоків: генезис, стан рахунків, повна перевірка, коригування складності, файл."""
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from .block import Block, BlockHeader, meets_target, work
from .merkle import merkle_root
from .tx import Transaction

GENESIS_TIME = 1767225600.0
GENESIS_DIFFICULTY = 12
BLOCK_REWARD = 50
MAX_FUTURE_DRIFT = 7200


class ChainError(Exception):
    """Порушення правил ланцюга з поясненням, яке саме."""


@dataclass
class Params:
    """Параметри консенсусу; однакові для всіх вузлів мережі."""
    difficulty: int = GENESIS_DIFFICULTY
    retarget_every: int = 10
    target_block_time: float = 10.0
    max_step: int = 2
    min_difficulty: int = 4
    max_block_txs: int = 50


@dataclass
class State:
    balances: dict = field(default_factory=dict)
    nonces: dict = field(default_factory=dict)

    def copy(self) -> "State":
        return State(dict(self.balances), dict(self.nonces))

    def balance(self, addr: str) -> int:
        return self.balances.get(addr, 0)

    def nonce(self, addr: str) -> int:
        return self.nonces.get(addr, 0)


def genesis_block(params: Params) -> Block:
    """Однаковий у всіх вузлів: фіксований час, без транзакцій, без майнінгу."""
    header = BlockHeader(0, GENESIS_TIME, "0" * 64, merkle_root([]), params.difficulty, 0)
    return Block(header, [])


def apply_tx(state: State, tx: Transaction) -> None:
    """Застосовує звичайну транзакцію до стану або кидає ChainError."""
    if not tx.signature_ok():
        raise ChainError(f"невірний підпис транзакції {tx.txid[:12]}")
    if tx.amount <= 0 or tx.fee < 0:
        raise ChainError(f"неприпустима сума або комісія у {tx.txid[:12]}")
    expected = state.nonce(tx.sender) + 1
    if tx.nonce != expected:
        raise ChainError(f"nonce {tx.nonce} замість {expected} у {tx.txid[:12]}")
    cost = tx.amount + tx.fee
    if state.balance(tx.sender) < cost:
        raise ChainError(f"відправник {tx.sender[:10]} витрачає {cost}, а має {state.balance(tx.sender)}")
    state.balances[tx.sender] = state.balance(tx.sender) - cost
    state.balances[tx.recipient] = state.balance(tx.recipient) + tx.amount
    state.nonces[tx.sender] = tx.nonce


class Blockchain:
    def __init__(self, params: Params | None = None):
        self.params = params or Params()
        self.blocks: list[Block] = [genesis_block(self.params)]
        self.state = State()
        self.txids: set[str] = set()

    @property
    def tip(self) -> Block:
        return self.blocks[-1]

    @property
    def height(self) -> int:
        return len(self.blocks) - 1

    def total_work(self) -> int:
        return sum(work(b.header.difficulty) for b in self.blocks)

    def next_difficulty(self, blocks: list[Block] | None = None) -> int:
        """Кожні K блоків порівнює фактичний час із запланованим і зсуває складність."""
        blocks = blocks if blocks is not None else self.blocks
        last = blocks[-1].header
        k = self.params.retarget_every
        n = len(blocks)
        if n < k + 1 or (n - 1) % k != 0:
            return last.difficulty
        actual = max(last.timestamp - blocks[-k].header.timestamp, 0.001)
        expected = (k - 1) * self.params.target_block_time
        step = 0
        ratio = expected / actual
        while ratio >= 2 and step < self.params.max_step:
            step += 1
            ratio /= 2
        while ratio <= 0.5 and step > -self.params.max_step:
            step -= 1
            ratio *= 2
        return max(self.params.min_difficulty, last.difficulty + step)

    def balance(self, addr: str) -> int:
        return self.state.balance(addr)

    def validate_block(self, block: Block, prev: list[Block], state: State, check_time=True) -> State:
        """Перевіряє блок відносно попередніх блоків і стану; повертає новий стан."""
        h = block.header
        parent = prev[-1]
        if h.index != parent.header.index + 1:
            raise ChainError(f"блок {h.index}: очікувався номер {parent.header.index + 1}")
        if h.prev_hash != parent.hash:
            raise ChainError(f"блок {h.index}: prev_hash не збігається з хешем блоку {parent.header.index}")
        if h.difficulty != self.next_difficulty(prev):
            raise ChainError(f"блок {h.index}: складність {h.difficulty} замість {self.next_difficulty(prev)}")
        if not meets_target(block.hash, h.difficulty):
            raise ChainError(f"блок {h.index}: хеш {block.hash[:16]} не відповідає складності {h.difficulty}")
        if h.timestamp < parent.header.timestamp:
            raise ChainError(f"блок {h.index}: мітка часу раніша за попередній блок")
        if check_time and h.timestamp > time.time() + MAX_FUTURE_DRIFT:
            raise ChainError(f"блок {h.index}: мітка часу з майбутнього")
        if not block.transactions or not block.transactions[0].is_coinbase:
            raise ChainError(f"блок {h.index}: перша транзакція має бути винагородою")
        if len(block.transactions) - 1 > self.params.max_block_txs:
            raise ChainError(f"блок {h.index}: забагато транзакцій")
        if block.compute_merkle() != h.merkle_root:
            raise ChainError(f"блок {h.index}: корінь Меркла не відповідає транзакціям")
        new = state.copy()
        fees = 0
        seen = set()
        for tx in block.transactions[1:]:
            if tx.is_coinbase:
                raise ChainError(f"блок {h.index}: друга транзакція-винагорода")
            if tx.txid in seen:
                raise ChainError(f"блок {h.index}: дублікат транзакції {tx.txid[:12]}")
            seen.add(tx.txid)
            try:
                apply_tx(new, tx)
            except ChainError as e:
                raise ChainError(f"блок {h.index}: {e}") from None
            fees += tx.fee
        cb = block.transactions[0]
        if cb.amount != BLOCK_REWARD + fees or cb.nonce != h.index or cb.fee != 0:
            raise ChainError(f"блок {h.index}: винагорода {cb.amount}, а дозволено {BLOCK_REWARD + fees}")
        new.balances[cb.recipient] = new.balance(cb.recipient) + cb.amount
        return new

    def add_block(self, block: Block) -> None:
        self.state = self.validate_block(block, self.blocks, self.state)
        self.blocks.append(block)
        self.txids.update(tx.txid for tx in block.transactions)

    @classmethod
    def validate_blocks(cls, blocks: list[Block], params: Params) -> "Blockchain":
        """Повна перевірка ланцюга з нуля; повертає новий екземпляр або кидає ChainError."""
        chain = cls(params)
        if not blocks or blocks[0].to_dict() != chain.blocks[0].to_dict():
            raise ChainError("генезис-блок відрізняється")
        for b in blocks[1:]:
            chain.add_block(b)
        return chain

    def validate(self) -> tuple[bool, str]:
        try:
            Blockchain.validate_blocks(self.blocks, self.params)
            return True, f"ланцюг коректний: {self.height + 1} блоків, робота {self.total_work()}"
        except ChainError as e:
            return False, str(e)

    def find_tx(self, txid: str):
        for b in self.blocks:
            for i, tx in enumerate(b.transactions):
                if tx.txid == txid:
                    return b, i
        return None, None

    def to_list(self) -> list[dict]:
        return [b.to_dict() for b in self.blocks]

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_list(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path, params: Params | None = None) -> "Blockchain":
        """Завантажує ланцюг із файлу і повністю його перевіряє."""
        params = params or Params()
        path = Path(path)
        if not path.exists():
            return cls(params)
        blocks = [Block.from_dict(d) for d in json.loads(path.read_text(encoding="utf-8"))]
        return cls.validate_blocks(blocks, params)

