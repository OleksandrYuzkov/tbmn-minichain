"""Демонстрація п'яти атак: що робить зловмисник і як реагує система."""
import copy
import sys

from minichain.block import Block, mine, new_header
from minichain.chain import BLOCK_REWARD, Blockchain, ChainError, Params
from minichain.crypto import Wallet
from minichain.mempool import Mempool, TxRejected
from minichain.tx import Transaction, coinbase, make_tx


def mine_on(chain, miner, txs=()):
    txs = list(txs)
    cb = coinbase(miner, BLOCK_REWARD + sum(t.fee for t in txs), chain.height + 1)
    header, _ = mine(new_header(chain.height + 1, chain.tip.hash, [cb] + txs, chain.next_difficulty()))
    chain.add_block(Block(header, [cb] + txs))


def title(n, text):
    print(f"\n=== Атака {n}: {text} ===")


def main(only=None):
    alice, bob, mallory = Wallet(), Wallet(), Wallet()
    chain = Blockchain(Params(difficulty=12))
    mempool = Mempool()
    mine_on(chain, alice.address)
    mine_on(chain, mallory.address)
    paid = make_tx(mallory, bob.address, 30, 1, 1)
    mine_on(chain, alice.address, [paid])
    mine_on(chain, alice.address)
    print(f"Ланцюг: {chain.height + 1} блоків; mallory={chain.balance(mallory.address)}, bob={chain.balance(bob.address)}")
    print("Перевірка чесного ланцюга:", chain.validate()[1])

    if only in (None, 1):
        title(1, "зміна суми в транзакції старого блоку")
        bad = copy.deepcopy(chain)
        tx = bad.blocks[3].transactions[1]
        print(f"Зловмисник у блоці #3 змінює суму {tx.amount} -> 3 (ніби заплатив bob лише 3)")
        tx.amount = 3
        print("Результат перевірки ланцюга:", bad.validate()[1])

    if only in (None, 2):
        title(2, "зміна даних із перерахунком хешу цього ж блоку")
        bad = copy.deepcopy(chain)
        blk = bad.blocks[3]
        blk.transactions[0].recipient = mallory.address
        blk.header.merkle_root = blk.compute_merkle()
        blk.header.nonce = 0
        mine(blk.header)
        print(f"Зловмисник забирає винагороду блоку #3 собі, перераховує корінь Меркла і заново майнить блок #3")
        print(f"Новий хеш #3: {blk.hash[:24]}..., блок #4 посилається на {bad.blocks[4].header.prev_hash[:24]}...")
        print("Результат перевірки ланцюга:", bad.validate()[1])

    if only in (None, 3):
        title(3, "транзакція з підробленим підписом")
        forged = Transaction(alice.address, mallory.address, 40, 1, 1, alice.public_hex)
        forged.signature = mallory.sign(forged.payload())
        print("Mallory формує переказ 40 монет від імені alice і підписує своїм ключем")
        try:
            mempool.add(forged, chain)
        except TxRejected as e:
            print("Мемпул відхилив:", e)
        cb = coinbase(mallory.address, BLOCK_REWARD + 1, chain.height + 1)
        header, _ = mine(new_header(chain.height + 1, chain.tip.hash, [cb, forged], chain.next_difficulty()))
        print("Mallory сам майнить блок із цією транзакцією і розсилає його")
        try:
            copy.deepcopy(chain).add_block(Block(header, [cb, forged]))
        except ChainError as e:
            print("Вузол відхилив блок:", e)

    if only in (None, 4):
        title(4, "подвійна витрата: дві транзакції, кожна на весь баланс")
        bal = chain.balance(mallory.address)
        t1 = make_tx(mallory, alice.address, bal - 1, 1, 2)
        t2 = make_tx(mallory, Wallet().address, bal - 1, 1, 3)
        print(f"Баланс mallory {bal}; надсилає {bal - 1}+1 alice і ще {bal - 1}+1 іншій адресі")
        print("Перша:", mempool.add(t1, chain)[:16], "прийнята")
        try:
            mempool.add(t2, chain)
        except TxRejected as e:
            print("Друга відхилена мемпулом:", e)
        try:
            mine_on(copy.deepcopy(chain), mallory.address, [t1, t2])
        except ChainError as e:
            print("Блок з обома транзакціями відхилено:", e)
        mempool.txs.clear()

    if only in (None, 5):
        title(5, "повторне надсилання вже підтвердженої транзакції")
        print(f"Bob повторно надсилає транзакцію {paid.txid[:16]} (mallory -> bob, 30), уже підтверджену в блоці #3")
        try:
            mempool.add(paid, chain)
        except TxRejected as e:
            print("Мемпул відхилив:", e)
        try:
            mine_on(copy.deepcopy(chain), bob.address, [paid])
        except ChainError as e:
            print("Блок із повтором відхилено:", e)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
