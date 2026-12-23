"""Черга непідтверджених транзакцій із чотирма перевірками і відбором за комісією."""
import heapq

from .chain import Blockchain
from .tx import Transaction


class TxRejected(Exception):
    """Транзакцію відхилено; текст пояснює причину."""


class Mempool:
    def __init__(self):
        self.txs: dict[str, Transaction] = {}

    def __len__(self):
        return len(self.txs)

    def pending_of(self, sender: str) -> list[Transaction]:
        return sorted((t for t in self.txs.values() if t.sender == sender), key=lambda t: t.nonce)

    def check(self, tx: Transaction, chain: Blockchain) -> None:
        """Підпис, nonce, дублікат, баланс. Кидає TxRejected із причиною."""
        if tx.is_coinbase:
            raise TxRejected("транзакцію-винагороду не можна надіслати в мемпул")
        if tx.amount <= 0 or tx.fee < 0:
            raise TxRejected("сума має бути додатною, комісія невід'ємною")
        if not tx.signature_ok():
            raise TxRejected("підпис недійсний або публічний ключ не відповідає адресі відправника")
        confirmed = chain.state.nonce(tx.sender)
        if tx.nonce <= confirmed:
            raise TxRejected(f"nonce {tx.nonce} уже використано в ланцюгу (останній підтверджений {confirmed}): повторне надсилання")
        if tx.txid in self.txs or tx.txid in chain.txids:
            raise TxRejected("така транзакція вже є в черзі або в ланцюгу")
        pending = self.pending_of(tx.sender)
        expected = confirmed + len(pending) + 1
        if tx.nonce != expected:
            raise TxRejected(f"nonce {tx.nonce}, а очікується {expected}")
        reserved = sum(t.amount + t.fee for t in pending)
        available = chain.balance(tx.sender) - reserved
        if tx.amount + tx.fee > available:
            raise TxRejected(f"недостатньо коштів: потрібно {tx.amount + tx.fee}, доступно {available} "
                             f"(баланс {chain.balance(tx.sender)}, у черзі {reserved})")

    def add(self, tx: Transaction, chain: Blockchain) -> str:
        self.check(tx, chain)
        self.txs[tx.txid] = tx
        return tx.txid

    def select(self, limit: int) -> list[Transaction]:
        """Відбір до limit транзакцій: спершу найбільша комісія, але nonce кожного відправника по порядку."""
        queues = {}
        for t in sorted(self.txs.values(), key=lambda t: t.nonce):
            queues.setdefault(t.sender, []).append(t)
        heap = [(-q[0].fee, q[0].txid, s) for s, q in queues.items()]
        heapq.heapify(heap)
        chosen = []
        while heap and len(chosen) < limit:
            _, _, sender = heapq.heappop(heap)
            q = queues[sender]
            chosen.append(q.pop(0))
            if q:
                heapq.heappush(heap, (-q[0].fee, q[0].txid, sender))
        return chosen

    def rebuild(self, chain: Blockchain, orphaned: list[Transaction] = ()) -> int:
        """Після зміни ланцюга: прибирає підтверджені, повертає транзакції з блоків, що програли.
        Повертає кількість повернених транзакцій із відкинутих блоків."""
        orphan_ids = {t.txid for t in orphaned if not t.is_coinbase}
        pool = {t.txid: t for t in orphaned if not t.is_coinbase}
        pool.update(self.txs)
        self.txs = {}
        back = 0
        for t in sorted(pool.values(), key=lambda t: (t.sender, t.nonce)):
            if t.txid in chain.txids:
                continue
            try:
                self.add(t, chain)
                back += t.txid in orphan_ids
            except TxRejected:
                pass
        return back
