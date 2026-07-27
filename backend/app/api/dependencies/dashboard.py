from typing import Annotated

from fastapi import Query

from app.models.enums import ReadinessLevel
from app.services.dashboard_service import DashboardFilters


def get_dashboard_filters(
    q: Annotated[str | None, Query(max_length=160)] = None,
    position_level: Annotated[str | None, Query(max_length=40)] = None,
    division: Annotated[str | None, Query(max_length=50)] = None,
    function_name: Annotated[str | None, Query(max_length=80)] = None,
    location: Annotated[str | None, Query(max_length=80)] = None,
    vacancy_risk: bool | None = None,
    readiness: ReadinessLevel | None = None,
    cross_gb: bool | None = None,
    cross_function: bool | None = None,
) -> DashboardFilters:
    return DashboardFilters(
        q=q,
        position_level=position_level,
        division=division,
        function_name=function_name,
        location=location,
        vacancy_risk=vacancy_risk,
        readiness=readiness,
        cross_gb=cross_gb,
        cross_function=cross_function,
    )
