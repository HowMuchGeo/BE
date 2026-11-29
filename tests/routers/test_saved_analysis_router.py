# 내 폴더 (개인 분석 저장) 라우터 테스트
import copy

import pytest
from fastapi.testclient import TestClient

import app.routers.user as user_module
from app.models.saved_analysis import SavedAnalysis
from app.models.user import User
from app.routers.saved_analysis import MAX_SAVED_ANALYSES
from app.routers.saved_analysis import router as saved_analysis_router
from tests.db import create_user, login, make_client, make_session_factory

URL = "/api/v1/analyses"
PNU_A = "1135010500100010000"
PNU_B = "1135010500100020000"

SCENARIO = {
    "pnus": [PNU_A, PNU_B],
    "parcels": [
        {"pnu": PNU_A, "area_m2": 120.5, "land_price_per_m2": 4_500_000},
        {"pnu": PNU_B, "area_m2": 98.0, "land_price_per_m2": 4_300_000},
    ],
    "map_view": {"latitude": 37.65, "longitude": 127.06, "level": 2},
    "zoning": "제2종일반주거지역",
    "target_ym": "2027-03",
    "sliders": {"floor_area_ratio": 250, "member_count": 120, "project_period_years": [10, 14]},
    "unit_mix": None,
    "rental_exclusive_area_m2": None,
}

BODY = {"name": "상계동 1차 검토안", "project_type": "재개발", "address": "서울 노원구  상계로 70", "scenario": SCENARIO}


@pytest.fixture
def factory():
    return make_session_factory([User.__table__, SavedAnalysis.__table__])


@pytest.fixture
def client(factory, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(user_module, "get_role", lambda session, user_id: "personal")
    create_user(factory, "01011112222", name="소유자")
    create_user(factory, "01033334444", name="다른사람")
    with make_client([user_module.router, saved_analysis_router], factory) as test_client:
        login(test_client, "01011112222")
        yield test_client


def create(client: TestClient, **overrides) -> dict:
    response = client.post(URL, json={**BODY, **overrides})
    assert response.status_code == 201, response.json()
    return response.json()


class TestAuth:
    @pytest.mark.parametrize(
        ("method", "path"),
        [("get", URL), ("post", URL), ("get", f"{URL}/1"), ("patch", f"{URL}/1"), ("delete", f"{URL}/1")],
    )
    def test_requires_login(self, factory, method: str, path: str) -> None:
        with make_client([saved_analysis_router], factory) as anonymous:
            response = getattr(anonymous, method)(path, **({"json": BODY} if method in ("post", "patch") else {}))
        assert response.status_code == 401


class TestCreate:
    def test_saves_and_returns_detail(self, client: TestClient) -> None:
        body = create(client)

        assert body["name"] == "상계동 1차 검토안"
        assert body["project_type"] == "재개발"
        assert body["address"] == "서울 노원구 상계로 70"   #연속 공백 정리
        assert body["parcel_count"] == 2
        assert body["zoning"] == "제2종일반주거지역"
        assert body["scenario"]["pnus"] == [PNU_A, PNU_B]
        assert body["scenario"]["sliders"]["project_period_years"] == [10, 14]

    #진행 단계(조합설립인가 ~ 착공)를 고르면 분담금 고시일이 0년(오늘)부터 시작한다
    @pytest.mark.parametrize("period", [[0, 3], [0, 7], [3, 10]])
    def test_period_from_today_is_allowed(self, client: TestClient, period: list[int]) -> None:
        scenario = {**SCENARIO, "sliders": {**SCENARIO["sliders"], "project_period_years": period}}
        assert create(client, scenario=scenario)["scenario"]["sliders"]["project_period_years"] == period

    @pytest.mark.parametrize("period", [[-1, 5], [5, 6], [10, 31]])
    def test_invalid_period_is_422(self, client: TestClient, period: list[int]) -> None:
        scenario = {**SCENARIO, "sliders": {**SCENARIO["sliders"], "project_period_years": period}}
        assert client.post(URL, json={**BODY, "scenario": scenario}).status_code == 422

    def test_name_is_trimmed(self, client: TestClient) -> None:
        assert create(client, name="  검토안  ")["name"] == "검토안"

    def test_project_type_and_address_are_optional(self, client: TestClient) -> None:
        body = create(client, project_type=None, address=None)
        assert body["project_type"] is None
        assert body["address"] is None

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"name": "   "}, id="blank-name"),
            pytest.param({"name": "가" * 61}, id="long-name"),
            pytest.param({"project_type": "리모델링"}, id="unknown-type"),
            pytest.param({"scenario": {**SCENARIO, "zoning": "상업지역"}}, id="unsupported-zoning"),
            pytest.param({"scenario": {**SCENARIO, "pnus": ["123"]}}, id="bad-pnu"),
            pytest.param({"scenario": {**SCENARIO, "pnus": [PNU_A]}}, id="parcels-mismatch"),
        ],
    )
    def test_invalid_body_returns_422(self, client: TestClient, overrides: dict) -> None:
        assert client.post(URL, json={**BODY, **overrides}).status_code == 422

    def test_limit_per_user(self, client: TestClient, factory, monkeypatch: pytest.MonkeyPatch) -> None:
        import app.routers.saved_analysis as module

        monkeypatch.setattr(module, "MAX_SAVED_ANALYSES", 2)
        create(client)
        create(client)

        response = client.post(URL, json=BODY)

        assert response.status_code == 400
        assert "최대 2개" in response.json()["message"]
        assert MAX_SAVED_ANALYSES == 100


class TestRead:
    def test_list_returns_only_my_analyses_newest_first(self, client: TestClient, factory) -> None:
        first = create(client, name="첫 번째")
        second = create(client, name="두 번째")

        #다른 사용자 분석은 섞이지 않는다
        with factory() as session:
            session.add(SavedAnalysis(user_id=2, name="남의 것", scenario_data=copy.deepcopy(SCENARIO)))
            session.commit()

        response = client.get(URL)

        assert response.status_code == 200
        names = [item["name"] for item in response.json()["analyses"]]
        assert set(names) == {"첫 번째", "두 번째"}
        assert "scenario" not in response.json()["analyses"][0]
        assert {first["id"], second["id"]} == {item["id"] for item in response.json()["analyses"]}

    def test_detail_includes_scenario(self, client: TestClient) -> None:
        created = create(client)

        response = client.get(f"{URL}/{created['id']}")

        assert response.status_code == 200
        assert response.json()["scenario"]["map_view"] == SCENARIO["map_view"]

    def test_other_users_analysis_is_404(self, client: TestClient, factory) -> None:
        with factory() as session:
            other = SavedAnalysis(user_id=2, name="남의 것", scenario_data=copy.deepcopy(SCENARIO))
            session.add(other)
            session.commit()
            other_id = other.analysis_id

        assert client.get(f"{URL}/{other_id}").status_code == 404
        assert client.patch(f"{URL}/{other_id}", json={"name": "탈취"}).status_code == 404
        assert client.delete(f"{URL}/{other_id}").status_code == 404

    def test_missing_is_404(self, client: TestClient) -> None:
        response = client.get(f"{URL}/9999")
        assert response.status_code == 404
        assert response.json() == {"success": False, "message": "저장된 분석을 찾을 수 없습니다."}


class TestUpdateDelete:
    def test_rename(self, client: TestClient) -> None:
        created = create(client)

        response = client.patch(f"{URL}/{created['id']}", json={"name": " 2차 검토안 "})

        assert response.status_code == 200
        assert response.json()["name"] == "2차 검토안"
        assert client.get(f"{URL}/{created['id']}").json()["name"] == "2차 검토안"

    def test_rename_blank_is_422(self, client: TestClient) -> None:
        created = create(client)
        assert client.patch(f"{URL}/{created['id']}", json={"name": " "}).status_code == 422

    def test_delete(self, client: TestClient) -> None:
        created = create(client)

        assert client.delete(f"{URL}/{created['id']}").status_code == 204
        assert client.get(f"{URL}/{created['id']}").status_code == 404
        assert client.get(URL).json()["analyses"] == []
