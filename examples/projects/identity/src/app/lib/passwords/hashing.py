from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

ALGORITHM = "argon2id"  # contract: passwords.algorithm


def hash_password(password: str) -> str:
    return PasswordHasher().hash(password)


def verify_password(password: str, digest: str) -> bool:
    try:
        return PasswordHasher().verify(digest, password)
    except VerifyMismatchError:
        return False
