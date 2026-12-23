"""Ключі, адреси, підписи (ECDSA secp256k1) і детермінована серіалізація."""
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


def canonical(data) -> bytes:
    """Детермінована серіалізація: відсортовані ключі, без пробілів, UTF-8."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def address_from_public(public_hex: str) -> str:
    """Адреса = перші 20 байт SHA-256 від стиснутого публічного ключа."""
    return sha256(bytes.fromhex(public_hex))[:40]


class Wallet:
    """Пара ключів користувача."""

    def __init__(self, private_key: ec.EllipticCurvePrivateKey | None = None):
        self._key = private_key or ec.generate_private_key(ec.SECP256K1())

    @classmethod
    def from_hex(cls, private_hex: str) -> "Wallet":
        return cls(ec.derive_private_key(int(private_hex, 16), ec.SECP256K1()))

    @property
    def private_hex(self) -> str:
        return format(self._key.private_numbers().private_value, "064x")

    @property
    def public_hex(self) -> str:
        raw = self._key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.CompressedPoint
        )
        return raw.hex()

    @property
    def address(self) -> str:
        return address_from_public(self.public_hex)

    def sign(self, message: bytes) -> str:
        return self._key.sign(message, ec.ECDSA(hashes.SHA256())).hex()


def verify(public_hex: str, message: bytes, signature_hex: str) -> bool:
    try:
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256K1(), bytes.fromhex(public_hex))
        key.verify(bytes.fromhex(signature_hex), message, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError):
        return False
