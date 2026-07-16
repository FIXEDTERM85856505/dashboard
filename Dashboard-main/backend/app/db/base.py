from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """所有领域模型共享的声明式基类。"""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# Alembic 与测试清理依赖完整元数据，模型导入必须发生在 Base 定义之后。
import app.models  # noqa: E402, F401
