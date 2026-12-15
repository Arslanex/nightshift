"""İndirme uçları: girdi -> DownloadsService -> çıktı."""

from fastapi import APIRouter, Depends

from app.bootstrap import Container
from app.features.downloads.schema import DownloadIn
from app.interface.http.deps import container

router = APIRouter(prefix="/downloads")


@router.post("", status_code=201, operation_id="download_request")
async def request(data: DownloadIn, c: Container = Depends(container)):
    return await c.downloads.request(data)


@router.get("/{download_id}", operation_id="download_status")
async def status(download_id: str, c: Container = Depends(container)):
    return await c.downloads.get(download_id)


@router.post("/{download_id}/cancel", operation_id="download_cancel")
async def cancel(download_id: str, c: Container = Depends(container)):
    return await c.downloads.cancel(download_id)
