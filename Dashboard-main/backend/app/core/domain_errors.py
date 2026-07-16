from sqlalchemy.exc import IntegrityError


class DomainError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class DomainConflict(DomainError):
    def __init__(
        self,
        code: str,
        message: str,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(code=code, message=message, status_code=409, details=details)


class DomainUnauthorized(DomainError):
    def __init__(self, code: str = "AUTHENTICATION_REQUIRED", message: str = "需要登录。") -> None:
        super().__init__(code=code, message=message, status_code=401)


class DomainVersionConflict(DomainConflict):
    def __init__(self, latest: dict[str, object]) -> None:
        super().__init__(
            code="VERSION_CONFLICT",
            message="数据已被其他编辑者更新，请刷新后重试。",
            details={"latest": latest},
        )


class DomainNotFound(DomainError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code=code, message=message, status_code=404)


class DomainForbidden(DomainError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code=code, message=message, status_code=403)


class DomainInvalid(DomainError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code=code, message=message, status_code=422)


CONSTRAINT_ERRORS = {
    "uq_position_position_code": (
        "POSITION_CODE_EXISTS",
        "岗位编码已存在。",
    ),
    "uq_talent_employee_ref": (
        "TALENT_EMPLOYEE_REF_EXISTS",
        "人才唯一引用已存在。",
    ),
    "uq_nomination_position_talent_readiness": (
        "NOMINATION_DUPLICATE",
        "该人才已存在相同岗位和成熟度的提名。",
    ),
    "uq_calibration_position_talent_year": (
        "CALIBRATION_RESULT_DUPLICATE",
        "该岗位人才年度的校准结果已存在。",
    ),
    "ck_nomination_source_fields": (
        "NOMINATION_SOURCE_INVALID",
        "提名来源与人才或手工输入不匹配。",
    ),
    "ck_calibration_result_year_range": (
        "CALIBRATION_YEAR_INVALID",
        "校准年度超出允许范围。",
    ),
}


def translate_integrity_error(error: IntegrityError) -> DomainConflict:
    diagnostic = getattr(error.orig, "diag", None)
    constraint_name = getattr(diagnostic, "constraint_name", None)
    code, message = CONSTRAINT_ERRORS.get(
        constraint_name,
        ("DATA_CONSTRAINT_VIOLATION", "数据不满足完整性约束。"),
    )
    return DomainConflict(code=code, message=message)
