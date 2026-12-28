from app.core import log
from app.core.ids import new_id


class RequestId:
    """Her isteğe bir kimlik verir. Kimlik ve kurum çözmez; o iş deps.py'dedir."""

    def __init__(self, app) -> None:
        self._app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            log.reset(request_id=new_id())
        await self._app(scope, receive, send)
