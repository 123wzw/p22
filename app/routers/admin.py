from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.config import settings
from app.redis_store import GeoFenceStore
from app.schemas import FenceCreate, FenceResponse

router = APIRouter(prefix="/admin", tags=["admin"])


def _require_admin(x_admin_token: str = Header(...)) -> None:
    if x_admin_token != settings.admin_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="非法的管理员令牌")


def _get_store() -> GeoFenceStore:
    return GeoFenceStore()


@router.post("/fences", response_model=FenceResponse, dependencies=[Depends(_require_admin)])
def upload_fence(payload: FenceCreate, store: GeoFenceStore = Depends(_get_store)):
    polygon = [(p.lng, p.lat) for p in payload.polygon]
    if polygon[0] != polygon[-1]:
        polygon.append(polygon[0])

    overlapped = store.detect_overlaps(polygon, exclude_fence_id=payload.fence_id)
    if overlapped:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "新围栏与已有围栏存在重叠区域",
                "overlapped_fence_ids": overlapped,
            },
        )

    geohashes = store.save_fence(payload.fence_id, polygon)
    return FenceResponse(fence_id=payload.fence_id, geohashes=geohashes)


@router.delete("/fences/{fence_id}", dependencies=[Depends(_require_admin)])
def remove_fence(fence_id: str, store: GeoFenceStore = Depends(_get_store)):
    store.delete_fence(fence_id)
    return {"fence_id": fence_id, "deleted": True}


@router.get("/fences", dependencies=[Depends(_require_admin)])
def list_fences(store: GeoFenceStore = Depends(_get_store)):
    return {"fence_ids": store.list_fence_ids()}
