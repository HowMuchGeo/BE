from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.exceptions.exceptions_handler import add_exception_handlers
from app.routers.apartment import router

URL = "/api/v1/apartments/adjacent"


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test")
    add_exception_handlers(app)
    app.include_router(router)
    return TestClient(app)


def test_requires_login() -> None:
    response = _client().post(URL, json={"latitude": 37.65, "longitude": 127.06, "address": "서울 노원구"})
    assert response.status_code == 401


def test_rejects_coordinates_outside_korea() -> None:
    response = _client().post(URL, json={"latitude": 10.0, "longitude": 127.06})
    assert response.status_code == 422
