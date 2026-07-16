from enum import Enum


class ReadinessLevel(str, Enum):
    READY_NOW = "READY_NOW"
    READY_2_3_YEARS = "READY_2_3_YEARS"
    READY_3_PLUS_YEARS = "READY_3_PLUS_YEARS"


class NominationSource(str, Enum):
    DROPDOWN = "DROPDOWN"
    MANUAL = "MANUAL"


class UserRole(str, Enum):
    VIEWER = "VIEWER"
    CALIBRATION_EDITOR = "CALIBRATION_EDITOR"
    HR_ADMIN = "HR_ADMIN"
    SYSTEM_ADMIN = "SYSTEM_ADMIN"
