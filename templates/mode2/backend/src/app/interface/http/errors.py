import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.errors import AppError

log = logging.getLogger(__name__)

_STATUS = {
    "invalid": 422, "unauthorized": 401, "forbidden": 403, "not_found": 404, "conflict": 409, "throttled": 429,
}

_REFUSED = {"unauthorized", "forbidden", "throttled"}


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        if exc.kind in _REFUSED:  # kim denedi sorusunun cevabı bağlamdadır (core/log.py)
            log.warning("reddedildi: %s %s %s", exc.code, request.method, request.url.path)
        return JSONResponse({"code": exc.code, "message": exc.message}, _STATUS[exc.kind])

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            {"field": ".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]), "message": e["msg"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            {"code": "validation_error", "message": "Gönderilen veri geçersiz.", "fields": fields}, 422
        )

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("beklenmeyen hata", exc_info=exc)  # ayrıntı cevaba yazılmaz
        return JSONResponse({"code": "internal_error", "message": "Beklenmeyen bir hata oluştu."}, 500)
