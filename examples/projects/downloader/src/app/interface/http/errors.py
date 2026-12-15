"""Hata kodu -> HTTP durumu: tek tablo. Gövde her yüzeyde {"error": "<kod>"} (frontend shared/api bunu okur)."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errors import AppError

STATUS = {
    "invalid_url": 422,
    "video_too_long": 422,
    "download_not_found": 404,
    "already_finished": 409,
    "media_not_found": 404,
}


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"error": exc.code}, status_code=STATUS.get(exc.code, 500))
