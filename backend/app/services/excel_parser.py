from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel
from openpyxl.worksheet.worksheet import Worksheet

from app.core.domain_errors import DomainInvalid


OVERVIEW_SHEET = "position overview"
DETAIL_SHEET = "position detail"


@dataclass(frozen=True)
class ParseIssue:
    sheet: str
    row: int
    code: str
    message: str
    entity_key: str = "workbook"


@dataclass
class ParsedRow:
    sheet: str
    row: int
    data: dict[str, object]


@dataclass
class ParsedWorkbook:
    positions: list[ParsedRow] = field(default_factory=list)
    incumbents: list[ParsedRow] = field(default_factory=list)
    details: list[ParsedRow] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)


class ExcelImportParser:
    overview_fields = (
        "position_code",
        "position_name",
        "position_level",
        "division",
        "function_name",
        "location",
        "vacancy_risk",
        "vacancy_triggers",
        "estimated_timeline",
        "incumbent_employee_ref",
        "incumbent_name",
    )
    detail_fields = (
        "position_code",
        "talent_employee_ref",
        "talent_name",
        "talent_division",
        "talent_function",
        "talent_location",
        "current_position_since",
        "readiness",
        "cross_gb",
        "nomination_note",
        "source_type",
        "manual_input",
    )
    incumbent_fields = (
        "position_code",
        "talent_employee_ref",
        "talent_name",
        "talent_division",
        "talent_function",
        "talent_location",
        "grade",
        "current_position_since",
        "retirement_countdown",
        "tenure_count",
        "performance",
        "tp_info",
        "tp_date",
        "cross_division",
        "cross_function",
        "international_experience",
        "leadership_experience",
        "project_experience",
        "movement_notes",
        "is_unstable",
        "key_to_retain",
    )
    overview_header_aliases = {
        "function": "function_name",
        "position": "position_name",
        "incumbent": "incumbent_name",
    }
    detail_header_aliases = {
        "division": "talent_division",
        "incumbent": "talent_name",
        "location": "talent_location",
        "in_current_position_since": "current_position_since",
        "tenure_count_year": "tenure_count",
        "tpinfo": "tp_info",
        "cross_division": "cross_division",
        "cross_function": "cross_function",
        "international": "international_experience",
        "leadership": "leadership_experience",
        "project": "project_experience",
        "notes": "movement_notes",
        "unstable": "is_unstable",
    }

    def __init__(self, max_rows: int, max_cell_length: int) -> None:
        self.max_rows = max_rows
        self.max_cell_length = max_cell_length

    def parse(self, content: bytes) -> ParsedWorkbook:
        self._validate_container(content)
        try:
            workbook = load_workbook(
                BytesIO(content),
                read_only=False,
                data_only=False,
                keep_links=False,
            )
        except (BadZipFile, KeyError, ValueError, OSError) as error:
            raise DomainInvalid(
                "EXCEL_WORKBOOK_INVALID", "无法读取 Excel 工作簿。"
            ) from error

        parsed = ParsedWorkbook()
        sheets = {
            self._normalize_sheet_name(name): workbook[name]
            for name in workbook.sheetnames
        }
        for required in (OVERVIEW_SHEET, DETAIL_SHEET):
            if required not in sheets:
                parsed.issues.append(
                    ParseIssue(
                        sheet=required,
                        row=0,
                        code="EXCEL_SHEET_MISSING",
                        message=f"缺少工作表：{required}。",
                    )
                )

        if OVERVIEW_SHEET in sheets:
            self._parse_overview(sheets[OVERVIEW_SHEET], parsed)
        if DETAIL_SHEET in sheets:
            self._parse_detail(sheets[DETAIL_SHEET], parsed)
        workbook.close()
        return parsed

    def _parse_overview(
        self,
        worksheet: Worksheet,
        parsed: ParsedWorkbook,
    ) -> None:
        headers = self._headers(worksheet, OVERVIEW_SHEET, parsed)
        if not self._require_headers(
            headers, ("position_code", "division"), OVERVIEW_SHEET, parsed
        ):
            return

        for row_number, values in self._data_rows(worksheet, headers, parsed):
            code = self._text(values.get("position_code"))
            division = self._text(values.get("division"))
            if not code:
                self._row_error(parsed, OVERVIEW_SHEET, row_number, "POSITION_CODE_REQUIRED", "岗位编码不能为空。")
                continue
            if self._contains_multiple_codes(code):
                self._row_error(parsed, OVERVIEW_SHEET, row_number, "MULTIPLE_POSITION_CODES", "一个单元格只能包含一个岗位编码。", code)
                continue
            if not division:
                self._row_error(parsed, OVERVIEW_SHEET, row_number, "POSITION_DIVISION_REQUIRED", "岗位 Division 不能为空。", code)
                continue
            try:
                normalized = {
                    "position_code": code.upper(),
                    "division": division,
                    "vacancy_risk": self._boolean(values.get("vacancy_risk"), default=False),
                }
            except ValueError:
                self._row_error(parsed, OVERVIEW_SHEET, row_number, "BOOLEAN_INVALID", "vacancy_risk 必须使用 Y/N 或等价布尔值。", code)
                continue
            for field_name in (
                "position_name",
                "position_level",
                "function_name",
                "location",
                "vacancy_triggers",
                "estimated_timeline",
                "incumbent_name",
            ):
                if value := self._text(values.get(field_name)):
                    normalized[field_name] = value
            if value := self._text(values.get("incumbent_employee_ref")):
                normalized["incumbent_employee_ref"] = value.upper()
            parsed.positions.append(
                ParsedRow(OVERVIEW_SHEET, row_number, normalized)
            )

    def _parse_detail(
        self,
        worksheet: Worksheet,
        parsed: ParsedWorkbook,
    ) -> None:
        headers = self._headers(worksheet, DETAIL_SHEET, parsed)
        if "readiness" not in headers and "talent_employee_ref" in headers:
            self._parse_incumbent_detail(worksheet, headers, parsed)
            return
        if not self._require_headers(
            headers, ("position_code", "readiness"), DETAIL_SHEET, parsed
        ):
            return

        for row_number, values in self._data_rows(worksheet, headers, parsed):
            code = self._text(values.get("position_code"))
            if not code:
                self._row_error(parsed, DETAIL_SHEET, row_number, "POSITION_CODE_REQUIRED", "岗位编码不能为空。")
                continue
            if self._contains_multiple_codes(code):
                self._row_error(parsed, DETAIL_SHEET, row_number, "MULTIPLE_POSITION_CODES", "一个单元格只能包含一个岗位编码。", code)
                continue
            try:
                readiness = self._readiness(values.get("readiness"))
                source_type = self._source_type(values.get("source_type"))
                cross_gb = self._boolean(values.get("cross_gb"), default=False)
                current_position_since = self._date(values.get("current_position_since"))
            except ValueError as error:
                self._row_error(parsed, DETAIL_SHEET, row_number, "DETAIL_VALUE_INVALID", str(error), code)
                continue

            normalized: dict[str, object] = {
                "position_code": code.upper(),
                "readiness": readiness,
                "source_type": source_type,
                "cross_gb": cross_gb,
            }
            text_fields = (
                "talent_name",
                "talent_division",
                "talent_function",
                "talent_location",
                "nomination_note",
                "manual_input",
            )
            for field_name in text_fields:
                if value := self._text(values.get(field_name)):
                    normalized[field_name] = value
            if value := self._text(values.get("talent_employee_ref")):
                normalized["talent_employee_ref"] = value.upper()
            if current_position_since is not None:
                normalized["current_position_since"] = current_position_since.isoformat()

            if source_type == "DROPDOWN":
                if "talent_employee_ref" not in normalized and "talent_name" not in normalized:
                    self._row_error(parsed, DETAIL_SHEET, row_number, "TALENT_IDENTITY_REQUIRED", "下拉人才必须提供内部唯一标识；仅有姓名时进入冲突处理。", code)
                    continue
            else:
                if "manual_input" not in normalized:
                    self._row_error(parsed, DETAIL_SHEET, row_number, "MANUAL_INPUT_REQUIRED", "手工提名必须提供候选人内容。", code)
                    continue
                if "nomination_note" not in normalized:
                    self._row_error(parsed, DETAIL_SHEET, row_number, "MANUAL_NOTE_REQUIRED", "手工提名必须提供原因或备注。", code)
                    continue
            parsed.details.append(ParsedRow(DETAIL_SHEET, row_number, normalized))

    def _parse_incumbent_detail(
        self,
        worksheet: Worksheet,
        headers: dict[str, int],
        parsed: ParsedWorkbook,
    ) -> None:
        if not self._require_headers(
            headers,
            ("position_code", "talent_employee_ref", "talent_name"),
            DETAIL_SHEET,
            parsed,
        ):
            return

        for row_number, values in self._data_rows(
            worksheet,
            headers,
            parsed,
            self.incumbent_fields,
        ):
            position_code = self._text(values.get("position_code")).upper()
            employee_ref = self._text(values.get("talent_employee_ref")).upper()
            talent_name = self._text(values.get("talent_name"))
            if not position_code or not employee_ref or not talent_name:
                self._row_error(
                    parsed,
                    DETAIL_SHEET,
                    row_number,
                    "INCUMBENT_IDENTITY_REQUIRED",
                    "position_code、talent_employee_ref 和 Incumbent 不能为空。",
                )
                continue
            try:
                current_position_since = self._date(
                    values.get("current_position_since")
                )
                tp_year = self._year(values.get("tp_date"))
                boolean_values = {
                    field_name: self._optional_boolean(values.get(field_name))
                    for field_name in (
                        "cross_division",
                        "cross_function",
                        "international_experience",
                        "leadership_experience",
                        "project_experience",
                        "is_unstable",
                        "key_to_retain",
                    )
                }
            except ValueError as error:
                self._row_error(
                    parsed,
                    DETAIL_SHEET,
                    row_number,
                    "INCUMBENT_VALUE_INVALID",
                    str(error),
                    position_code,
                )
                continue

            normalized: dict[str, object] = {
                "position_code": position_code,
                "talent_employee_ref": employee_ref,
                "talent_name": talent_name,
            }
            for field_name in (
                "talent_division",
                "talent_function",
                "talent_location",
                "grade",
                "retirement_countdown",
                "tenure_count",
                "performance",
                "tp_info",
                "movement_notes",
            ):
                if value := self._text(values.get(field_name)):
                    normalized[field_name] = value
            if current_position_since is not None:
                normalized["current_position_since"] = current_position_since.isoformat()
            if tp_year is not None:
                normalized["tp_year"] = tp_year
            for field_name, value in boolean_values.items():
                if value is not None:
                    normalized[field_name] = value
            parsed.incumbents.append(
                ParsedRow(DETAIL_SHEET, row_number, normalized)
            )

    def _headers(
        self,
        worksheet: Worksheet,
        sheet: str,
        parsed: ParsedWorkbook,
    ) -> dict[str, int]:
        headers: dict[str, int] = {}
        for column, cell in enumerate(worksheet[1], start=1):
            if cell.data_type == "f":
                self._row_error(parsed, sheet, 1, "EXCEL_FORMULA_FORBIDDEN", "表头不允许公式。")
                continue
            value = self._text(cell.value)
            if value:
                normalized = self._normalize_header(value)
                aliases = (
                    self.overview_header_aliases
                    if sheet == OVERVIEW_SHEET
                    else self.detail_header_aliases
                )
                headers[aliases.get(normalized, normalized)] = column
        return headers

    def _data_rows(
        self,
        worksheet: Worksheet,
        headers: dict[str, int],
        parsed: ParsedWorkbook,
        known_fields: tuple[str, ...] | None = None,
    ) -> list[tuple[int, dict[str, object]]]:
        rows: list[tuple[int, dict[str, object]]] = []
        if known_fields is None:
            known_fields = (
                self.overview_fields
                if self._normalize_sheet_name(worksheet.title) == OVERVIEW_SHEET
                else self.detail_fields
            )
        for row_number in range(2, worksheet.max_row + 1):
            raw_values: dict[str, object] = {}
            formula_found = any(
                cell.data_type == "f" for cell in worksheet[row_number]
            )
            cell_too_long = any(
                cell.value is not None
                and len(str(cell.value)) > self.max_cell_length
                for cell in worksheet[row_number]
            )
            for field_name in known_fields:
                column = headers.get(field_name)
                if column is None:
                    continue
                cell = worksheet.cell(row=row_number, column=column)
                value = cell.value
                raw_values[field_name] = value
            if all(value is None or self._text(value) == "" for value in raw_values.values()):
                continue
            if formula_found:
                self._row_error(parsed, worksheet.title, row_number, "EXCEL_FORMULA_FORBIDDEN", "导入单元格不允许公式。")
                continue
            if cell_too_long:
                self._row_error(parsed, worksheet.title, row_number, "EXCEL_CELL_TOO_LONG", "单元格内容超过允许长度。")
                continue
            rows.append((row_number, raw_values))
            if len(rows) > self.max_rows:
                raise DomainInvalid("EXCEL_ROW_LIMIT_EXCEEDED", "工作表数据行数超过限制。")
        return rows

    @staticmethod
    def _require_headers(
        headers: dict[str, int],
        required: tuple[str, ...],
        sheet: str,
        parsed: ParsedWorkbook,
    ) -> bool:
        missing = [name for name in required if name not in headers]
        if not missing:
            return True
        parsed.issues.append(
            ParseIssue(
                sheet=sheet,
                row=1,
                code="EXCEL_HEADER_MISSING",
                message=f"缺少必需列：{', '.join(missing)}。",
            )
        )
        return False

    def _validate_container(self, content: bytes) -> None:
        try:
            with ZipFile(BytesIO(content)) as archive:
                entries = archive.infolist()
                if sum(entry.file_size for entry in entries) > 50 * 1024 * 1024:
                    raise DomainInvalid("EXCEL_ARCHIVE_TOO_LARGE", "Excel 解压后内容超过限制。")
                lowered_names = {entry.filename.lower() for entry in entries}
                if "xl/vbaproject.bin" in lowered_names:
                    raise DomainInvalid("EXCEL_MACRO_FORBIDDEN", "不允许包含宏的工作簿。")
                if any(name.startswith("xl/externallinks/") for name in lowered_names):
                    raise DomainInvalid("EXCEL_EXTERNAL_LINK_FORBIDDEN", "不允许包含外部链接的工作簿。")
                for entry in entries:
                    if not entry.filename.lower().endswith(".rels"):
                        continue
                    relation_xml = archive.read(entry).decode("utf-8", errors="ignore")
                    if re.search(r"TargetMode\s*=\s*['\"]External['\"]", relation_xml, re.IGNORECASE):
                        raise DomainInvalid("EXCEL_EXTERNAL_LINK_FORBIDDEN", "不允许包含外部链接的工作簿。")
        except BadZipFile as error:
            raise DomainInvalid("EXCEL_WORKBOOK_INVALID", "上传文件不是有效的 .xlsx 工作簿。") from error

    @staticmethod
    def _normalize_sheet_name(value: str) -> str:
        return unicodedata.normalize("NFKC", value).strip().lower()

    @staticmethod
    def _normalize_header(value: str) -> str:
        normalized = unicodedata.normalize("NFKC", value).strip().lower()
        return re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")

    @staticmethod
    def _text(value: object) -> str:
        if value is None:
            return ""
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        normalized = unicodedata.normalize("NFKC", str(value))
        return (
            normalized.replace("“", '"')
            .replace("”", '"')
            .replace("‘", "'")
            .replace("’", "'")
            .strip()
        )

    @classmethod
    def _boolean(cls, value: object, default: bool) -> bool:
        text = cls._text(value).lower()
        if not text:
            return default
        if text in {"y", "yes", "true", "1", "是"}:
            return True
        if text in {"n", "no", "false", "0", "否"}:
            return False
        raise ValueError("布尔值格式无效。")

    @classmethod
    def _optional_boolean(cls, value: object) -> bool | None:
        if cls._text(value) == "":
            return None
        return cls._boolean(value, default=False)

    @classmethod
    def _readiness(cls, value: object) -> str:
        key = re.sub(r"[^a-z0-9+]+", "", cls._text(value).lower())
        mapping = {
            "readynow": "READY_NOW",
            "now": "READY_NOW",
            "01years": "READY_NOW",
            "ready23years": "READY_2_3_YEARS",
            "23years": "READY_2_3_YEARS",
            "ready3plusyears": "READY_3_PLUS_YEARS",
            "3+years": "READY_3_PLUS_YEARS",
            "3plusyears": "READY_3_PLUS_YEARS",
        }
        if key not in mapping:
            raise ValueError("readiness 格式无效。")
        return mapping[key]

    @classmethod
    def _source_type(cls, value: object) -> str:
        text = cls._text(value).lower()
        if not text or text in {"dropdown", "talent", "人才库"}:
            return "DROPDOWN"
        if text in {"manual", "手工"}:
            return "MANUAL"
        raise ValueError("source_type 格式无效。")

    @classmethod
    def _date(cls, value: object) -> date | None:
        if value is None or cls._text(value) == "":
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, (int, float)):
            converted = from_excel(value)
            return converted.date() if isinstance(converted, datetime) else converted
        text = cls._text(value)
        for pattern in ("%Y-%m-%d", "%Y/%m/%d", "%d.%m.%Y", "%m/%d/%Y"):
            try:
                return datetime.strptime(text, pattern).date()
            except ValueError:
                continue
        raise ValueError("current_position_since 日期格式无效。")

    @classmethod
    def _year(cls, value: object) -> int | None:
        if value is None or cls._text(value) == "":
            return None
        if isinstance(value, (datetime, date)):
            return value.year
        if isinstance(value, (int, float)) and 1900 <= int(value) <= 2100:
            return int(value)
        try:
            converted = cls._date(value)
        except ValueError as error:
            raise ValueError("TP Date 格式无效。") from error
        return converted.year if converted is not None else None

    @staticmethod
    def _contains_multiple_codes(value: str) -> bool:
        return any(separator in value for separator in (",", ";", "，", "；", "、", "\n"))

    @staticmethod
    def _row_error(
        parsed: ParsedWorkbook,
        sheet: str,
        row: int,
        code: str,
        message: str,
        entity_key: str = "row",
    ) -> None:
        parsed.issues.append(ParseIssue(sheet, row, code, message, entity_key))
