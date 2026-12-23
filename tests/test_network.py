import socket
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from minichain.chain import Params
from minichain.crypto import Wallet
from minichain.light import LightClient, check_remote
from minichain.node import Node, http_json, make_handler
from minichain.tx import make_tx


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def net(tmp_path):
    nodes, servers = [], []
    ports = [free_port() for _ in range(3)]
    for p in ports:
        others = [f"http://127.0.0.1:{q}" for q in ports if q != p]
        node = Node(p, tmp_path, Params(difficulty=8), others)
        srv = ThreadingHTTPServer(("127.0.0.1", p), make_handler(node))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        nodes.append(node)
        servers.append(srv)
    yield nodes
    for s in servers:
        s.shutdown()


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_three_nodes_share_blocks_and_txs(net):
    a, b, c = net
    alice, bob = Wallet(), Wallet()
    a.mine_block(alice.address)
    assert wait_for(lambda: b.chain.height == 1 and c.chain.height == 1)
    tx = make_tx(alice, bob.address, 10, 1, 1)
    b.submit_tx(tx)
    assert wait_for(lambda: tx.txid in a.mempool.txs and tx.txid in c.mempool.txs)
    c.mine_block(bob.address)
    assert wait_for(lambda: a.chain.tip.hash == b.chain.tip.hash == c.chain.tip.hash)
    assert a.chain.balance(bob.address) == 10 + 50 + 1
    assert all(len(n.mempool) == 0 for n in net)


def test_fork_resolves_to_most_work_and_returns_txs(net):
    a, b, c = net
    alice, bob = Wallet(), Wallet()
    a.mine_block(alice.address)
    assert wait_for(lambda: c.chain.height == 1)
    c.online = False
    tx = make_tx(alice, bob.address, 10, 1, 1)
    a.submit_tx(tx)
    a.mine_block(alice.address)
    assert wait_for(lambda: b.chain.height == 2)
    c.mine_block(bob.address)
    c.mine_block(bob.address)
    assert c.chain.height == 3 and a.chain.height == 2
    c.online = True
    c.announce()
    assert wait_for(lambda: a.chain.tip.hash == c.chain.tip.hash == b.chain.tip.hash)
    assert a.chain.find_tx(tx.txid) == (None, None)
    assert tx.txid in a.mempool.txs


def test_node_rejects_invalid_block_from_peer(net):
    a, b, _ = net
    blk = a.mine_block(Wallet().address)
    assert wait_for(lambda: b.chain.height == 1)
    bad = blk.to_dict()
    bad["header"]["index"] = 2
    bad["header"]["prev_hash"] = blk.hash
    assert "відхилено" in b.receive_block(bad, None)


def test_rest_api_and_light_client(net):
    a = net[0]
    alice, bob = Wallet(), Wallet()
    a.mine_block(alice.address)
    r = http_json("POST", a.url + "/tx", {"tx": make_tx(alice, bob.address, 3, 1, 1).to_dict()})
    a.mine_block(alice.address)
    ok, proof = check_remote(a.url, r["txid"])
    assert ok and proof["block_index"] == 2
    assert http_json("GET", a.url + "/validate")["valid"]
    lc = LightClient()
    lc.load_headers(http_json("GET", a.url + "/headers")["headers"])
    assert not lc.verify_tx("ff" * 32, 2, proof["proof"])


def test_restart_restores_chain_from_file(tmp_path):
    n1 = Node(free_port(), tmp_path, Params(difficulty=8))
    n1.mine_block(Wallet().address)
    n1.mine_block(Wallet().address)
    n2 = Node(n1.port, tmp_path, Params(difficulty=8))
    assert n2.chain.height == 2 and n2.chain.tip.hash == n1.chain.tip.hash
