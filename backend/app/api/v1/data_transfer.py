from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies.access import get_request_id, require_hr_admin
from app.api.dependencies.dashboard import get_dashboard_filters
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.data_transfer import (
    ExcelCommitRequest,
    ExcelCommitResponse,
    ExcelPreviewResponse,
)
from app.schemas.talents import TalentCardPdfExportRequest
from app.services.dashboard_service import DashboardFilters
from app.services.data_transfer_service import DataTransferService
from app.services.auth_service import AuthContext
from app.services.talent_card_pdf_service import TalentCardPdfExportService

router = APIRouter(tags=["data-transfer"])


@router.post("/import/excel/preview", response_model=ExcelPreviewResponse)
async def preview_excel(
    file: Annotated[UploadFile, File()],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
) -> ExcelPreviewResponse:
    # 多读一个字节即可判断超限，避免无界读取上传内容。
    content = await file.read(settings.excel_max_file_bytes + 1)
    await file.close()
    return DataTransferService(db, settings).preview_excel(
        content,
        file.filename,
        current_user.actor,
    )


@router.post("/import/excel/commit", response_model=ExcelCommitResponse)
def commit_excel(
    payload: ExcelCommitRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> ExcelCommitResponse:
    return DataTransferService(db, settings).commit_excel(
        payload.preview_token,
        payload.file_sha256,
        request_id,
    )


@router.get("/export/excel")
def export_excel(
    filters: Annotated[DashboardFilters, Depends(get_dashboard_filters)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> StreamingResponse:
    content, row_count, event_id = DataTransferService(db, settings).export_excel(
        filters,
        current_user.actor,
        request_id,
    )
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="spl-dashboard-export.xlsx"',
            "X-Export-Row-Count": str(row_count),
            "X-Export-Event-Id": str(event_id),
        },
    )


@router.get("/export/meeting-dashboard/excel")
def export_meeting_dashboard_excel(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> StreamingResponse:
    content, row_count, event_id = DataTransferService(
        db, settings
    ).export_meeting_dashboard_excel(
        current_user.actor,
        request_id,
    )
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": (
                'attachment; filename="meeting-dashboard-export.xlsx"'
            ),
            "X-Export-Row-Count": str(row_count),
            "X-Export-Event-Id": str(event_id),
        },
    )


@router.get("/export/position-incumbent/excel")
def export_position_incumbent_excel(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> StreamingResponse:
    content, row_count, event_id = DataTransferService(
        db, settings
    ).export_position_incumbent_excel(
        current_user.actor,
        request_id,
    )
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": (
                'attachment; filename="position-incumbent-export.xlsx"'
            ),
            "X-Export-Row-Count": str(row_count),
            "X-Export-Event-Id": str(event_id),
        },
    )


@router.post("/export/talent-cards/pdf")
def export_talent_card_pdfs(
    payload: TalentCardPdfExportRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> StreamingResponse:
    content, row_count, event_id = TalentCardPdfExportService(db).export(
        payload.talent_ids,
        payload.year,
        current_user.actor,
        request_id,
    )
    return StreamingResponse(
        BytesIO(content),
        media_type="application/zip",
        headers={
            "Content-Disposition": (
                f'attachment; filename="talent-cards-{payload.year}.zip"'
            ),
            "X-Export-Row-Count": str(row_count),
            "X-Export-Event-Id": str(event_id),
        },
    )


@router.post("/export/successor-pool/talent-cards/pdf")
def export_successor_pool_talent_card_pdfs(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
    year: Annotated[int, Query(ge=2000, le=2100)] = 2027,
    payload: TalentCardPdfExportRequest | None = None,
) -> StreamingResponse:
    if payload is not None:
        year = payload.year
    content, row_count, event_id = TalentCardPdfExportService(db).export_successor_pool(
        year,
        current_user.actor,
        request_id,
        payload.talent_ids if payload is not None else None,
    )
    return StreamingResponse(
        BytesIO(content),
        media_type="application/zip",
        headers={
            "Content-Disposition": (
                f'attachment; filename="successor-pool-talent-cards-{year}.zip"'
            ),
            "X-Export-Row-Count": str(row_count),
            "X-Export-Event-Id": str(event_id),
        },
    )
