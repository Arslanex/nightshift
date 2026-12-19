import hashlib

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

ALGORITHM = "argon2id"  # contract: credentials.algorithm
TOKEN_DIGEST = "sha256"  # contract: credentials.token_digest


def hash_password(password: str) -> str:
    return PasswordHasher().hash(password)


def verify_password(password: str, digest: str) -> bool:
    try:
        return PasswordHasher().verify(digest, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def digest_token(token: str) -> str:
    return hashlib.new(TOKEN_DIGEST, token.encode()).hexdigest()


def digest_api_key(key: str) -> str:
    return digest_token(key)
