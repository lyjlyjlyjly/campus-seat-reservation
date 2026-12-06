"""M1 预约测试使用正式迁移历史与临时版本的候选预约迁移。"""

import re
from shutil import copyfile

import pytest

from app.bootstrap import MIGRATIONS_DIR, find_migrations, initialize_database
from app.common.config import PROJECT_ROOT
from app.common.db import connect_database


M1_RESERVATION_SCHEMA = PROJECT_ROOT / "app/m1/sql/reservations.sql"
RESERVATION_TABLE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?reservation\s*\(",
    re.IGNORECASE,
)


@pytest.fixture
def booking_migrations(tmp_path):
    migrations = tmp_path / "booking_migrations"
    migrations.mkdir()
    formal = find_migrations(MIGRATIONS_DIR)
    has_formal_m1_schema = any(
        RESERVATION_TABLE.search(path.read_text(encoding="utf-8-sig"))
        for _, path in formal
    )
    for _, path in formal:
        copyfile(path, migrations / path.name)
    if not has_formal_m1_schema:
        next_version = len(formal) + 1
        copyfile(M1_RESERVATION_SCHEMA, migrations / f"V{next_version}__m1_test_only.sql")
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


@pytest.fixture
def m1_permission_user(client):
    from app.d.auth.dependencies import current_user as auth_current_user
    from app.d.auth.users import SessionUser

    permissions = set()

    def session_user():
        return SessionUser(
            id=1,
            username="student",
            display_name="测试用户",
            roles=("student",),
            permissions=tuple(sorted(permissions)),
        )

    client.app.dependency_overrides[auth_current_user] = session_user
    return permissions
