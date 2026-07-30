from collections.abc import Callable
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import engine
from app.main import app
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.repositories.unit_of_work import UnitOfWork


def seed_dashboard(session_factory: sessionmaker[Session]) -> dict[str, str]:
    with UnitOfWork(session_factory) as unit_of_work:
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")

        incumbent = unit_of_work.talents.add(
            Talent(
                employee_ref="TEST-INCUMBENT-SECRET",
                display_name="示例现任甲",
                division="AAA",
            )
        )
        successor = unit_of_work.talents.add(
            Talent(
                employee_ref="TEST-SUCCESSOR-SECRET",
                display_name="示例人才乙",
                successor_no="S1",
                division="BBB",
            )
        )
        unit_of_work.session.flush()

        first = unit_of_work.positions.add(
            Position(
                position_code="AAA/POSITION-001",
                position_name="Alpha Engineering Lead",
                position_level="L1",
                division="AAA",
                function_name="Engineering",
                location="CN",
                incumbent_talent_id=incumbent.id,
                vacancy_risk=True,
            )
        )
        second = unit_of_work.positions.add(
            Position(
                position_code="BBB/POSITION-002",
                position_name="Beta Sales Lead",
                position_level="L2",
                division="BBB",
                function_name="Sales",
                location="DE",
                incumbent_name_snapshot="示例现任快照",
                vacancy_risk=False,
            )
        )
        unit_of_work.positions.add(
            Position(
                position_code="ZZZ/INACTIVE",
                division="ZZZ",
                is_active=False,
            )
        )
        unit_of_work.session.flush()

        unit_of_work.nominations.add(
            Nomination(
                position_id=first.id,
                talent_id=successor.id,
                readiness=ReadinessLevel.READY_NOW,
                source_type=NominationSource.DROPDOWN,
                cross_gb=True,
                cross_function=True,
                created_by="test-user",
                updated_by="test-user",
            )
        )
        unit_of_work.nominations.add(
            Nomination(
                position_id=first.id,
                readiness=ReadinessLevel.READY_2_3_YEARS,
                source_type=NominationSource.MANUAL,
                manual_input="示例手工候选人",
                created_by="test-user",
                updated_by="test-user",
            )
        )
        unit_of_work.nominations.add(
            Nomination(
                position_id=second.id,
                readiness=ReadinessLevel.READY_3_PLUS_YEARS,
                source_type=NominationSource.MANUAL,
                manual_input="示例长期候选人",
                created_by="test-user",
                updated_by="test-user",
            )
        )

        return {
            "first_id": str(first.id),
            "second_id": str(second.id),
            "incumbent_id": str(incumbent.id),
        }


def test_position_list_is_stable_paginated_and_minimized(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_dashboard(session_factory)

    with TestClient(app) as client:
        response = client.get("/api/v1/positions?page=1&page_size=1")

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 2
    assert payload["total_pages"] == 2
    assert payload["items"][0]["position_code"] == "AAA/POSITION-001"
    assert payload["items"][0]["position_level"] == "L1"
    assert payload["items"][0]["version"] == 1
    assert payload["items"][0]["incumbent_talent_id"] == context["incumbent_id"]
    assert payload["items"][0]["incumbent_name"] == "示例现任甲"
    assert payload["items"][0]["nominations"]["ready_now"][0]["display_name"] == "示例人才乙"
    assert "TEST-INCUMBENT-SECRET" not in response.text
    assert "TEST-SUCCESSOR-SECRET" not in response.text


def test_combined_filters_and_incumbent_keyword_use_same_position_scope(
    session_factory: sessionmaker[Session],
) -> None:
    seed_dashboard(session_factory)

    with TestClient(app) as client:
        response = client.get(
            "/api/v1/positions",
            params={
                "q": "示例现任甲",
                "position_level": "l1",
                "division": "aaa",
                "function_name": "engineering",
                "location": "cn",
                "vacancy_risk": "true",
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["position_code"] == "AAA/POSITION-001"


def test_readiness_filter_returns_positions_with_saved_horizon_nominations(
    session_factory: sessionmaker[Session],
) -> None:
    seed_dashboard(session_factory)

    with TestClient(app) as client:
        medium_term = client.get(
            "/api/v1/positions",
            params={"readiness": "READY_2_3_YEARS"},
        )
        long_term = client.get(
            "/api/v1/positions",
            params={"readiness": "READY_3_PLUS_YEARS"},
        )

    assert medium_term.status_code == long_term.status_code == 200
    assert [item["position_code"] for item in medium_term.json()["items"]] == [
        "AAA/POSITION-001"
    ]
    assert [item["position_code"] for item in long_term.json()["items"]] == [
        "BBB/POSITION-002"
    ]

def test_cross_flag_filters_use_each_position_nomination(
    session_factory: sessionmaker[Session],
) -> None:
    seed_dashboard(session_factory)

    with TestClient(app) as client:
        cross_gb = client.get("/api/v1/positions", params={"cross_gb": "true"})
        cross_function = client.get("/api/v1/positions", params={"cross_function": "true"})

    assert cross_gb.status_code == cross_function.status_code == 200
    assert [item["position_code"] for item in cross_gb.json()["items"]] == [
        "AAA/POSITION-001"
    ]
    assert [item["position_code"] for item in cross_function.json()["items"]] == [
        "AAA/POSITION-001"
    ]


def test_repeated_dimension_filters_match_any_selected_value(
    session_factory: sessionmaker[Session],
) -> None:
    seed_dashboard(session_factory)

    with TestClient(app) as client:
        response = client.get(
            "/api/v1/positions",
            params=[
                ("division", "AAA"),
                ("division", "BBB"),
                ("function_name", "Engineering"),
                ("function_name", "Sales"),
                ("location", "CN"),
                ("location", "DE"),
            ],
        )
        summary = client.get(
            "/api/v1/dashboard/summary",
            params=[("division", "AAA"), ("division", "BBB")],
        )

    assert response.status_code == summary.status_code == 200
    assert response.json()["total"] == 2
    assert summary.json()["total_positions"] == 2


def test_summary_matches_filtered_position_set(
    session_factory: sessionmaker[Session],
) -> None:
    seed_dashboard(session_factory)

    with TestClient(app) as client:
        response = client.get("/api/v1/dashboard/summary?division=AAA")

    assert response.status_code == 200
    assert response.json() == {
        "total_successors": 2,
        "total_positions": 1,
        "positions_with_two_successors": 1,
        "positions_with_two_successors_percentage": 100.0,
        "positions_with_ready_now_successor": 1,
        "positions_with_ready_now_successor_percentage": 100.0,
        "positions_with_cross_gb_successor": 1,
        "positions_with_cross_gb_successor_percentage": 100.0,
    }


def test_summary_counts_each_successor_once_across_positions(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_dashboard(session_factory)
    with session_factory() as session:
        successor = session.scalar(
            select(Talent).where(Talent.successor_no == "S1")
        )
        assert successor is not None
        session.add_all([
            Nomination(
                position_id=UUID(context["second_id"]),
                talent_id=successor.id,
                readiness=ReadinessLevel.READY_NOW,
                source_type=NominationSource.DROPDOWN,
                created_by="test-user",
                updated_by="test-user",
            ),
            Nomination(
                position_id=UUID(context["second_id"]),
                readiness=ReadinessLevel.READY_2_3_YEARS,
                source_type=NominationSource.MANUAL,
                manual_input="  示例手工候选人  ",
                created_by="test-user",
                updated_by="test-user",
            ),
        ])
        session.commit()

    with TestClient(app) as client:
        all_positions = client.get("/api/v1/dashboard/summary")
        first_position = client.get("/api/v1/dashboard/summary?division=AAA")
        second_position = client.get("/api/v1/dashboard/summary?division=BBB")

    assert (
        all_positions.status_code
        == first_position.status_code
        == second_position.status_code
        == 200
    )
    assert all_positions.json()["total_successors"] == 3
    assert first_position.json()["total_successors"] == 2
    assert second_position.json()["total_successors"] == 3


def test_position_list_returns_empty_page_for_no_match(
    session_factory: sessionmaker[Session],
) -> None:
    seed_dashboard(session_factory)

    with TestClient(app) as client:
        response = client.get("/api/v1/positions?division=NONE")

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0
    assert response.json()["total_pages"] == 0


def test_position_flag_can_be_toggled_and_rejects_a_stale_version(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_dashboard(session_factory)

    with TestClient(app) as client:
        initial = client.get(f"/api/v1/positions/{context['first_id']}")
        initial_payload = initial.json()
        updated = client.patch(
            f"/api/v1/positions/{context['first_id']}/flag",
            json={
                "vacancy_risk": False,
                "version": initial_payload["version"],
            },
        )
        stale = client.patch(
            f"/api/v1/positions/{context['first_id']}/flag",
            json={
                "vacancy_risk": True,
                "version": initial_payload["version"],
            },
        )
        refreshed = client.get(f"/api/v1/positions/{context['first_id']}")

    assert initial.status_code == 200
    assert updated.status_code == 200
    assert updated.json()["vacancy_risk"] is False
    assert updated.json()["version"] == initial_payload["version"] + 1
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    assert refreshed.json()["vacancy_risk"] is False
    with session_factory() as session:
        position = session.get(Position, UUID(context["first_id"]))
        assert position is not None
        assert position.vacancy_risk is False


def test_position_detail_returns_stable_not_found_error(
    session_factory: sessionmaker[Session],
) -> None:
    del session_factory
    with TestClient(app) as client:
        response = client.get(f"/api/v1/positions/{uuid4()}")

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "POSITION_NOT_FOUND", "message": "岗位不存在。"}
    }


def test_invalid_pagination_uses_validation_error_envelope(
    session_factory: sessionmaker[Session],
) -> None:
    del session_factory
    with TestClient(app) as client:
        response = client.get("/api/v1/positions?page=0&page_size=101")

    assert response.status_code == 422
    assert response.json() == {
        "error": {"code": "VALIDATION_ERROR", "message": "请求数据无效。"}
    }


def test_position_list_uses_bounded_select_count(
    session_factory: sessionmaker[Session],
) -> None:
    seed_dashboard(session_factory)
    select_count = 0

    def count_selects(
        connection: Connection,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        del connection, cursor, parameters, context, executemany
        nonlocal select_count
        if statement.lstrip().upper().startswith("SELECT"):
            select_count += 1

    listener: Callable[..., None] = count_selects
    event.listen(engine, "before_cursor_execute", listener)
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/positions")
    finally:
        event.remove(engine, "before_cursor_execute", listener)

    assert response.status_code == 200
    assert select_count <= 2
