#주소지 인접 아파트 단지 찾기 (재건축 페이지의 아파트 선택)
#  사용자 주소의 아파트 단지와, 그 단지에 붙어 있거나 도로 하나를 두고 마주 보는 아파트 단지를 돌려준다
#
#  ① 주소 좌표 주변 연속지적도 필지 (cadastral_service 의 타일 캐시 그대로)
#  ② 좌표가 들어 있는 필지 → 건축물대장으로 아파트인지 확인 → 단지 필지 묶음 (대표 필지 + 부속지번)
#  ③ 단지 경계에서 가까운 대지 필지 가운데, 사이에 도로(구거 · 하천 · 제방 포함)만 있는 것
#  ④ 그 필지를 건축물대장으로 아파트인지 확인 → 단지별로 묶기
import asyncio
import logging
import math
from dataclasses import dataclass, field

from app.clients import building_hub
from app.services import cadastral_service
from app.services.building_ledger_service import parse_pnu
from app.services.engine.project_type import is_apartment
from app.services.land_service import fetch_apartment_complex_cached, fetch_building_cached
from app.utils.concurrency import bounded_gather
from app.utils.geo import geometry_polygons, point_in_polygon

logger = logging.getLogger(__name__)

#주소 좌표 주변에서 필지를 받아 오는 반경 (m). 단지 경계 + 도로 하나 건너까지 덮어야 한다
#  필지 타일 한 칸이 약 440m x 445m 라 300m 면 타일 최대 4칸이다
SEARCH_RADIUS_M = 300

#붙어 있는 단지 : 경계 사이가 이 거리(m) 미만
#  건축법 제2조제1항제11호 의 도로는 너비 4m 이상 — 4m 가 안 되는 틈은 도로로 보지 않는다
ADJACENT_GAP_M = 4.0

#도로 하나를 두고 마주 보는 단지 : 경계 사이가 이 거리(m) 이하이고 그 사이에 도로만 있다
#  「도시 · 군계획시설의 결정 · 구조 및 설치기준에 관한 규칙」 제9조 의 광로 3류(폭 40m 이상 50m 미만) 상한.
#  이보다 넓은 광로 1 · 2류를 사이에 둔 단지는 마주 보는 단지로 보지 않는다
ACROSS_ROAD_MAX_M = 50.0

#사이에 있어도 되는 지목 (연속지적도 jibun 끝 글자) : 도로 · 구거 · 하천 · 제방
ROAD_CATEGORIES = ("도", "구", "천", "제")

#두 단지 사이를 따라가며 필지를 확인하는 간격 (m)
PATH_STEP_M = 2.0

#마주 보는지 재는 방법 : 후보 필지 경계를 이 간격(m)으로 찍어, 단지까지 가장 가까운 길에 도로만 있는 점의 비율을 본다
#  가장 가까운 한 쌍만 보면 모서리끼리 스치는 경우(사이 건물 필지의 경계선을 따라가는 길)를 통과시킨다
PROBE_STEP_M = 10.0
#  단지 쪽을 보는 경계의 절반 이상이 도로만 사이에 두어야 마주 보는 단지로 본다
FACING_MIN_SHARE = 0.5

#좌표가 필지 경계 밖(도로 위 등)에 찍혔을 때 가장 가까운 필지를 찾는 한도 (m)
SELF_SNAP_M = 30.0

#건축물대장을 확인할 후보 필지 수 상한 (가까운 순) · 동시 호출 수 (/zone 의 EXTERNAL_CALL_LIMIT 와 같다)
MAX_CANDIDATES = 12
EXTERNAL_CALL_LIMIT = 2

METERS_PER_DEG_LAT = 111_320

XY = tuple[float, float]


@dataclass
class Parcel:
    pnu: str
    jibun: str
    address: str
    land_price_per_m2: float
    rings: list[list[XY]]          # 외곽 고리들 (m 평면 좌표). 구멍은 거리 계산에 쓰지 않는다
    polygons: list[list[list[XY]]]  # 포함 판정용 (구멍 포함)
    area_m2: float
    bbox: tuple[float, float, float, float] = field(default=(0.0, 0.0, 0.0, 0.0))

    @property
    def category(self) -> str:
        return self.jibun.strip()[-1:] if self.jibun.strip() else ""

    def contains(self, x: float, y: float) -> bool:
        if not (self.bbox[0] <= x <= self.bbox[2] and self.bbox[1] <= y <= self.bbox[3]):
            return False
        return any(point_in_polygon(x, y, polygon) for polygon in self.polygons)


#=== 평면 좌표 · 거리 ===#
def _ring_area(ring: list[XY]) -> float:
    return abs(sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(len(ring)))) / 2


def to_parcel(feature: dict, origin_lng: float, origin_lat: float) -> Parcel | None:
    properties = feature.get("properties") or {}
    pnu = str(properties.get("pnu") or "")
    scale_x = METERS_PER_DEG_LAT * math.cos(math.radians(origin_lat))
    polygons = [
        [[((p[0] - origin_lng) * scale_x, (p[1] - origin_lat) * METERS_PER_DEG_LAT) for p in ring] for ring in polygon if len(ring) >= 3]
        for polygon in geometry_polygons(feature.get("geometry"))
    ]
    polygons = [polygon for polygon in polygons if polygon]
    if not pnu or not polygons:
        return None
    rings = [polygon[0] for polygon in polygons]
    area = sum(_ring_area(polygon[0]) - sum(_ring_area(hole) for hole in polygon[1:]) for polygon in polygons)
    xs = [p[0] for ring in rings for p in ring]
    ys = [p[1] for ring in rings for p in ring]
    try:
        jiga = float(properties.get("jiga") or 0)
    except (TypeError, ValueError):
        jiga = 0.0
    return Parcel(
        pnu=pnu, jibun=str(properties.get("jibun") or ""), address=str(properties.get("addr") or ""),
        land_price_per_m2=jiga, rings=rings, polygons=polygons, area_m2=round(max(area, 0.0), 2),
        bbox=(min(xs), min(ys), max(xs), max(ys)),
    )


#점 p 에서 선분 ab 위 가장 가까운 점
def _closest_on_segment(p: XY, a: XY, b: XY) -> XY:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    if length == 0:
        return a
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length))
    return a[0] + t * dx, a[1] + t * dy


def _point_to_parcel(p: XY, parcel: Parcel) -> tuple[float, XY]:
    best = (math.inf, p)
    for ring in parcel.rings:
        for i in range(len(ring)):
            q = _closest_on_segment(p, ring[i - 1], ring[i])
            d = math.hypot(p[0] - q[0], p[1] - q[1])
            if d < best[0]:
                best = (d, q)
    return best


def _bbox_gap(a: Parcel, b: Parcel) -> float:
    dx = max(a.bbox[0] - b.bbox[2], b.bbox[0] - a.bbox[2], 0.0)
    dy = max(a.bbox[1] - b.bbox[3], b.bbox[1] - a.bbox[3], 0.0)
    return math.hypot(dx, dy)


#두 필지 경계 사이 최단 거리와 그 양 끝점 (꼭짓점 → 상대 변)
def boundary_gap(a: Parcel, b: Parcel) -> tuple[float, XY, XY]:
    best: tuple[float, XY, XY] = (math.inf, (0.0, 0.0), (0.0, 0.0))
    for ring in a.rings:
        for p in ring:
            d, q = _point_to_parcel(p, b)
            if d < best[0]:
                best = (d, p, q)
    for ring in b.rings:
        for p in ring:
            d, q = _point_to_parcel(p, a)
            if d < best[0]:
                best = (d, q, p)
    return best


#start → end 사이에 도로(또는 필지 없는 곳)만 있는지. 양 끝이 속한 필지(allowed)는 지나가도 된다
def only_road_between(start: XY, end: XY, parcels: list[Parcel], allowed: set[str]) -> bool:
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    steps = max(int(length / PATH_STEP_M), 1)
    for k in range(1, steps):
        t = k / steps
        x, y = start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t
        hit = next((parcel for parcel in parcels if parcel.contains(x, y)), None)
        if hit is None or hit.pnu in allowed or hit.category in ROAD_CATEGORIES:
            continue
        return False
    return True


#후보 필지 경계 위의 점들 (꼭짓점 + PROBE_STEP_M 간격)
def _boundary_points(parcel: Parcel) -> list[XY]:
    points: list[XY] = []
    for ring in parcel.rings:
        for i in range(len(ring)):
            a, b = ring[i - 1], ring[i]
            steps = max(int(math.hypot(b[0] - a[0], b[1] - a[1]) / PROBE_STEP_M), 1)
            points.extend((a[0] + (b[0] - a[0]) * k / steps, a[1] + (b[1] - a[1]) * k / steps) for k in range(steps))
    return points


#후보 필지가 단지와 도로만 사이에 두고 마주 보는 정도 (0 ~ 1). 범위 안 경계점이 없으면 0
def facing_share(candidate: Parcel, own_members: list[Parcel], parcels: list[Parcel], allowed: set[str]) -> float:
    near = clear = 0
    for point in _boundary_points(candidate):
        distance, target = min((_point_to_parcel(point, member) for member in own_members), key=lambda item: item[0])
        if distance > ACROSS_ROAD_MAX_M:
            continue
        near += 1
        if only_road_between(point, target, parcels, allowed):
            clear += 1
    return clear / near if near else 0.0


#=== 건축물대장 ===#
#단지 이름 (총괄표제부 → 없으면 표제부의 건물명). 실패하면 빈 문자열
def _complex_name_sync(pnu: str) -> str:
    parts = parse_pnu(pnu)
    if parts is None:
        return ""
    sigungu, bjdong, plat_gb, bun, ji = parts
    base = {"sigunguCd": sigungu, "bjdongCd": bjdong, "platGbCd": plat_gb, "bun": bun, "ji": ji}
    try:
        rows, _ = building_hub.get_recap_titles(base, 1)
        if not rows:
            rows, _ = building_hub.get_titles(base, 1)
        return next((str(row.get("bldNm") or "").strip() for row in rows if str(row.get("bldNm") or "").strip()), "")
    except Exception as err:
        logger.warning(f"[ Log ] : 단지 이름 조회 실패 {pnu} : {err}")
        return ""


async def fetch_complex_name(pnu: str) -> str:
    return await asyncio.to_thread(_complex_name_sync, pnu)


#건축물대장으로 아파트인지 확인. 반환 : (아파트면 대장, 판정 사유)
#  사유 : apartment · not_apartment(건물은 있으나 아파트가 아님) · no_building(대장 없음) · failed(조회 실패 — 한 번 더 시도한 뒤)
#  조회 실패를 "아파트 아님" 으로 조용히 넘기면 목록에서 단지가 이유 없이 빠진다 → 따로 센다
async def _apartment_ledger(pnu: str) -> tuple[dict | None, str]:
    ledger = await fetch_building_cached(pnu)
    if ledger.get("fallback"):
        ledger = await fetch_building_cached(pnu)
    if ledger.get("fallback"):
        return None, "failed"
    if not ledger.get("has_building"):
        return None, "no_building"
    if is_apartment(ledger.get("main_purpose", ""), ledger.get("etc_purpose", ""), ledger.get("floors", 0)):
        return ledger, "apartment"
    return None, f"not_apartment({ledger.get('main_purpose', '')}/{ledger.get('etc_purpose', '')}/{ledger.get('floors', 0)}층)"


def _year(ymd: str) -> int | None:
    text = (ymd or "").strip()
    return int(text[:4]) if len(text) >= 4 and text[:4].isdigit() else None


async def _build_item(parcel: Parcel, ledger: dict, relation: str, by_pnu: dict[str, Parcel]) -> tuple[dict, set[str]]:
    complex_info = await fetch_apartment_complex_cached(parcel.pnu)
    members = [parcel] + [by_pnu[p] for p in (complex_info.get("annex_pnus") or []) if p in by_pnu and p != parcel.pnu]
    name = await fetch_complex_name(parcel.pnu)
    households = int(complex_info.get("households") or 0) or int(ledger.get("household_count") or 0)
    item = {
        "id": parcel.pnu,
        "name": name or parcel.address or parcel.jibun,
        "address": parcel.address,
        "relation": relation,
        "household_count": households or None,
        "approval_year": _year(ledger.get("approval_ymd", "")),
        "parcels": [{"pnu": m.pnu, "area_m2": m.area_m2, "land_price_per_m2": m.land_price_per_m2} for m in members],
    }
    return item, {m.pnu for m in members}


#=== 진입점 ===#
#반환 : (단지 목록, 건축물대장 조회에 실패해 확인하지 못한 후보 필지 수)
async def get_adjacent_apartments(latitude: float, longitude: float) -> tuple[list[dict], int]:
    box = cadastral_service.box_around(longitude, latitude, SEARCH_RADIUS_M)
    results = await asyncio.gather(
        *(cadastral_service.fetch_tile_features(tile) for tile in cadastral_service.tiles_in_box(box)), return_exceptions=True
    )
    if results and all(isinstance(result, BaseException) for result in results):
        raise RuntimeError("필지 타일 조회가 모두 실패했습니다.")

    by_pnu: dict[str, Parcel] = {}
    for result in results:
        if isinstance(result, BaseException):
            continue
        for feature in result:
            parcel = to_parcel(feature, longitude, latitude)
            if parcel is not None:
                by_pnu.setdefault(parcel.pnu, parcel)
    parcels = list(by_pnu.values())

    #② 사용자 주소의 단지 : 좌표가 들어 있는 필지부터, 없으면 가까운 대지 필지 순으로 아파트를 찾는다
    origin: XY = (0.0, 0.0)
    containing = [p for p in parcels if p.contains(*origin)]
    nearby = sorted(
        ((_point_to_parcel(origin, p)[0], p) for p in parcels if p not in containing and p.category == "대"), key=lambda item: item[0]
    )
    own_parcel, own_ledger = None, None
    own_reasons: list[str] = []
    own_pool = containing + [p for d, p in nearby if d <= SELF_SNAP_M][:3]
    for candidate in own_pool:
        ledger, reason = await _apartment_ledger(candidate.pnu)
        own_reasons.append(f"{candidate.jibun}:{reason}")
        if ledger is not None:
            own_parcel, own_ledger = candidate, ledger
            break
    own_failed = sum(1 for reason in own_reasons if reason.endswith(":failed"))
    if own_parcel is None or own_ledger is None:
        logger.warning(f"[ Log ] : 인접 아파트 ({latitude:.6f}, {longitude:.6f}) 사용자 주소의 단지를 아파트로 확인하지 못함 : {own_reasons}")
        if not own_pool:
            return [], own_failed
        #아파트로 확인하지 못해도 주소의 필지는 돌려준다 — 그 필지만으로 바로 계산할 수 있어야 한다 (confirmed = False)
        own_parcel = own_pool[0]
        own_pnus = {own_parcel.pnu}
        own_item = {
            "id": own_parcel.pnu, "name": own_parcel.address or own_parcel.jibun, "address": own_parcel.address, "relation": "self",
            "household_count": None, "approval_year": None, "confirmed": False,
            "parcels": [{"pnu": own_parcel.pnu, "area_m2": own_parcel.area_m2, "land_price_per_m2": own_parcel.land_price_per_m2}],
        }
    else:
        own_item, own_pnus = await _build_item(own_parcel, own_ledger, "self", by_pnu)
    own_members = [by_pnu[p] for p in own_pnus]

    #③ 단지 경계에서 가까운 대지 필지 (사이에 도로만 있는 것)
    candidates: list[tuple[float, Parcel]] = []
    for parcel in parcels:
        if parcel.pnu in own_pnus or parcel.category != "대":
            continue
        if min(_bbox_gap(parcel, member) for member in own_members) > ACROSS_ROAD_MAX_M:
            continue
        gap = min(boundary_gap(member, parcel)[0] for member in own_members)
        if gap > ACROSS_ROAD_MAX_M:
            continue
        if gap >= ADJACENT_GAP_M and facing_share(parcel, own_members, parcels, own_pnus | {parcel.pnu}) < FACING_MIN_SHARE:
            continue
        candidates.append((gap, parcel))
    candidates.sort(key=lambda item: item[0])
    candidates = candidates[:MAX_CANDIDATES]

    #④ 건축물대장으로 아파트인지 확인 → 단지별로 묶기 (다른 단지의 부속지번으로 이미 들어간 필지는 건너뛴다)
    checked = await bounded_gather((_apartment_ledger(parcel.pnu) for _, parcel in candidates), EXTERNAL_CALL_LIMIT)
    failed = own_failed + sum(1 for _, reason in checked if reason == "failed")
    logger.warning(
        f"[ Log ] : 인접 아파트 ({latitude:.6f}, {longitude:.6f}) 내 단지 {own_parcel.jibun} 필지 {sorted(own_pnus)} / 후보 "
        + ", ".join(f"{parcel.jibun}({gap:.0f}m · {parcel.area_m2:,.0f}㎡)={reason}" for (gap, parcel), (_, reason) in zip(candidates, checked))
    )
    items, used = [own_item], set(own_pnus)
    for (gap, parcel), (ledger, _) in zip(candidates, checked):
        if ledger is None or parcel.pnu in used:
            continue
        relation = "adjacent" if gap < ADJACENT_GAP_M else "across_road"
        item, member_pnus = await _build_item(parcel, ledger, relation, by_pnu)
        item["parcels"] = [p for p in item["parcels"] if p["pnu"] not in used]
        used |= member_pnus
        items.append(item)
    return items, failed
