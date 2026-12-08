from dataclasses import dataclass


@dataclass
class CredentialsIn:
    email: str
    password: str


@dataclass
class UserOut:
    id: str
    email: str


@dataclass
class SessionOut:
    token: str
