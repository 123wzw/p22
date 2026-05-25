from fastapi import FastAPI

from app import models  # noqa: F401  让 SQLAlchemy 注册模型
from app.database import Base, engine
from app.routers import admin, bikes

Base.metadata.create_all(bind=engine)

app = FastAPI(title="共享单车电子围栏服务", version="1.0.0")

app.include_router(admin.router)
app.include_router(bikes.router)


@app.get("/health")
def health():
    return {"status": "ok"}
