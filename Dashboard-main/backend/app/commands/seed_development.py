from sqlalchemy import select

from app.core.config import get_settings
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.repositories.unit_of_work import UnitOfWork


def seed() -> None:
    settings = get_settings()
    if settings.app_env != "development":
        raise RuntimeError("开发种子命令只能在 APP_ENV=development 时运行。")

    with UnitOfWork() as unit_of_work:
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")

        talent = unit_of_work.talents.get_by_employee_ref("DEV-TALENT-001")
        if talent is None:
            talent = unit_of_work.talents.add(
                Talent(
                    employee_ref="DEV-TALENT-001",
                    display_name="示例人才甲",
                    division="DEV",
                    function_name="Engineering",
                    location="示例地点",
                )
            )
            unit_of_work.session.flush()

        searchable_talent = unit_of_work.talents.get_by_employee_ref("DEV-TALENT-002")
        if searchable_talent is None:
            unit_of_work.talents.add(
                Talent(
                    employee_ref="DEV-TALENT-002",
                    display_name="示例人才乙",
                    division="DEV",
                    function_name="Sales",
                    location="示例地点二",
                )
            )

        position = unit_of_work.positions.get_by_code("DEV/POSITION-001")
        if position is None:
            position = unit_of_work.positions.add(
                Position(
                    position_code="DEV/POSITION-001",
                    position_name="示例岗位一",
                    division="DEV",
                    function_name="Engineering",
                    location="示例地点",
                )
            )
            unit_of_work.session.flush()

        existing_nomination = unit_of_work.session.scalar(
            select(Nomination).where(
                Nomination.position_id == position.id,
                Nomination.talent_id == talent.id,
                Nomination.readiness == ReadinessLevel.READY_NOW,
            )
        )
        if existing_nomination is None:
            unit_of_work.nominations.add(
                Nomination(
                    position_id=position.id,
                    talent_id=talent.id,
                    readiness=ReadinessLevel.READY_NOW,
                    source_type=NominationSource.DROPDOWN,
                    created_by="development-seed",
                    updated_by="development-seed",
                )
            )


if __name__ == "__main__":
    seed()
    print("开发种子数据已准备完成。")
