# 라우터 테스트용 SQLite 메모리 DB · 최소 앱 헬퍼
#   실제 PostgreSQL 대신 필요한 테이블만 SQLite 에 만들어 쓴다
from collections.abc import Iterable

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Table, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.middleware.sessions import SessionMiddleware

from app.auth.encrypt import password_manager
from app.database.database_connection import get_db
from app.exceptions.exceptions_handler import add_exception_handlers


def make_session_factory(tables: Iterable[Table]) -> sessionmaker:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in tables:
        table.create(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def make_client(routers: Iterable[APIRouter], factory: sessionmaker) -> TestClient:
    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app = FastAPI()
    add_exception_handlers(app)
    app.add_middleware(SessionMiddleware, secret_key="test-secret")
    for router in routers:
        app.include_router(router)
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def create_user(factory: sessionmaker, phone_number: str, name: str = "홍길동", password: str = "pass!word") -> int:
    from app.models.user import User

    with factory() as session:
        user = User(name=name, phone_number=phone_number, password=password_manager.hash_password(password))
        session.add(user)
        session.commit()
        return user.user_id


def login(client: TestClient, phone_number: str, password: str = "pass!word") -> None:
    response = client.post("/api/v1/user/login", json={"phone_number": phone_number, "password": password})
    assert response.status_code == 200, response.json()
