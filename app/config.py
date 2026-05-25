from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/bike_geo"
    redis_url: str = "redis://localhost:6379/0"
    redis_geo_key: str = "bike:geo:fences"
    admin_token: str = "admin-secret-token"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
