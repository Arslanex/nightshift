"""
Hata kodu -> HTTP durumu: tek tablo. Gövde her yüzeyde {"error": "<kod>"}.
HTTP'den giren her akışın hata kodu burada olmalı (nightshift layout F8).
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errors import AppError

STATUS: dict[str, int] = {
    "email_taken": 409,
    "bad_credentials": 401,
    "no_session": 404,
}


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"error": exc.code}, status_code=STATUS.get(exc.code, 500))
