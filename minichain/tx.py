"""Транзакція з підписом і транзакція-винагорода майнеру."""
from dataclasses import asdict, dataclass

from .crypto import Wallet, address_from_public, canonical, sha256, verify

COINBASE = "0" * 40


@dataclass
class Transaction:
    sender: str
    recipient: str
    amount: int
    fee: int
    nonce: int
    public_key: str = ""
    signature: str = ""

    def payload(self) -> bytes:
        """Байти, які підписуються: усі поля, крім самого підпису."""
        return canonical({
            "sender": self.sender,
            "recipient": self.recipient,
            "amount": self.amount,
            "fee": self.fee,
            "nonce": self.nonce,
            "public_key": self.public_key,
        })

    @property
    def txid(self) -> str:
        return sha256(canonical(self.to_dict()))

    @property
    def is_coinbase(self) -> bool:
        return self.sender == COINBASE

    def size(self) -> int:
        return len(canonical(self.to_dict()))

    def signature_ok(self) -> bool:
        if self.is_coinbase:
            return self.signature == "" and self.public_key == ""
        if address_from_public(self.public_key) != self.sender:
            return False
        return verify(self.public_key, self.payload(), self.signature)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Transaction":
        return cls(**d)


def make_tx(wallet: Wallet, recipient: str, amount: int, fee: int, nonce: int) -> Transaction:
    tx = Transaction(wallet.address, recipient, amount, fee, nonce, wallet.public_hex)
    tx.signature = wallet.sign(tx.payload())
    return tx


def coinbase(miner: str, amount: int, height: int) -> Transaction:
    """Винагорода майнеру; nonce = номер блоку, щоб txid був унікальним."""
    return Transaction(COINBASE, miner, amount, 0, height)
