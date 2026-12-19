from app.core.schema import FeatureIn, FeatureOut


class CredentialsIn(FeatureIn):
    email: str
    password: str


class UserOut(FeatureOut):
    id: str
    email: str


class SessionOut(FeatureOut):
    token: str


class ActorOut(FeatureOut):
    id: str
    tenant_id: str | None = None
    roles: list[str] = []
