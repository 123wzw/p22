from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Bike
from app.redis_store import GeoFenceStore
from app.schemas import BikeLocationReport, BikeLocationResponse

router = APIRouter(prefix="/bikes", tags=["bikes"])


def _get_store() -> GeoFenceStore:
    return GeoFenceStore()


@router.post("/report", response_model=BikeLocationResponse)
def report_location(
    payload: BikeLocationReport,
    db: Session = Depends(get_db),
    store: GeoFenceStore = Depends(_get_store),
):
    bike = (
        db.query(Bike)
        .filter(Bike.bike_no == payload.bike_no)
        .with_for_update()
        .first()
    )
    if bike is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="单车不存在")

    all_fences = store.get_all_fences()
    in_any_fence, matched_fence = store.batch_is_inside_any(
        payload.lng, payload.lat, all_fences
    )

    bike.last_lng = payload.lng
    bike.last_lat = payload.lat
    bike.updated_at = datetime.utcnow()

    was_in_fence = bool(bike.in_fence)
    bike.in_fence = in_any_fence

    if not in_any_fence:
        if was_in_fence or (bike.violation_count or 0) == 0:
            bike.violation_count = (bike.violation_count or 0) + 1
        message = "违规停车：单车不在任一电子围栏内"
    else:
        message = f"正常停车：当前位于围栏 {matched_fence} 内"

    db.commit()
    db.refresh(bike)

    return BikeLocationResponse(
        bike_no=bike.bike_no,
        lng=payload.lng,
        lat=payload.lat,
        in_fence=in_any_fence,
        message=message,
        violation_count=bike.violation_count or 0,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_bike(bike_no: str, model: str | None = None, db: Session = Depends(get_db)):
    exists = db.query(Bike).filter(Bike.bike_no == bike_no).first()
    if exists:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="单车编号已存在")
    bike = Bike(bike_no=bike_no, model=model)
    db.add(bike)
    db.commit()
    db.refresh(bike)
    return {"id": bike.id, "bike_no": bike.bike_no, "model": bike.model}
