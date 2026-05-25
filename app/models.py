from datetime import datetime

from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean

from app.database import Base


class Bike(Base):
    __tablename__ = "bikes"

    id = Column(Integer, primary_key=True, index=True)
    bike_no = Column(String(32), unique=True, nullable=False, index=True)
    model = Column(String(64), nullable=True)
    last_lng = Column(Float, nullable=True)
    last_lat = Column(Float, nullable=True)
    in_fence = Column(Boolean, default=True)
    violation_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
