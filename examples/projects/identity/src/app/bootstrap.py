"""Bileşim kökü: süreç ömürlü istemcileri ve servisleri bir kez kurar."""
from dataclasses import dataclass

from app.features.identity import IdentityService
from app.infra.store import SessionsRepo, StoreClient, UsersRepo


@dataclass
class Container:
    identity: IdentityService


def build() -> Container:
    store = StoreClient()
    identity = IdentityService(UsersRepo(store), SessionsRepo(store))
    return Container(   # her alan kendi satırında (kayıt dosyası: yalnız satır eklenir)
        identity=identity,
    )
