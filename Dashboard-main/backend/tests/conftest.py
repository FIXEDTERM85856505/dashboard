from collections.abc import Generator

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

import app.models
from app.db.base import Base
from app.db.session import SessionLocal, engine


@pytest.fixture
def session_factory() -> Generator[sessionmaker[Session], None, None]:
    clean_domain_tables()
    yield SessionLocal
    clean_domain_tables()


def clean_domain_tables() -> None:
    with engine.begin() as connection:
        table_names = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        if table_names:
            # 审计表禁止 DELETE；TRUNCATE 仅用于隔离自动化测试数据。
            connection.execute(text(f"TRUNCATE TABLE {table_names} RESTART IDENTITY CASCADE"))
