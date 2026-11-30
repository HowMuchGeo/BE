from fastapi import APIRouter, Request
from app.exceptions.exceptions_handler import ServiceUnavailableException, UnauthorizedException
from app.schemas.apartment.apartment_request import AdjacentApartmentsRequest
from app.schemas.apartment.apartment_response import AdjacentApartmentsResponse
from app.services import apartment_service
import logging

#재건축 대상 아파트 API 라우터 설정
router = APIRouter(
    prefix="/api/v1",
    tags=["Apartment Router"]
)

#백엔드 Logger
logger = logging.getLogger(__name__)

#주소지 인접 아파트 목록 API 엔드포인트 (크레딧을 쓰지 않는다)
@router.post(
    "/apartments/adjacent",
    response_model=AdjacentApartmentsResponse,
    summary="사용자 주소의 아파트 단지 + 붙어 있거나 도로 하나를 두고 마주 보는 아파트 단지",
)
async def get_adjacent_apartments(req: AdjacentApartmentsRequest, request: Request):
    if request.session.get("user_id") is None:
        raise UnauthorizedException("로그인이 필요합니다.")

    try:
        apartments, unchecked = await apartment_service.get_adjacent_apartments(req.latitude, req.longitude)
    except Exception as err:
        logger.warning(f"[ Log ] : Apartment API 호출 실패 : ({req.latitude}, {req.longitude}) : {err}")
        raise ServiceUnavailableException("아파트 목록을 불러오는 중 오류가 발생했습니다.")

    return {"apartments": apartments, "unchecked_count": unchecked}
