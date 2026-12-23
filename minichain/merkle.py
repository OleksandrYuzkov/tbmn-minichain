"""Дерево Меркла: корінь, доказ включення і його перевірка."""
from .crypto import sha256


def _pair(a: str, b: str) -> str:
    return sha256(bytes.fromhex(a) + bytes.fromhex(b))


def _next_level(level: list[str]) -> list[str]:
    if len(level) % 2 == 1:
        level = level + [level[-1]]
    return [_pair(level[i], level[i + 1]) for i in range(0, len(level), 2)]


def merkle_root(hashes: list[str]) -> str:
    if not hashes:
        return sha256(b"")
    level = list(hashes)
    while len(level) > 1:
        level = _next_level(level)
    return level[0]


def merkle_proof(hashes: list[str], index: int) -> list[tuple[str, str]]:
    """Список (хеш сусіда, сторона сусіда) від листка до кореня."""
    proof = []
    level = list(hashes)
    while len(level) > 1:
        if len(level) % 2 == 1:
            level = level + [level[-1]]
        sibling = index ^ 1
        proof.append((level[sibling], "L" if sibling < index else "R"))
        level = _next_level(level)
        index //= 2
    return proof


def verify_proof(leaf: str, proof: list, root: str) -> bool:
    h = leaf
    for sibling, side in proof:
        h = _pair(sibling, h) if side == "L" else _pair(h, sibling)
    return h == root
