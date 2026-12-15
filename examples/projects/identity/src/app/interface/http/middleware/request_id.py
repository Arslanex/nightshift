"""Her isteğe kimlik: gelen X-Request-ID korunur, yoksa üretilir; yanıta yazılır (loglar ve destek bununla izler)."""

from uuid import uuid4


class Middleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        rid = dict(scope.get("headers") or []).get(b"x-request-id") or uuid4().hex.encode()

        async def stamped(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"x-request-id", rid)]
            await send(message)

        await self.app(scope, receive, stamped)
