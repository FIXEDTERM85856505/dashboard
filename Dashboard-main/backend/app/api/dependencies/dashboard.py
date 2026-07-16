from typing import Annotated

from fastapi import Query

from app.services.dashboard_service import DashboardFilters


def get_dashboard_filters(
    q: Annotated[str | None, Query(max_length=160)] = None,
    division: Annotated[str | None, Query(max_length=50)] = None,
    function_name: Annotated[str | None, Query(max_length=80)] = None,
    location: Annotated[str | None, Query(max_length=80)] = None,
    vacancy_risk: bool | None = None,
) -> DashboardFilters:
    return DashboardFilters(
        q=q,
        division=division,
        function_name=function_name,
        location=location,
        vacancy_risk=vacancy_risk,
    )
