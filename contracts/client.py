"""Client-side helpers: what the institution computes off-chain before calling the contracts.
- answer_hash: SHA-256 of a secret 32-byte salt followed by the answer text (UTF-8). The salt is kept by
  the institution (and given to the student); without it, likely answers cannot be tested against the chain.
- commit: the value stored by EduAppealPrivate for a grade or AI score, keccak256(abi.encode(exam, answerId, value, salt))."""
import hashlib, os
from eth_abi import encode
from web3 import Web3

def new_salt() -> bytes: return os.urandom(32)
def answer_hash(text: str, salt: bytes) -> bytes: return hashlib.sha256(salt + text.encode("utf-8")).digest()
def commit(exam: bytes, answer_id: bytes, value: int, salt: bytes) -> bytes:
    return bytes(Web3.keccak(encode(["bytes32", "bytes32", "uint8", "bytes32"], [exam, answer_id, value, salt])))
