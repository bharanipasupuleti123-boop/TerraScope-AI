from fastapi import APIRouter

from app.api.routes import analyses, config, earth_engine, health, satellite

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(config.router)
api_router.include_router(earth_engine.router)
api_router.include_router(satellite.router)
api_router.include_router(analyses.router)
