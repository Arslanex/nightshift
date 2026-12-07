from dataclasses import dataclass


@dataclass
class UserOut:
    id: str
    email: str


@dataclass
class SessionOut:
    token: str
