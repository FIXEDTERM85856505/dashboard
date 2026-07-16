from fastapi import APIRouter

from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.data_transfer import router as data_transfer_router
from app.api.v1.health import router as health_router
from app.api.v1.nominations import router as nominations_router
from app.api.v1.positions import router as positions_router
from app.api.v1.talents import router as talents_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(dashboard_router)
api_router.include_router(positions_router)
api_router.include_router(talents_router)
api_router.include_router(nominations_router)
api_router.include_router(data_transfer_router)
api_router.include_router(audit_router)
