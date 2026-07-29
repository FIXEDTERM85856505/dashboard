from __future__ import annotations

from html import escape
from io import BytesIO
import re
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.domain_errors import DomainNotFound
from app.models.data_transfer import ExportEvent
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.models.talent_assessment import TalentAssessment
from app.schemas.calibration import CalibrationDetailRead
from app.services.audit_service import AuditService
from app.services.calibration_service import CalibrationService


CARD_BLUE = colors.HexColor("#4B97D1")
DARK_BLUE = colors.HexColor("#003B5C")
LIGHT_BLUE = colors.HexColor("#EEF6FB")
BORDER = colors.HexColor("#9CB5C5")
FONT_NAME = "STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(FONT_NAME))


class TalentCardPdfExportService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def export(
        self,
        talent_ids: list[UUID],
        year: int,
        actor: str,
        request_id: str,
        *,
        allow_unlinked: bool = False,
    ) -> tuple[bytes, int, UUID]:
        contexts = [
            (talent_id, self._primary_position(talent_id))
            for talent_id in talent_ids
        ]
        missing = [talent_id for talent_id, position in contexts if position is None]
        if missing and not allow_unlinked:
            raise DomainNotFound(
                "TALENT_CARD_CONTEXT_NOT_FOUND",
                "所选人员中存在没有有效岗位上下文的 Talent Card。",
            )

        archive_buffer = BytesIO()
        calibration_service = CalibrationService(self.session)
        with ZipFile(archive_buffer, "w", compression=ZIP_DEFLATED) as archive:
            for index, (talent_id, position) in enumerate(contexts, start=1):
                detail = (
                    calibration_service.get_incumbent_card(
                        position.id,
                        talent_id,
                        year,
                    )
                    if position is not None
                    else self._successor_pool_detail(
                        talent_id,
                        calibration_service,
                        year,
                    )
                )
                safe_code = re.sub(
                    r"[^A-Za-z0-9._-]+",
                    "-",
                    position.position_code if position is not None else (
                        detail.talent.successor_no or "successor"
                    ),
                ).strip("-") or "position"
                archive.writestr(
                    f"{index:03d}-{safe_code}-talent-card.pdf",
                    self._build_pdf(detail, year),
                )

        event = ExportEvent(
            filter_params={"format": "talent_card_pdf_zip", "year": year},
            row_count=len(contexts),
            created_by=actor,
        )
        try:
            self.session.add(event)
            self.session.flush()
            AuditService(self.session).record(
                "EXPORT_EVENT",
                event.id,
                "EXPORT",
                actor,
                request_id,
                {},
                {
                    "row_count": len(contexts),
                    "filter_params": event.filter_params,
                },
            )
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return archive_buffer.getvalue(), len(contexts), event.id

    def export_successor_pool(
        self,
        year: int,
        actor: str,
        request_id: str,
        talent_ids: list[UUID] | None = None,
    ) -> tuple[bytes, int, UUID]:
        statement = (
            select(Talent.id)
            .where(
                Talent.is_active.is_(True),
                Talent.successor_no.is_not(None),
            )
            .order_by(Talent.successor_no, Talent.id)
        )
        if talent_ids is not None:
            statement = statement.where(Talent.id.in_(talent_ids))
        selected_talent_ids = list(self.session.scalars(statement).all())
        if talent_ids is not None and len(selected_talent_ids) != len(talent_ids):
            raise DomainNotFound(
                "SUCCESSOR_POOL_TALENT_NOT_FOUND",
                "所选人员不属于当前 Successor Pool。",
            )
        return self.export(
            selected_talent_ids,
            year,
            actor,
            request_id,
            allow_unlinked=True,
        )

    def _successor_pool_detail(
        self,
        talent_id: UUID,
        calibration_service: CalibrationService,
        year: int,
    ) -> CalibrationDetailRead:
        talent = self.session.scalar(
            select(Talent).where(
                Talent.id == talent_id,
                Talent.is_active.is_(True),
            )
        )
        if talent is None:
            raise DomainNotFound("TALENT_NOT_FOUND", "人才不存在。")
        position_nomination = talent.position_nomination or "Talent Pool"
        position = Position(
            id=uuid4(),
            position_code=position_nomination,
            position_name=position_nomination,
            division=talent.division or "—",
            function_name=talent.function_name,
            location=talent.location,
            version=1,
        )
        return calibration_service._detail_read(
            position,
            talent,
            [],
            self.session.get(TalentAssessment, talent_id),
            None,
            year,
        )

    def _primary_position(self, talent_id: UUID) -> Position | None:
        talent_exists = self.session.scalar(
            select(Talent.id).where(
                Talent.id == talent_id,
                Talent.is_active.is_(True),
            )
        )
        if talent_exists is None:
            return None

        incumbent_position = self.session.scalar(
            select(Position)
            .where(
                Position.incumbent_talent_id == talent_id,
                Position.is_active.is_(True),
            )
            .order_by(Position.position_code, Position.id)
            .limit(1)
        )
        if incumbent_position is not None:
            return incumbent_position

        return self.session.scalar(
            select(Position)
            .join(Nomination, Nomination.position_id == Position.id)
            .where(
                Nomination.talent_id == talent_id,
                Nomination.is_deleted.is_(False),
                Position.is_active.is_(True),
            )
            .order_by(Position.position_code, Position.id)
            .limit(1)
        )

    @staticmethod
    def _build_pdf(detail: CalibrationDetailRead, year: int) -> bytes:
        output = BytesIO()
        document = SimpleDocTemplate(
            output,
            pagesize=landscape(A4),
            leftMargin=10 * mm,
            rightMargin=10 * mm,
            topMargin=9 * mm,
            bottomMargin=9 * mm,
            title="Talent Card",
            author="SPL Dashboard",
        )
        styles = TalentCardPdfExportService._styles()
        story: list[object] = [
            Paragraph("Talent Card", styles["title"]),
            Paragraph(
                TalentCardPdfExportService._text(
                    f"{detail.talent.display_name} · "
                    f"{detail.position.position_code} · "
                    f"{detail.position.position_name or 'Unnamed position'}"
                ),
                styles["context"],
            ),
            Spacer(1, 3 * mm),
        ]

        story.append(
            TalentCardPdfExportService._table(
                [
                    [
                        "Position Nomination",
                        f"{year} ready for {detail.position.position_name or detail.position.position_code}",
                        "Division",
                        detail.position.division,
                        "Function",
                        detail.position.function_name or "—",
                        detail.talent.successor_no or "—",
                    ]
                ],
                [38 * mm, 70 * mm, 30 * mm, 35 * mm, 28 * mm, 43 * mm, 24 * mm],
                styles,
                header_columns={0, 2, 4},
            )
        )
        story.append(Spacer(1, 3 * mm))

        profile_rows = [
            ["Talent profile", ""],
            ["Name", detail.talent.display_name],
            ["Salary grade", detail.talent.grade or "—"],
            ["Talent division / function", " / ".join(filter(None, [detail.talent.division, detail.talent.function_name])) or "—"],
            ["Talent location", detail.talent.location or "—"],
            ["Key to retain", TalentCardPdfExportService._yes_no(detail.talent.key_to_retain)],
            ["Position Information", ""],
            ["Position name", detail.position.position_name or "—"],
            ["Position level", detail.position.position_level or "—"],
            ["Position division / function", " / ".join(filter(None, [detail.position.division, detail.position.function_name])) or "—"],
            ["Position location", detail.position.location or "—"],
            ["Position since", str(detail.talent.current_position_since or "—")],
            ["Span of control", str(detail.position.span_of_control if detail.position.span_of_control is not None else "—")],
            ["Seniority", detail.talent.tenure_count or "—"],
        ]
        working_history = TalentCardPdfExportService._table(
            [
                ["Working History"],
                [detail.talent.working_history or "—"],
            ],
            [163 * mm],
            styles,
            banner_rows={0},
        )
        comments_rows = [
            ["SPL Comment", ""],
            ["Competency & Leadership", detail.assessment.competency_leadership or "—"],
            ["Potential & Willingness", detail.assessment.potential_willingness or "—"],
            ["Career Element Notes", detail.assessment.movement_notes or "—"],
        ]
        profile = TalentCardPdfExportService._table(
            profile_rows,
            [42 * mm, 55 * mm],
            styles,
            banner_rows={0, 6},
        )
        comments = TalentCardPdfExportService._table(
            comments_rows,
            [48 * mm, 115 * mm],
            styles,
            banner_rows={0},
        )
        detail_stack = Table(
            [[working_history], [Spacer(1, 2 * mm)], [comments]],
            colWidths=[163 * mm],
            style=TableStyle([
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]),
        )
        story.append(
            Table(
                [[profile, detail_stack]],
                colWidths=[101 * mm, 167 * mm],
                style=TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]),
            )
        )
        story.append(Spacer(1, 3 * mm))

        career = [
            ("Cross-Division", detail.assessment.cross_division),
            ("Cross-Function", detail.assessment.cross_function),
            ("International", detail.assessment.international_experience),
            ("Leadership", detail.assessment.leadership_experience),
            ("Project", detail.assessment.project_experience),
        ]
        story.append(
            TalentCardPdfExportService._table(
                [["Career Elements"] * 5, *[[label for label, _ in career], [TalentCardPdfExportService._yes_no(value) for _, value in career]]],
                [53.6 * mm] * 5,
                styles,
                banner_rows={0},
                centered=True,
            )
        )
        story.append(Spacer(1, 3 * mm))

        check_rows = [
            [check.label for check in detail.checks],
            [check.status.replace("_", " ").title() for check in detail.checks],
        ]
        story.append(
            TalentCardPdfExportService._table(
                [["Talent checks"] * max(1, len(detail.checks)), *check_rows],
                [268 * mm / max(1, len(detail.checks))] * max(1, len(detail.checks)),
                styles,
                banner_rows={0},
                centered=True,
            )
        )
        story.append(Spacer(1, 3 * mm))

        tracking_rows: list[list[str]] = [[
            "Readiness Level",
            "Successor for Position",
            "Next Step Development",
            "Cross-GB",
            "Cross-function",
            "Year of Movement",
            "Follow Up Action",
            "Responsible",
            "Tracking Time",
        ]]
        labels = {
            "READY_NOW": "Ready-Now",
            "READY_2_3_YEARS": "2–3 yrs ready",
            "READY_3_PLUS_YEARS": "3yrs+ ready",
        }
        for row in detail.meeting_result.readiness_tracking:
            assignments = [
                item for item in detail.talent_nominations
                if (
                    item.id == row.nomination_id
                    if row.nomination_id is not None
                    else item.readiness == row.readiness
                )
            ]
            tracking_rows.append([
                labels[row.readiness.value],
                "\n".join(
                    item.position_name or item.position_code
                    for item in assignments
                ) or "—",
                row.next_step_development or "—",
                "\n".join(TalentCardPdfExportService._yes_no(item.cross_gb) for item in assignments) or "—",
                "\n".join(TalentCardPdfExportService._yes_no(item.cross_function) for item in assignments) or "—",
                row.movement_year or "—",
                row.follow_up_action or "—",
                row.responsible or "—",
                row.tracking_time or "—",
            ])
        story.append(
            TalentCardPdfExportService._table(
                tracking_rows,
                [25 * mm, 43 * mm, 52 * mm, 19 * mm, 22 * mm, 26 * mm, 38 * mm, 23 * mm, 20 * mm],
                styles,
                header_rows={0},
            )
        )

        document.build(story)
        return output.getvalue()

    @staticmethod
    def _styles() -> dict[str, ParagraphStyle]:
        base = getSampleStyleSheet()
        return {
            "title": ParagraphStyle(
                "TalentCardTitle",
                parent=base["Title"],
                fontName=FONT_NAME,
                fontSize=18,
                leading=21,
                textColor=DARK_BLUE,
                alignment=TA_LEFT,
            ),
            "context": ParagraphStyle(
                "TalentCardContext",
                parent=base["Normal"],
                fontName=FONT_NAME,
                fontSize=8,
                leading=10,
                textColor=colors.HexColor("#52646F"),
            ),
            "cell": ParagraphStyle(
                "TalentCardCell",
                parent=base["Normal"],
                fontName=FONT_NAME,
                fontSize=7,
                leading=9,
                textColor=colors.HexColor("#111111"),
                wordWrap="CJK",
            ),
            "cell_center": ParagraphStyle(
                "TalentCardCellCenter",
                parent=base["Normal"],
                fontName=FONT_NAME,
                fontSize=7,
                leading=9,
                textColor=colors.HexColor("#111111"),
                alignment=TA_CENTER,
                wordWrap="CJK",
            ),
        }

    @staticmethod
    def _table(
        rows: list[list[str]],
        widths: list[float],
        styles: dict[str, ParagraphStyle],
        *,
        banner_rows: set[int] | None = None,
        header_rows: set[int] | None = None,
        header_columns: set[int] | None = None,
        centered: bool = False,
    ) -> Table:
        banner_rows = banner_rows or set()
        header_rows = header_rows or set()
        header_columns = header_columns or set()
        paragraph_style = styles["cell_center"] if centered else styles["cell"]
        data = [
            [
                Paragraph(
                    TalentCardPdfExportService._text(value),
                    paragraph_style,
                )
                for value in row
            ]
            for row in rows
        ]
        table = Table(data, colWidths=widths, repeatRows=1 if header_rows else 0)
        commands: list[tuple[object, ...]] = [
            ("GRID", (0, 0), (-1, -1), 0.45, BORDER),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
        for row_index in banner_rows:
            commands.extend([
                ("BACKGROUND", (0, row_index), (-1, row_index), CARD_BLUE),
                ("SPAN", (0, row_index), (-1, row_index)),
                ("ALIGN", (0, row_index), (-1, row_index), "CENTER"),
            ])
        for row_index in header_rows:
            commands.extend([
                ("BACKGROUND", (0, row_index), (-1, row_index), CARD_BLUE),
                ("ALIGN", (0, row_index), (-1, row_index), "CENTER"),
            ])
        for column_index in header_columns:
            commands.append(("BACKGROUND", (column_index, 0), (column_index, -1), LIGHT_BLUE))
        table.setStyle(TableStyle(commands))
        return table

    @staticmethod
    def _text(value: object) -> str:
        normalized = str(value).replace("\n", "<br/>")
        return escape(normalized, quote=False).replace("&lt;br/&gt;", "<br/>")

    @staticmethod
    def _yes_no(value: bool | None) -> str:
        if value is None:
            return "—"
        return "Yes" if value else "No"
