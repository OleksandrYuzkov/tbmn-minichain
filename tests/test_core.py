import copy

import pytest

from conftest import mine_on
from minichain.block import Block, BlockHeader, meets_target, mine
from minichain.chain import BLOCK_REWARD, Blockchain, ChainError, Params
from minichain.crypto import Wallet, address_from_public, canonical, verify
from minichain.mempool import Mempool, TxRejected
from minichain.merkle import merkle_proof, merkle_root, verify_proof
from minichain.tx import Transaction, coinbase, make_tx
from minichain.crypto import sha256


def test_address_is_hash_of_public_key(alice):
    assert alice.address == sha256(bytes.fromhex(alice.public_hex))[:40]
    assert address_from_public(alice.public_hex) == alice.address


def test_wallet_restores_from_private_key(alice):
    assert Wallet.from_hex(alice.private_hex).address == alice.address


def test_signature_verifies_and_breaks_on_change(alice):
    sig = alice.sign(b"hello")
    assert verify(alice.public_hex, b"hello", sig)
    assert not verify(alice.public_hex, b"hellO", sig)


def test_canonical_serialization_is_order_independent():
    assert canonical({"b": 1, "a": 2}) == canonical({"a": 2, "b": 1})


def test_signed_tx_is_valid_and_tampering_breaks_it(alice, bob):
    tx = make_tx(alice, bob.address, 10, 1, 1)
    assert tx.signature_ok()
    tx.amount = 1000
    assert not tx.signature_ok()


def test_signature_cannot_be_moved_to_other_sender(alice, bob):
    tx = make_tx(alice, bob.address, 10, 1, 1)
    forged = Transaction(bob.address, alice.address, 10, 1, 1, alice.public_hex, tx.signature)
    assert not forged.signature_ok()


def test_merkle_even_count():
    leaves = [sha256(bytes([i])) for i in range(4)]
    left = sha256(bytes.fromhex(leaves[0]) + bytes.fromhex(leaves[1]))
    right = sha256(bytes.fromhex(leaves[2]) + bytes.fromhex(leaves[3]))
    assert merkle_root(leaves) == sha256(bytes.fromhex(left) + bytes.fromhex(right))


def test_merkle_odd_count_duplicates_last():
    leaves = [sha256(bytes([i])) for i in range(3)]
    assert merkle_root(leaves) == merkle_root(leaves + [leaves[-1]])


def test_merkle_single_and_empty():
    leaf = sha256(b"x")
    assert merkle_root([leaf]) == leaf
    assert merkle_root([]) == sha256(b"")


@pytest.mark.parametrize("n", [1, 2, 3, 5, 8, 11])
def test_merkle_proof_for_every_leaf(n):
    leaves = [sha256(bytes([i])) for i in range(n)]
    root = merkle_root(leaves)
    for i, leaf in enumerate(leaves):
        assert verify_proof(leaf, merkle_proof(leaves, i), root)
    if n > 1:
        assert not verify_proof(sha256(b"other"), merkle_proof(leaves, 0), root)


def test_pow_meets_target():
    header, tries = mine(BlockHeader(1, 0.0, "0" * 64, "0" * 64, 10))
    assert meets_target(header.hash(), 10)
    assert int(header.hash(), 16) >> (256 - 10) == 0
    assert tries >= 1


def test_genesis_is_identical_for_all_nodes(params):
    assert Blockchain(params).tip.hash == Blockchain(params).tip.hash


def test_coinbase_reward_and_balances(funded, alice, bob):
    assert funded.balance(alice.address) == BLOCK_REWARD
    tx = make_tx(alice, bob.address, 20, 3, 1)
    mine_on(funded, bob.address, [tx])
    assert funded.balance(alice.address) == BLOCK_REWARD - 23
    assert funded.balance(bob.address) == 20 + BLOCK_REWARD + 3


def test_inflated_reward_rejected(funded, alice):
    cb = coinbase(alice.address, BLOCK_REWARD + 100, 2)
    from minichain.block import new_header
    header, _ = mine(new_header(2, funded.tip.hash, [cb], funded.next_difficulty()))
    with pytest.raises(ChainError, match="винагорода"):
        funded.add_block(Block(header, [cb]))


def test_block_with_wrong_prev_hash_rejected(funded, alice):
    cb = coinbase(alice.address, BLOCK_REWARD, 2)
    from minichain.block import new_header
    header, _ = mine(new_header(2, "ab" * 32, [cb], funded.next_difficulty()))
    with pytest.raises(ChainError, match="prev_hash"):
        funded.add_block(Block(header, [cb]))


def test_block_without_work_rejected(funded, alice):
    cb = coinbase(alice.address, BLOCK_REWARD, 2)
    from minichain.block import new_header
    header = new_header(2, funded.tip.hash, [cb], funded.next_difficulty())
    while meets_target(header.hash(), header.difficulty):
        header.nonce += 1
    with pytest.raises(ChainError, match="складності"):
        funded.add_block(Block(header, [cb]))


def test_tampered_old_amount_detected(funded, alice, bob):
    mine_on(funded, bob.address, [make_tx(alice, bob.address, 5, 1, 1)])
    mine_on(funded, bob.address)
    bad = copy.deepcopy(funded)
    bad.blocks[2].transactions[1].amount = 49
    ok, msg = bad.validate()
    assert not ok and "блок 2" in msg


def test_tamper_with_rehash_breaks_link(funded, alice, bob):
    mine_on(funded, bob.address, [make_tx(alice, bob.address, 5, 1, 1)])
    mine_on(funded, bob.address)
    bad = copy.deepcopy(funded)
    blk = bad.blocks[2]
    blk.transactions[0].recipient = alice.address
    blk.header.merkle_root = blk.compute_merkle()
    blk.header.nonce = 0
    mine(blk.header)
    ok, msg = bad.validate()
    assert not ok and "блок 3" in msg and "prev_hash" in msg


def test_save_and_load_roundtrip(tmp_path, funded, alice, bob, params):
    mine_on(funded, bob.address, [make_tx(alice, bob.address, 7, 1, 1)])
    funded.save(tmp_path / "c.json")
    loaded = Blockchain.load(tmp_path / "c.json", params)
    assert loaded.tip.hash == funded.tip.hash
    assert loaded.balance(bob.address) == funded.balance(bob.address)


def test_load_rejects_tampered_file(tmp_path, funded, params):
    path = tmp_path / "c.json"
    funded.save(path)
    path.write_text(path.read_text(encoding="utf-8").replace('"amount": 50', '"amount": 5000'), encoding="utf-8")
    with pytest.raises(ChainError):
        Blockchain.load(path, params)


def test_difficulty_increases_when_blocks_too_fast(alice):
    chain = Blockchain(Params(difficulty=6, retarget_every=5, target_block_time=60.0))
    for _ in range(5):
        mine_on(chain, alice.address)
    assert chain.height == 5
    assert chain.next_difficulty() == 8
    mine_on(chain, alice.address)
    assert chain.tip.header.difficulty == 8
    assert chain.validate()[0]


def test_difficulty_decreases_when_blocks_too_slow(alice):
    chain = Blockchain(Params(difficulty=10, retarget_every=2, target_block_time=0.0001))
    mine_on(chain, alice.address)
    mine_on(chain, alice.address)
    assert chain.next_difficulty() == 8


def test_mempool_accepts_valid(funded, alice, bob):
    mp = Mempool()
    mp.add(make_tx(alice, bob.address, 10, 1, 1), funded)
    assert len(mp) == 1


def test_mempool_rejects_bad_signature(funded, alice, bob):
    tx = make_tx(alice, bob.address, 10, 1, 1)
    tx.signature = bob.sign(tx.payload())
    with pytest.raises(TxRejected, match="підпис"):
        Mempool().add(tx, funded)


def test_mempool_rejects_double_spend(funded, alice, bob):
    mp = Mempool()
    mp.add(make_tx(alice, bob.address, 49, 1, 1), funded)
    with pytest.raises(TxRejected, match="недостатньо"):
        mp.add(make_tx(alice, Wallet().address, 49, 1, 2), funded)


def test_mempool_rejects_wrong_nonce(funded, alice, bob):
    with pytest.raises(TxRejected, match="nonce"):
        Mempool().add(make_tx(alice, bob.address, 5, 1, 3), funded)


def test_mempool_rejects_duplicate(funded, alice, bob):
    mp = Mempool()
    tx = make_tx(alice, bob.address, 5, 1, 1)
    mp.add(tx, funded)
    with pytest.raises(TxRejected, match="вже є"):
        mp.add(tx, funded)


def test_replay_of_confirmed_tx_rejected_by_nonce(funded, alice, bob):
    tx = make_tx(alice, bob.address, 5, 1, 1)
    mine_on(funded, bob.address, [tx])
    with pytest.raises(TxRejected, match="повторне"):
        Mempool().add(tx, funded)


def test_block_with_double_spend_rejected(funded, alice, bob):
    t1 = make_tx(alice, bob.address, 49, 1, 1)
    t2 = make_tx(alice, bob.address, 49, 0, 2)
    with pytest.raises(ChainError, match="витрачає"):
        mine_on(funded, bob.address, [t1, t2])


def test_select_orders_by_fee_and_respects_nonce(funded, alice, bob):
    mine_on(funded, bob.address)
    mp = Mempool()
    a1 = make_tx(alice, bob.address, 1, 1, 1)
    a2 = make_tx(alice, bob.address, 1, 9, 2)
    b1 = make_tx(bob, alice.address, 1, 5, 1)
    for t in (a1, a2, b1):
        mp.add(t, funded)
    chosen = mp.select(2)
    assert [t.txid for t in chosen] == [b1.txid, a1.txid]
    assert len(mp.select(10)) == 3


def test_block_size_limit_enforced(alice, bob):
    params = Params(difficulty=6, max_block_txs=2)
    chain = Blockchain(params)
    mine_on(chain, alice.address)
    txs = [make_tx(alice, bob.address, 1, 0, i) for i in (1, 2, 3)]
    with pytest.raises(ChainError, match="забагато"):
        mine_on(chain, bob.address, txs)
