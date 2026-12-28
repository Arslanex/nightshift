from fastapi import APIRouter

from app.interface.http.deps import Uow

router = APIRouter(tags=["health"])


@router.get("/health", include_in_schema=False)
async def health(uow: Uow) -> dict[str, str]:
    """Uygulama ayakta ve veritabanına ulaşıyor. Kapsayıcı denetimi ve dışarıdaki izleme buna bakar."""
    async with uow:
        await uow.ping()
    return {"status": "ok"}
