import re

from app.core import log
from app.core.ids import new_id

_ID = re.compile(rb"[0-9a-f]{32}")


class RequestId:
    """Her isteğe bir kimlik verir. nginx verdiyse o kullanılır: iki tarafın logu aynı kimlikle eşleşir."""

    def __init__(self, app) -> None:
        self._app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            given = dict(scope["headers"]).get(b"x-request-id", b"")
            log.reset(request_id=given.decode() if _ID.fullmatch(given) else new_id())
        await self._app(scope, receive, send)
