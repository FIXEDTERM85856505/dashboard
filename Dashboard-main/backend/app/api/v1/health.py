from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": HealthResponse}},
)
def health_check(db: Session = Depends(get_db)) -> HealthResponse | JSONResponse:
    """检查应用存活状态和数据库只读连接。"""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        payload = HealthResponse(
            status="degraded",
            application="ok",
            database="unavailable",
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )

    return HealthResponse(status="ok", application="ok", database="ok")
