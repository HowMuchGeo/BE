# 알림함 · 알림 수신 설정 라우터 테스트
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.routers.user as user_module
from app.models.notification import Notification, NotificationSetting
from app.models.user import User
from app.routers.notification import router as notification_router
from app.services import notification_service
from tests.db import create_user, login, make_client, make_session_factory

URL = "/api/v1/notifications"


@pytest.fixture
def factory():
    return make_session_factory([User.__table__, Notification.__table__, NotificationSetting.__table__])


@pytest.fixture
def user_ids(factory) -> tuple[int, int]:
    return create_user(factory, "01011112222"), create_user(factory, "01033334444", name="다른사람")


@pytest.fixture
def client(factory, user_ids, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(user_module, "get_role", lambda session, user_id: "personal")
    with make_client([user_module.router, notification_router], factory) as test_client:
        login(test_client, "01011112222")
        yield test_client


def add_notifications(factory, user_id: int, count: int, category: str = "organization") -> list[int]:
    with factory() as session:
        items = [
            notification_service.notify(session, user_id, category, f"알림 {i}", f"내용 {i}", "/organization")
            for i in range(count)
        ]
        session.commit()
        return [item.notification_id for item in items if item]


#=== notification_service ===#
class TestNotifyService:
    def test_creates_unread_notification(self, factory, user_ids) -> None:
        me, _ = user_ids
        with factory() as session:
            created = notification_service.notify(session, me, "payment", "결제 완료", "크레딧 5회권", "/profile")
            session.commit()

            assert created is not None
            row = session.execute(select(Notification)).scalar_one()
            assert (row.user_id, row.category, row.is_read, row.link) == (me, "payment", False, "/profile")
            assert notification_service.count_unread(session, me) == 1

    def test_default_settings_are_all_enabled(self, factory, user_ids) -> None:
        with factory() as session:
            assert notification_service.get_settings(session, user_ids[0]) == {"organization": True, "payment": True}

    #설정 행이 없는 상태에서 처음 바꿀 때 반환값이 바뀐 값이어야 한다 (autoflush=False 세션)
    def test_first_update_returns_new_values(self, factory, user_ids) -> None:
        with factory() as session:
            result = notification_service.update_settings(session, user_ids[0], {"organization": False, "payment": True})
            assert result == {"organization": False, "payment": True}

    def test_disabled_category_is_not_created(self, factory, user_ids) -> None:
        me, _ = user_ids
        with factory() as session:
            notification_service.update_settings(session, me, {"organization": False, "payment": True})
            session.commit()

            assert notification_service.notify(session, me, "organization", "새 가입 신청", "...") is None
            assert notification_service.notify(session, me, "payment", "결제 완료", "...") is not None
            session.commit()
            categories = session.execute(select(Notification.category)).scalars().all()
            assert categories == ["payment"]


#=== 라우터 ===#
class TestList:
    def test_requires_login(self, factory) -> None:
        with make_client([notification_router], factory) as anonymous:
            assert anonymous.get(URL).status_code == 401
            assert anonymous.get(f"{URL}/unread-count").status_code == 401
            assert anonymous.get(f"{URL}/settings").status_code == 401

    def test_returns_only_mine_newest_first(self, client: TestClient, factory, user_ids) -> None:
        me, other = user_ids
        mine = add_notifications(factory, me, 3)
        add_notifications(factory, other, 2)

        body = client.get(URL).json()

        assert [item["id"] for item in body["notifications"]] == sorted(mine, reverse=True)
        assert body["unread_count"] == 3
        assert set(body["notifications"][0]) == {"id", "category", "title", "message", "link", "is_read", "created_at"}

    def test_unread_only_and_count(self, client: TestClient, factory, user_ids) -> None:
        ids = add_notifications(factory, user_ids[0], 3)
        client.post(f"{URL}/{ids[0]}/read")

        unread = client.get(URL, params={"unread_only": True}).json()["notifications"]

        assert {item["id"] for item in unread} == set(ids[1:])
        assert client.get(f"{URL}/unread-count").json() == {"unread_count": 2}


class TestReadDelete:
    def test_read_one(self, client: TestClient, factory, user_ids) -> None:
        [notification_id] = add_notifications(factory, user_ids[0], 1)

        response = client.post(f"{URL}/{notification_id}/read")

        assert response.status_code == 200
        assert response.json()["is_read"] is True
        assert client.get(f"{URL}/unread-count").json()["unread_count"] == 0

    def test_read_all_only_touches_mine(self, client: TestClient, factory, user_ids) -> None:
        me, other = user_ids
        add_notifications(factory, me, 2)
        add_notifications(factory, other, 2)

        response = client.post(f"{URL}/read-all")

        assert response.status_code == 200
        assert response.json()["updated"] == 2
        with factory() as session:
            assert notification_service.count_unread(session, me) == 0
            assert notification_service.count_unread(session, other) == 2

    def test_delete(self, client: TestClient, factory, user_ids) -> None:
        [notification_id] = add_notifications(factory, user_ids[0], 1)

        assert client.delete(f"{URL}/{notification_id}").status_code == 204
        assert client.get(URL).json()["notifications"] == []

    def test_other_users_notification_is_404(self, client: TestClient, factory, user_ids) -> None:
        [others] = add_notifications(factory, user_ids[1], 1)

        assert client.post(f"{URL}/{others}/read").status_code == 404
        assert client.delete(f"{URL}/{others}").status_code == 404


class TestSettings:
    def test_get_default(self, client: TestClient) -> None:
        assert client.get(f"{URL}/settings").json() == {"organization": True, "payment": True}

    def test_update_and_persist(self, client: TestClient) -> None:
        response = client.put(f"{URL}/settings", json={"organization": False, "payment": True})

        assert response.status_code == 200
        assert response.json() == {"organization": False, "payment": True}
        assert client.get(f"{URL}/settings").json() == {"organization": False, "payment": True}

    def test_update_requires_both_fields(self, client: TestClient) -> None:
        assert client.put(f"{URL}/settings", json={"organization": False}).status_code == 422
