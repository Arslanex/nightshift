import hashlib

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

ALGORITHM = "argon2id"  # contract: credentials.algorithm
TOKEN_DIGEST = "sha256"  # contract: credentials.token_digest


def hash_password(password: str) -> str:
    """Parolayı argon2id ile özetler; tuz kütüphanede üretilir."""
    return PasswordHasher().hash(password)


def verify_password(password: str, digest: str) -> bool:
    """Özet eşleşirse True; yanlış parola ya da bozuk özet False."""
    try:
        return PasswordHasher().verify(digest, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def digest_token(token: str) -> str:
    """Yüksek entropili oturum jetonunun saklama özeti."""
    return hashlib.new(TOKEN_DIGEST, token.encode()).hexdigest()


def digest_api_key(key: str) -> str:
    """API anahtarının saklama özeti; jeton özetiyle aynı algoritma."""
    return digest_token(key)
