import pytest

from minichain.block import Block, mine, new_header
from minichain.chain import BLOCK_REWARD, Blockchain, Params
from minichain.crypto import Wallet
from minichain.tx import coinbase


def mine_on(chain: Blockchain, miner: str, txs=()):
    txs = list(txs)
    cb = coinbase(miner, BLOCK_REWARD + sum(t.fee for t in txs), chain.height + 1)
    header = new_header(chain.height + 1, chain.tip.hash, [cb] + txs, chain.next_difficulty())
    header, _ = mine(header)
    block = Block(header, [cb] + txs)
    chain.add_block(block)
    return block


@pytest.fixture
def params():
    return Params(difficulty=8, retarget_every=5, target_block_time=1.0)


@pytest.fixture
def alice():
    return Wallet()


@pytest.fixture
def bob():
    return Wallet()


@pytest.fixture
def funded(params, alice):
    chain = Blockchain(params)
    mine_on(chain, alice.address)
    return chain
