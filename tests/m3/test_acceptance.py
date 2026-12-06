"""M3-R05 真实 SQLite / API：报修人验收、驳回与 1–5 星评价。"""
from datetime import datetime, timezone
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.common.config import Settings
from app.common.db import connect_database
from app.main import create_app
from app.m3 import m1_maintenance
from app.m3.identity import authenticated_reporter
from app.m3.repository import get_repair_order


@pytest.fixture
def acceptance_data(database, insert_order):
    with connect_database(database) as connection:
        connection.executemany(
            "INSERT INTO app_user(id,username,password_hash,display_name) VALUES (?,?,'not-a-login-fixture',?)",
            [(i, f'accept_test_{i}', f'虚构验收用户{i}') for i in range(3, 5)],
        )
        # 用户 1 为报修人（student 拥有 report/read_own），用户 2 为另一位有报修权的教师。
        connection.execute("INSERT OR IGNORE INTO user_role SELECT 1, id FROM role WHERE code='student'")
        connection.execute("INSERT OR IGNORE INTO user_role SELECT 2, id FROM role WHERE code='teacher'")
        connection.execute("INSERT OR IGNORE INTO user_role SELECT 3, id FROM role WHERE code='repairer'")
        connection.execute("INSERT OR IGNORE INTO user_role SELECT 4, id FROM role WHERE code='admin'")
        common = dict(
            status='PENDING_ACCEPTANCE', assigned_to=3, assigned_by=4,
            assigned_at='2026-11-12T03:00:00Z', started_at='2026-11-12T04:00:00Z',
            completed_at='2026-11-12T05:00:00Z', updated_at='2026-11-12T05:00:00Z',
        )
        return {
            'pending': insert_order(connection, reporter_id=1, **common),
            'other': insert_order(connection, reporter_id=2, **common),
        }


@pytest.fixture
def acceptance_identity():
    return {'id': 1}


@pytest.fixture
def acceptance_app(database, acceptance_data, acceptance_identity, monkeypatch):
    # M1 是独立 HTTP 依赖；成功/失败同步与重试由真实 Uvicorn 用例覆盖。
    monkeypatch.setattr(m1_maintenance, 'release_order', lambda *_args: None)
    app = create_app(Settings(database_path=database, version='m3-acceptance-test'))
    app.dependency_overrides[authenticated_reporter] = lambda: acceptance_identity['id']
    return app


@pytest.fixture
def acceptance_client(acceptance_app):
    with TestClient(acceptance_app) as client:
        yield client


def accept(client, order_id, payload=None):
    return client.post(f'/m3/work-orders/{order_id}/accept', json={} if payload is None else payload)


def reject(client, order_id):
    return client.post(f'/m3/work-orders/{order_id}/reject', json={})


def snapshot(database):
    with connect_database(database, read_only=True) as connection:
        return [tuple(row) for row in connection.execute('SELECT * FROM repair_order ORDER BY id')]


def test_m3_r05_accept_sets_done_with_rating_and_preserves_repair_fields(acceptance_client, acceptance_data, database):
    order_id = acceptance_data['pending']
    before = get_repair_order(database, order_id)
    begin = datetime.now(timezone.utc).replace(microsecond=0)
    response = accept(acceptance_client, order_id, {'rating': 5})
    end = datetime.now(timezone.utc).replace(microsecond=0)
    assert response.status_code == 200
    saved = get_repair_order(database, order_id)
    assert set(response.json()) == {'id', 'status', 'completed_at', 'accepted_at', 'rating', 'updated_at'}
    assert response.json() == {key: saved[key] for key in response.json()}
    assert saved['status'] == 'DONE' and saved['rating'] == 5
    assert saved['accepted_at'] == saved['updated_at']
    assert begin <= datetime.strptime(saved['accepted_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) <= end
    unchanged = {key: value for key, value in saved.items() if key not in {'status', 'accepted_at', 'rating', 'updated_at'}}
    assert unchanged == {key: value for key, value in before.items() if key not in {'status', 'accepted_at', 'rating', 'updated_at'}}
    detail = acceptance_client.get(f'/m3/work-orders/{order_id}').json()
    assert detail['status'] == 'DONE' and detail['rating'] == 5
    assert detail['can_accept'] is False and detail['can_reject'] is False


@pytest.mark.parametrize('payload', [{}, {'rating': None}])
def test_m3_r05_accept_without_rating_is_allowed(acceptance_client, acceptance_data, database, payload):
    order_id = acceptance_data['pending']
    response = accept(acceptance_client, order_id, payload)
    assert response.status_code == 200
    assert response.json()['status'] == 'DONE' and response.json()['rating'] is None
    assert get_repair_order(database, order_id)['rating'] is None


def test_m3_r05_reject_returns_to_in_repair_and_clears_completion(acceptance_client, acceptance_identity, acceptance_data, database):
    order_id = acceptance_data['pending']
    before = get_repair_order(database, order_id)
    response = reject(acceptance_client, order_id)
    assert response.status_code == 200
    saved = get_repair_order(database, order_id)
    assert set(response.json()) == {'id', 'status', 'started_at', 'completed_at', 'accepted_at', 'rating', 'updated_at'}
    assert response.json() == {key: saved[key] for key in response.json()}
    assert saved['status'] == 'IN_REPAIR'
    assert saved['completed_at'] is None and saved['accepted_at'] is None and saved['rating'] is None
    assert saved['started_at'] == before['started_at']
    assert saved['assigned_to'] == before['assigned_to'] and saved['assigned_by'] == before['assigned_by']
    assert saved['assigned_at'] == before['assigned_at']
    # 驳回后维修人可再次提交完工。
    acceptance_identity['id'] = 3
    again = acceptance_client.post(f'/m3/work-orders/{order_id}/complete', json={})
    assert again.status_code == 200 and again.json()['status'] == 'PENDING_ACCEPTANCE'


@pytest.mark.parametrize('action', ['accept', 'reject'])
def test_m3_r05_duplicate_acceptance_actions_are_conflicts(acceptance_client, acceptance_data, database, action):
    order_id = acceptance_data['pending']
    assert accept(acceptance_client, order_id, {'rating': 3}).status_code == 200
    before = snapshot(database)
    response = accept(acceptance_client, order_id, {'rating': 4}) if action == 'accept' else reject(acceptance_client, order_id)
    assert response.status_code == 409 and response.json()['error'] == 'conflict'
    assert snapshot(database) == before


def test_m3_r05_only_reporter_with_report_permission_can_accept(acceptance_client, acceptance_identity, acceptance_data, database):
    before = snapshot(database)
    acceptance_identity['id'] = 2  # 有报修权但不是该工单报修人。
    assert accept(acceptance_client, acceptance_data['pending'], {'rating': 5}).status_code == 403
    assert reject(acceptance_client, acceptance_data['pending']).status_code == 403
    acceptance_identity['id'] = 1
    assert accept(acceptance_client, acceptance_data['other'], {'rating': 5}).status_code == 403
    assert reject(acceptance_client, acceptance_data['other']).status_code == 403
    with connect_database(database) as connection:
        connection.execute(
            """DELETE FROM role_permission WHERE role_id=(SELECT id FROM role WHERE code='student')
               AND permission_id=(SELECT id FROM permission WHERE code='repair:report')""",
        )
    assert accept(acceptance_client, acceptance_data['pending'], {'rating': 5}).status_code == 403
    assert snapshot(database) == before


@pytest.mark.parametrize('payload,message', [
    ({'rating': 0}, 'rating 必须是 1–5 的整数'),
    ({'rating': 6}, 'rating 必须是 1–5 的整数'),
    ({'rating': 2.5}, 'rating 必须是 1–5 的整数'),
    ({'rating': True}, 'rating 必须是 1–5 的整数'),
    ({'rating': '5'}, 'rating 必须是 1–5 的整数'),
    ({'rating': 5, 'status': 'DONE'}, '验收请求仅允许 rating'),
    ({'status': 'DONE'}, '验收请求仅允许 rating'),
])
def test_m3_r05_accept_rejects_invalid_rating_and_extra_fields(acceptance_client, acceptance_data, database, payload, message):
    before = snapshot(database)
    response = accept(acceptance_client, acceptance_data['pending'], payload)
    assert response.status_code == 422 and response.json()['error'] == 'invalid_request'
    assert message in response.json()['message']
    assert 'secret-input' not in response.text
    assert snapshot(database) == before


@pytest.mark.parametrize('raw', ['', 'null', '[]', 'true', '1', '"secret-input"', '{', '{"status":"DONE"}', '{"accepted_at":"fake"}'])
def test_m3_r05_accept_requires_json_object(acceptance_client, acceptance_data, database, raw):
    before = snapshot(database)
    response = acceptance_client.post(
        f"/m3/work-orders/{acceptance_data['pending']}/accept",
        content=raw, headers={'Content-Type': 'application/json'},
    )
    assert response.status_code == 422 and response.json()['error'] == 'invalid_request'
    assert 'secret-input' not in response.text and 'accepted_at' not in response.text
    assert snapshot(database) == before


@pytest.mark.parametrize('raw', ['', 'null', '[]', 'true', '1', '"secret-input"', '{', '{"status":"IN_REPAIR"}',
                                  '{"rating":5}', '{"operator_id":1}', '{"extra":null}'])
def test_m3_r05_reject_requires_explicit_empty_json_body(acceptance_client, acceptance_data, database, raw):
    before = snapshot(database)
    response = acceptance_client.post(
        f"/m3/work-orders/{acceptance_data['pending']}/reject",
        content=raw, headers={'Content-Type': 'application/json'},
    )
    assert response.status_code == 422 and response.json()['error'] == 'invalid_request'
    assert '空 JSON 对象 {}' in response.json()['message']
    assert 'secret-input' not in response.text
    assert snapshot(database) == before


@pytest.mark.parametrize('action', ['accept', 'reject'])
@pytest.mark.parametrize('raw,expected', [('0', 422), ('-1', 422), ('1.0', 422), ('true', 422), ('１', 422),
                                          ('1 OR 1=1', 422), ('99999', 404), ('9223372036854775808', 404)])
def test_m3_r05_invalid_and_huge_path_ids(acceptance_client, acceptance_data, database, action, raw, expected):
    before = snapshot(database)
    response = acceptance_client.post(f'/m3/work-orders/{quote(raw, safe="")}/{action}', json={})
    assert response.status_code == expected
    assert snapshot(database) == before


def test_m3_r05_detail_flags_follow_ownership_status_and_permission(acceptance_client, acceptance_identity, acceptance_data, database):
    pending = acceptance_client.get(f"/m3/work-orders/{acceptance_data['pending']}").json()
    assert pending['can_accept'] is True and pending['can_reject'] is True
    acceptance_identity['id'] = 2
    own_other = acceptance_client.get(f"/m3/work-orders/{acceptance_data['other']}").json()
    assert own_other['can_accept'] is True and own_other['can_reject'] is True
    acceptance_identity['id'] = 4  # 管理员可查看但不能代替报修人验收。
    not_reporter = acceptance_client.get(f"/m3/work-orders/{acceptance_data['pending']}").json()
    assert not_reporter['can_accept'] is False and not_reporter['can_reject'] is False
    acceptance_identity['id'] = 1
    with connect_database(database) as connection:
        connection.execute(
            """DELETE FROM role_permission WHERE role_id=(SELECT id FROM role WHERE code='student')
               AND permission_id=(SELECT id FROM permission WHERE code='repair:report')""",
        )
    revoked = acceptance_client.get(f"/m3/work-orders/{acceptance_data['pending']}").json()
    assert revoked['can_accept'] is False and revoked['can_reject'] is False
    assert accept(acceptance_client, acceptance_data['pending'], {'rating': 5}).status_code == 403


@pytest.mark.parametrize('failure', ['update', 'ignored', 'commit'])
def test_m3_r05_real_update_and_commit_failures_rollback(acceptance_client, acceptance_data, database, failure):
    before = snapshot(database)
    with connect_database(database) as connection:
        if failure == 'update':
            connection.execute("""CREATE TRIGGER fail_accept AFTER UPDATE ON repair_order BEGIN
                UPDATE repair_order SET description='must roll back' WHERE id<>NEW.id;
                SELECT RAISE(FAIL,'private acceptance failure'); END""")
        elif failure == 'ignored':
            connection.execute('CREATE TRIGGER ignore_accept BEFORE UPDATE ON repair_order BEGIN SELECT RAISE(IGNORE); END')
        else:
            connection.execute('CREATE TABLE accept_commit_guard (user_id INTEGER REFERENCES app_user(id) DEFERRABLE INITIALLY DEFERRED)')
            connection.execute('CREATE TRIGGER fail_accept_commit AFTER UPDATE ON repair_order BEGIN INSERT INTO accept_commit_guard VALUES (99999); END')
    response = accept(acceptance_client, acceptance_data['pending'], {'rating': 5})
    assert response.status_code == (409 if failure == 'ignored' else 500)
    assert str(database) not in response.text and 'private acceptance' not in response.text
    assert snapshot(database) == before
