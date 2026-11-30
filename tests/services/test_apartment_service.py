import asyncio
import math

import pytest

from app.services import apartment_service as svc

#기준 좌표 (사용자 주소) — 가 아파트 한가운데
LNG, LAT = 127.06, 37.65
SX = svc.METERS_PER_DEG_LAT * math.cos(math.radians(LAT))
SY = svc.METERS_PER_DEG_LAT


#m 좌표 사각형 필지 → 연속지적도 feature
def _lot(pnu: str, jibun: str, x0: float, y0: float, x1: float, y1: float, jiga: int = 3_000_000) -> dict:
    ring = [[LNG + x / SX, LAT + y / SY] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]
    return {
        "type": "Feature",
        "properties": {"pnu": pnu, "jibun": jibun, "addr": f"서울 노원구 예시동 {jibun[:-1]}", "jiga": str(jiga)},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


#배치 (m, 기준 좌표가 원점)
#  가(대표 A + 부속 A2) · 북쪽에 붙은 나(B) · 동쪽 도로(R) 건너 다(C)
#  남쪽 단독주택(H) 뒤의 라(F) — 사이에 건물 필지가 있어 제외 / 서쪽 60m 떨어진 마(G) — 너무 멀어 제외
FEATURES = [
    _lot("A", "10대", -50, -50, 50, 50),
    _lot("A2", "11대", 50, -50, 60, 50),
    _lot("B", "12대", -50, 50, 50, 150),
    _lot("R", "20도", 60, -200, 80, 200),
    _lot("C", "13대", 80, -50, 180, 50),
    _lot("H", "40대", -50, -70, 50, -50),
    _lot("F", "14대", -50, -170, 50, -70),
    _lot("G", "15대", -210, -50, -110, 50),
]
APARTMENTS = {"A": (864, "19830101"), "B": (420, "19850101"), "C": (612, "19880101"), "F": (300, "19900101"), "G": (500, "19910101")}
ANNEX = {"A": ["A2"]}


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    ledger_calls: list[str] = []

    async def tiles(tile):
        return FEATURES

    async def building(pnu: str) -> dict:
        ledger_calls.append(pnu)
        if pnu in APARTMENTS:
            return {"has_building": True, "main_purpose": "공동주택", "etc_purpose": "아파트", "floors": 15,
                    "household_count": APARTMENTS[pnu][0], "approval_ymd": APARTMENTS[pnu][1]}
        if pnu == "H":
            return {"has_building": True, "main_purpose": "단독주택", "etc_purpose": "", "floors": 2, "household_count": 1, "approval_ymd": "19700101"}
        return {"has_building": False}

    async def complex_info(pnu: str) -> dict:
        return {"households": APARTMENTS.get(pnu, (0,))[0], "annex_pnus": ANNEX.get(pnu, [])}

    async def name(pnu: str) -> str:
        return f"{pnu} 아파트"

    monkeypatch.setattr(svc.cadastral_service, "fetch_tile_features", tiles)
    monkeypatch.setattr(svc, "fetch_building_cached", building)
    monkeypatch.setattr(svc, "fetch_apartment_complex_cached", complex_info)
    monkeypatch.setattr(svc, "fetch_complex_name", name)
    return ledger_calls


def _run(lat: float = LAT, lng: float = LNG) -> list[dict]:
    return asyncio.run(svc.get_adjacent_apartments(lat, lng))[0]


def test_own_complex_first_with_annex(fake) -> None:
    items = _run()
    own = items[0]
    assert own["relation"] == "self" and own["id"] == "A" and own["name"] == "A 아파트"
    assert [p["pnu"] for p in own["parcels"]] == ["A", "A2"]
    assert own["household_count"] == 864 and own["approval_year"] == 1983
    assert own["parcels"][0]["area_m2"] == pytest.approx(10_000, rel=0.01)
    assert own["parcels"][0]["land_price_per_m2"] == 3_000_000


def test_adjacent_and_across_road(fake) -> None:
    relations = {item["id"]: item["relation"] for item in _run()}
    assert relations == {"A": "self", "B": "adjacent", "C": "across_road"}


def test_blocked_or_far_complex_excluded(fake) -> None:
    ids = {item["id"] for item in _run()}
    assert "F" not in ids   # 사이에 단독주택 필지
    assert "G" not in ids   # 60m 떨어짐 (도로 하나 폭을 넘는다)
    assert "H" not in ids   # 붙어 있지만 아파트가 아니다
    assert "G" not in fake  # 멀리 있는 필지는 건축물대장을 조회하지 않는다


def test_point_on_road_snaps_to_nearest_complex(fake) -> None:
    #도로 위(가 단지에서 10m)에 좌표가 찍혀도 가까운 아파트를 찾는다. 기준점이 달라지므로 좌표를 옮겨 호출한다
    items = _run(LAT, LNG + 70 / SX)
    assert items and items[0]["relation"] == "self"


def test_unconfirmed_address_parcel_is_still_returned(fake, monkeypatch: pytest.MonkeyPatch) -> None:
    #아파트로 확인하지 못해도 주소의 필지는 돌려준다 (그 필지만으로 바로 계산할 수 있게)
    async def no_building(pnu: str) -> dict:
        return {"has_building": False}
    monkeypatch.setattr(svc, "fetch_building_cached", no_building)
    items = _run()
    assert len(items) == 1
    assert items[0]["relation"] == "self" and items[0]["confirmed"] is False
    assert [p["pnu"] for p in items[0]["parcels"]] == ["A"]


def test_own_ledger_failure_keeps_parcel_and_neighbors(fake, monkeypatch: pytest.MonkeyPatch) -> None:
    #내 단지의 건축물대장 조회만 실패해도 주소 필지와 이웃 단지는 나온다
    async def building(pnu: str) -> dict:
        if pnu in ("A", "A2"):
            return {"has_building": False, "fallback": True}
        if pnu in APARTMENTS:
            return {"has_building": True, "main_purpose": "공동주택", "etc_purpose": "아파트", "floors": 15,
                    "household_count": APARTMENTS[pnu][0], "approval_ymd": APARTMENTS[pnu][1]}
        return {"has_building": False}
    monkeypatch.setattr(svc, "fetch_building_cached", building)
    items, unchecked = asyncio.run(svc.get_adjacent_apartments(LAT, LNG))
    assert items[0]["id"] == "A" and items[0]["confirmed"] is False
    assert "B" in {item["id"] for item in items}
    assert unchecked >= 1


def test_no_parcel_at_address_returns_empty(fake, monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_tiles(tile):
        return []
    monkeypatch.setattr(svc.cadastral_service, "fetch_tile_features", no_tiles)
    assert _run() == []


def test_ledger_failure_is_counted_not_hidden(fake, monkeypatch: pytest.MonkeyPatch) -> None:
    #도로 건너 단지(C)의 건축물대장 조회가 실패하면 목록에서는 빠지지만 확인 못 한 수로 센다 (한 번 더 시도한 뒤)
    calls: list[str] = []

    async def building(pnu: str) -> dict:
        calls.append(pnu)
        if pnu == "C":
            return {"has_building": False, "fallback": True}
        if pnu in APARTMENTS:
            return {"has_building": True, "main_purpose": "공동주택", "etc_purpose": "아파트", "floors": 15,
                    "household_count": APARTMENTS[pnu][0], "approval_ymd": APARTMENTS[pnu][1]}
        return {"has_building": False}

    monkeypatch.setattr(svc, "fetch_building_cached", building)
    items, unchecked = asyncio.run(svc.get_adjacent_apartments(LAT, LNG))
    assert {item["id"] for item in items} == {"A", "B"}
    assert unchecked == 1
    assert calls.count("C") == 2
