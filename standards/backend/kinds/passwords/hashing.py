from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

ALGORITHM = "argon2id"  # contract: passwords.algorithm


def hash_password(password: str) -> str:
    """Parolayı argon2id ile özetler; tuz kütüphanede üretilir."""
    return PasswordHasher().hash(password)


def verify_password(password: str, digest: str) -> bool:
    """Özet eşleşirse True; yanlış parola ya da bozuk özet False."""
    try:
        return PasswordHasher().verify(digest, password)
    except (VerifyMismatchError, InvalidHashError):
        return False
