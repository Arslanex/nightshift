from app.core.schema import OutModel


class FailedJobOut(OutModel):
    id: str
    kind: str
    error: str | None
