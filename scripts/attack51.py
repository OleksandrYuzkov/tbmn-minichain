"""Атака 51 %: імовірність переписати історію залежно від частки обчислювальної потужності.

Дві частини: 1) Монте-Карло перегонів ланцюгів (з формулою Накамото для порівняння);
2) справжній майнінг: вузол зловмисника з більшою потужністю таємно будує довший ланцюг
і після публікації чесний вузол переходить на нього, а оплачений переказ зникає."""
import math
import random

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from minichain.block import Block, mine, new_header
from minichain.chain import BLOCK_REWARD, Blockchain, Params
from minichain.crypto import Wallet
from minichain.mempool import Mempool
from minichain.tx import coinbase, make_tx

SEED = 42
TRIALS = 4000
MAX_LAG = 60


def race(q: float, z: int, rng: random.Random) -> bool:
    """Зловмисник має наздогнати і обігнати чесний ланцюг після z підтверджень."""
    honest = attacker = 0
    while honest < z:
        if rng.random() < q:
            attacker += 1
        else:
            honest += 1
    lag = honest - attacker
    while True:
        if lag < 0:
            return True
        if lag > MAX_LAG:
            return False
        lag += -1 if rng.random() < q else 1


def nakamoto(q: float, z: int) -> float:
    p = 1 - q
    if q >= p:
        return 1.0
    lam = z * q / p
    s = 1.0
    for k in range(z + 1):
        poisson = math.exp(-lam) * lam ** k / math.factorial(k)
        s -= poisson * (1 - (q / p) ** (z - k))
    return s


def exact(q: float, z: int) -> float:
    """Точна ймовірність для моделі симуляції: за час z чесних блоків зловмисник знаходить m блоків
    (від'ємний біноміальний розподіл), далі має обігнати чесний ланцюг, тобто вийти вперед на 1."""
    p = 1 - q
    if q >= p:
        return 1.0
    total = 0.0
    for m in range(0, 400):
        pm = math.comb(m + z - 1, m) * p ** z * q ** m
        total += pm * (1.0 if m > z else (q / p) ** (z - m + 1))
    return total


def simulate():
    rng = random.Random(SEED)
    qs = [i / 100 for i in range(5, 66, 5)]
    fig, ax = plt.subplots(figsize=(8, 5))
    colors = {1: "#1660c4", 3: "#e8a33d", 6: "#d64545"}
    rows = []
    for z, c in colors.items():
        sim = [sum(race(q, z, rng) for _ in range(TRIALS)) / TRIALS for q in qs]
        ex = [exact(q, z) for q in qs]
        th = [nakamoto(q, z) for q in qs]
        ax.plot(qs, sim, "o", color=c, label=f"симуляція, z = {z}")
        ax.plot(qs, ex, "-", color=c, lw=1.8, label=f"точна формула, z = {z}")
        ax.plot(qs, th, ":", color=c, lw=1.2, label=f"оцінка Накамото, z = {z}")
        rows += [(z, q, s, e, t) for q, s, e, t in zip(qs, sim, ex, th)]
    ax.axvline(0.5, color="#52606d", ls=":", lw=1)
    ax.set_xlabel("Частка потужності зловмисника q")
    ax.set_ylabel("Імовірність переписати історію")
    ax.set_title(f"Атака 51 %: {TRIALS} симуляцій на точку, z = кількість підтверджень")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig("results/attack51.png", dpi=150)
    print("z   q     симуляція  точна  Накамото")
    for z, q, s, e, t in rows:
        if q in (0.1, 0.25, 0.4, 0.45, 0.5, 0.55):
            print(f"{z}  {q:.2f}   {s:8.3f}  {e:6.3f}  {t:8.3f}")


def mine_on(chain, miner, txs=()):
    txs = list(txs)
    cb = coinbase(miner, BLOCK_REWARD + sum(t.fee for t in txs), chain.height + 1)
    header, tries = mine(new_header(chain.height + 1, chain.tip.hash, [cb] + txs, chain.next_difficulty()))
    chain.add_block(Block(header, [cb] + txs))
    return tries


def live_demo():
    """Справжні ланцюги: чесна мережа робить 1 блок за раунд, зловмисник 2 (частка 2/3)."""
    params = Params(difficulty=12)
    honest = Blockchain(params)
    mallory, shop = Wallet(), Wallet()
    mine_on(honest, mallory.address)
    attacker = Blockchain.validate_blocks(list(honest.blocks), params)
    pay = make_tx(mallory, shop.address, 45, 1, 1)
    mine_on(honest, shop.address, [pay])
    print(f"\nЧесна мережа: mallory платить магазину 45 у блоці #{honest.height}, магазин бачить баланс {honest.balance(shop.address)}")
    for _ in range(3):
        mine_on(honest, shop.address)
    print(f"Чесний ланцюг: висота {honest.height}, робота {honest.total_work()}; оплата має {honest.height - 1} підтверджень")
    stash = Wallet()
    mine_on(attacker, mallory.address, [make_tx(mallory, stash.address, 45, 1, 1)])
    for _ in range(6):
        mine_on(attacker, mallory.address)
    print(f"Таємний ланцюг зловмисника (ті самі 45 переказано на власну адресу): висота {attacker.height}, робота {attacker.total_work()}")
    orphaned = [t for b in honest.blocks[2:] for t in b.transactions]
    if attacker.total_work() > honest.total_work():
        honest = Blockchain.validate_blocks(attacker.blocks, params)
        mp = Mempool()
        back = mp.rebuild(honest, orphaned)
        print(f"Після публікації чесний вузол перейшов на ланцюг зловмисника. Оплата в ланцюгу: "
              f"{honest.find_tx(pay.txid)[0] is not None}; повернуто в мемпул: {back}; баланс магазину {honest.balance(shop.address)}")
        print(f"Ті самі 45 монет лежать на іншій адресі зловмисника: {honest.balance(stash.address)}. "
              f"Подвійна витрата вдалася, бо частка потужності > 50 %.")


if __name__ == "__main__":
    simulate()
    live_demo()
