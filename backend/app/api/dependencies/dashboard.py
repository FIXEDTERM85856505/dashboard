from typing import Annotated

from fastapi import Query

from app.models.enums import ReadinessLevel
from app.services.dashboard_service import DashboardFilters


def get_dashboard_filters(
    q: Annotated[str | None, Query(max_length=160)] = None,
    position_level: Annotated[str | None, Query(max_length=40)] = None,
    division: Annotated[list[str] | None, Query()] = None,
    function_name: Annotated[list[str] | None, Query()] = None,
    location: Annotated[list[str] | None, Query()] = None,
    vacancy_risk: bool | None = None,
    readiness: ReadinessLevel | None = None,
    cross_gb: bool | None = None,
    cross_function: bool | None = None,
) -> DashboardFilters:
    return DashboardFilters(
        q=q,
        position_level=position_level,
        division=tuple(division or ()),
        function_name=tuple(function_name or ()),
        location=tuple(location or ()),
        vacancy_risk=vacancy_risk,
        readiness=readiness,
        cross_gb=cross_gb,
        cross_function=cross_function,
    )
