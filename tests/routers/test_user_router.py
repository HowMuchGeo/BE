# 사용자 라우터 (회원가입 · 로그인 · 로그아웃 · 내 정보) 테스트
#   실제 PostgreSQL 대신 SQLite 메모리 DB 에 user 테이블만 만들어 쓴다
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.middleware.sessions import SessionMiddleware

import app.routers.user as user_module
from app.auth.encrypt import password_manager
from app.database.database_connection import get_db
from app.exceptions.exceptions_handler import add_exception_handlers
from app.models.user import User

SIGNUP_URL = "/api/v1/user/signup"
LOGIN_URL = "/api/v1/user/login"
LOGOUT_URL = "/api/v1/user/logout"
INFO_URL = "/api/v1/user/info"
PROFILE_URL = "/api/v1/user/profile"
PASSWORD_URL = "/api/v1/user/password"

PHONE = "01012345678"
PASSWORD = "pass!word1"
SIGNUP_BODY = {"name": "홍길동", "age": 34, "phone_number": "010-1234-5678", "password": PASSWORD}
AVAILABILITY_URL = "/api/v1/user/phone-availability"


#=== Fixture ===#
@pytest.fixture
def session_factory() -> sessionmaker:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    engine.dispose()


@pytest.fixture
def db(session_factory: sessionmaker) -> Session:
    """테스트 본문에서 DB 상태를 직접 확인할 때 쓰는 세션"""
    with session_factory() as session:
        yield session


@pytest.fixture
def user_client(session_factory: sessionmaker, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    #역할 판단은 조합 테이블이 필요하므로 개인 계정으로 고정
    monkeypatch.setattr(user_module, "get_role", lambda session, user_id: "personal")

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app = FastAPI()
    add_exception_handlers(app)
    app.add_middleware(SessionMiddleware, secret_key="test-secret")
    app.include_router(user_module.router)
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def registered_user(user_client: TestClient) -> dict:
    response = user_client.post(SIGNUP_URL, json=SIGNUP_BODY)
    assert response.status_code == 201
    return response.json()


#=== POST /user/signup ===#
class TestSignup:
    def test_creates_user_with_normalized_phone(self, user_client: TestClient, db: Session) -> None:
        response = user_client.post(SIGNUP_URL, json=SIGNUP_BODY)

        assert response.status_code == 201
        body = response.json()
        assert body == {"user_id": body["user_id"], "name": "홍길동", "age": 34, "phone_number": PHONE}

        user = db.execute(select(User).where(User.phone_number == PHONE)).scalar_one()
        assert user.name == "홍길동"

    def test_password_is_hashed(self, user_client: TestClient, db: Session) -> None:
        user_client.post(SIGNUP_URL, json=SIGNUP_BODY)

        user = db.execute(select(User)).scalar_one()
        assert user.password != PASSWORD
        assert password_manager.verify_password(PASSWORD, user.password)

    #하이픈 유무와 상관없이 같은 번호로 판단한다
    @pytest.mark.parametrize("phone", ["01012345678", "010-1234-5678", "010 1234 5678"])
    def test_duplicate_phone_returns_409(self, user_client: TestClient, registered_user: dict, phone: str) -> None:
        response = user_client.post(SIGNUP_URL, json={**SIGNUP_BODY, "name": "다른사람", "phone_number": phone})

        assert response.status_code == 409
        assert response.json() == {"success": False, "message": "이미 가입된 휴대폰 번호입니다."}

    def test_duplicate_does_not_create_row(self, user_client: TestClient, registered_user: dict, db: Session) -> None:
        user_client.post(SIGNUP_URL, json=SIGNUP_BODY)

        assert len(db.execute(select(User)).scalars().all()) == 1

    #이름은 중복을 허용한다
    def test_same_name_different_phone_is_allowed(self, user_client: TestClient, registered_user: dict) -> None:
        response = user_client.post(SIGNUP_URL, json={**SIGNUP_BODY, "phone_number": "010-9999-8888"})

        assert response.status_code == 201

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"phone_number": "02-123-4567"}, id="invalid-phone"),
            pytest.param({"phone_number": ""}, id="empty-phone"),
            pytest.param({"password": "password"}, id="no-special-char"),
            pytest.param({"password": "a!b1"}, id="too-short"),
            pytest.param({"password": "pass!word"}, id="no-digit"),
            pytest.param({"password": "12345678!"}, id="no-letter"),
            pytest.param({"age": 0}, id="age-zero"),
            pytest.param({"age": None}, id="age-missing"),
            pytest.param({"name": "  "}, id="blank-name"),
        ],
    )
    def test_invalid_body_returns_422(self, user_client: TestClient, db: Session, overrides: dict) -> None:
        response = user_client.post(SIGNUP_URL, json={**SIGNUP_BODY, **overrides})

        assert response.status_code == 422
        assert db.execute(select(User)).first() is None

    #이메일 기반 예전 요청 형식은 더 이상 받지 않는다
    def test_legacy_email_body_returns_422(self, user_client: TestClient) -> None:
        response = user_client.post(
            SIGNUP_URL,
            json={"email": "a@example.com", "user_name": "hong", "password": PASSWORD},
        )

        assert response.status_code == 422


#=== POST /user/login ===#
class TestLogin:
    @pytest.mark.parametrize("phone", ["01012345678", "010-1234-5678"])
    def test_success_sets_session(self, user_client: TestClient, registered_user: dict, phone: str) -> None:
        response = user_client.post(LOGIN_URL, json={"phone_number": phone, "password": PASSWORD})

        assert response.status_code == 200
        assert response.json() == {"message": "로그인에 성공했습니다."}
        assert "session" in user_client.cookies

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({"phone_number": PHONE, "password": "wrong!pass"}, id="wrong-password"),
            pytest.param({"phone_number": "01099998888", "password": PASSWORD}, id="unknown-phone"),
            pytest.param({"phone_number": "02-123", "password": PASSWORD}, id="malformed-phone"),
        ],
    )
    def test_failure_returns_same_401(self, user_client: TestClient, registered_user: dict, body: dict) -> None:
        response = user_client.post(LOGIN_URL, json=body)

        #계정 존재 여부가 드러나지 않도록 모든 실패가 같은 응답이어야 한다
        assert response.status_code == 401
        assert response.json() == {"success": False, "message": "휴대폰 번호 또는 비밀번호가 일치하지 않습니다."}
        assert "session" not in user_client.cookies

    #예전 형식(user_name 필드)으로 로그인하면 422
    def test_legacy_user_name_body_returns_422(self, user_client: TestClient, registered_user: dict) -> None:
        response = user_client.post(LOGIN_URL, json={"user_name": PHONE, "password": PASSWORD})

        assert response.status_code == 422


#=== GET /user/info · POST /user/logout ===#
class TestSessionFlow:
    def test_info_requires_login(self, user_client: TestClient) -> None:
        assert user_client.get(INFO_URL).status_code == 401

    def test_info_returns_name_and_phone(self, user_client: TestClient, registered_user: dict) -> None:
        user_client.post(LOGIN_URL, json={"phone_number": PHONE, "password": PASSWORD})

        response = user_client.get(INFO_URL)

        assert response.status_code == 200
        assert response.json() == {
            "user_id": registered_user["user_id"],
            "name": "홍길동",
            "age": 34,
            "phone_number": PHONE,
            "role": "personal",
        }

    def test_logout_clears_session(self, user_client: TestClient, registered_user: dict) -> None:
        user_client.post(LOGIN_URL, json={"phone_number": PHONE, "password": PASSWORD})

        assert user_client.post(LOGOUT_URL).status_code == 200
        assert user_client.get(INFO_URL).status_code == 401

    def test_logout_without_login_returns_401(self, user_client: TestClient) -> None:
        assert user_client.post(LOGOUT_URL).status_code == 401


#=== PATCH /user/profile · PATCH /user/password ===#
@pytest.fixture
def logged_in(user_client: TestClient, registered_user: dict) -> TestClient:
    user_client.post(LOGIN_URL, json={"phone_number": PHONE, "password": PASSWORD})
    return user_client


class TestAccountSettings:
    def test_requires_login(self, user_client: TestClient) -> None:
        assert user_client.patch(PROFILE_URL, json={"name": "새이름"}).status_code == 401
        assert user_client.patch(PASSWORD_URL, json={"current_password": PASSWORD, "new_password": "new!pass12"}).status_code == 401

    def test_update_name(self, logged_in: TestClient, registered_user: dict) -> None:
        response = logged_in.patch(PROFILE_URL, json={"name": "  김철수 "})

        assert response.status_code == 200
        assert response.json() == {"user_id": registered_user["user_id"], "name": "김철수", "age": 34, "phone_number": PHONE}
        assert logged_in.get(INFO_URL).json()["name"] == "김철수"

    def test_blank_name_is_422(self, logged_in: TestClient) -> None:
        assert logged_in.patch(PROFILE_URL, json={"name": "  "}).status_code == 422

    def test_change_password(self, logged_in: TestClient) -> None:
        response = logged_in.patch(PASSWORD_URL, json={"current_password": PASSWORD, "new_password": "new!pass12"})

        assert response.status_code == 200
        logged_in.post(LOGOUT_URL)
        assert logged_in.post(LOGIN_URL, json={"phone_number": PHONE, "password": PASSWORD}).status_code == 401
        assert logged_in.post(LOGIN_URL, json={"phone_number": PHONE, "password": "new!pass12"}).status_code == 200

    def test_wrong_current_password_is_400(self, logged_in: TestClient) -> None:
        response = logged_in.patch(PASSWORD_URL, json={"current_password": "wrong!pw", "new_password": "new!pass12"})

        assert response.status_code == 400
        assert response.json()["message"] == "현재 비밀번호가 일치하지 않습니다."

    def test_same_password_is_400(self, logged_in: TestClient) -> None:
        response = logged_in.patch(PASSWORD_URL, json={"current_password": PASSWORD, "new_password": PASSWORD})

        assert response.status_code == 400

    def test_weak_new_password_is_422(self, logged_in: TestClient) -> None:
        response = logged_in.patch(PASSWORD_URL, json={"current_password": PASSWORD, "new_password": "password"})

        assert response.status_code == 422


#=== GET /user/phone-availability (회원가입 「중복 확인」) ===#
class TestPhoneAvailability:
    def test_available(self, user_client: TestClient) -> None:
        response = user_client.get(AVAILABILITY_URL, params={"phone_number": "010-9999-8888"})

        assert response.status_code == 200
        assert response.json() == {"phone_number": "01099998888", "available": True}

    @pytest.mark.parametrize("phone", ["01012345678", "010-1234-5678"])
    def test_taken(self, user_client: TestClient, registered_user: dict, phone: str) -> None:
        response = user_client.get(AVAILABILITY_URL, params={"phone_number": phone})

        assert response.json()["available"] is False

    def test_invalid_is_422(self, user_client: TestClient) -> None:
        response = user_client.get(AVAILABILITY_URL, params={"phone_number": "02-123"})

        assert response.status_code == 422
        assert response.json()["message"] == "잘못된 전화번호입니다."

    def test_login_not_required(self, user_client: TestClient) -> None:
        assert user_client.get(AVAILABILITY_URL, params={"phone_number": "01011112222"}).status_code == 200
