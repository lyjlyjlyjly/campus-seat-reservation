"""M1 预约测试使用真实 V1 与临时版本的候选预约迁移。"""

from shutil import copyfile

import pytest

from app.bootstrap import initialize_database
from app.common.config import PROJECT_ROOT
from app.common.db import connect_database


@pytest.fixture
def booking_migrations(tmp_path):
    migrations = tmp_path / "booking_migrations"
    migrations.mkdir()
    copyfile(PROJECT_ROOT / "database/migrations/V1__init.sql", migrations / "V1__init.sql")
    copyfile(PROJECT_ROOT / "app/m1/sql/reservations.sql", migrations / "V2__m1_test_only.sql")
    return migrations


@pytest.fixture
def booking_database(settings, booking_migrations):
    initialize_database(settings.database_path, migrations_dir=booking_migrations)
    with connect_database(settings.database_path) as db:
        db.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name) "
            "VALUES (1, 'booker', 'test-only', '测试预约人')"
        )
    return settings.database_path
