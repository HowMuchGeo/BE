from fastapi import APIRouter, status, Depends, Request
from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.database.database_connection import get_db
from app.models.user import User
from app.auth.encrypt import password_manager
from app.schemas.user.user_request import (
    UserLoginRequest,
    UserPasswordChangeRequest,
    UserProfileUpdateRequest,
    UserSignUpRequest,
    normalize_phone_number,
)
from app.auth.session import require_user_id
from app.schemas.user.user_response import UserSignUpResponse
from app.exceptions.exceptions_handler import BadRequestException, ConflictException, UnauthorizedException, UnprocessableException
from app.services.credit_service import get_daily_credits
from app.services.organization_service import get_active_organization, get_role

#User 라우터
router = APIRouter(
    prefix="/api/v1",
    tags=["User Router"]
)

#회원가입 API 엔드포인트
#모든 계정은 개인 계정으로 생성된다. 조합장은 가입 후 조합 플랜을 결제하면 된다
@router.post(
    "/user/signup",
    status_code = status.HTTP_201_CREATED,
    response_model = UserSignUpResponse
)
def signup_user_handler(body: UserSignUpRequest, session: Session = Depends(get_db)):

    #같은 휴대폰 번호로 가입된 계정이 있는지 확인
    exists = session.execute(
        select(User.user_id).where(User.phone_number == body.phone_number)
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictException("이미 가입된 휴대폰 번호입니다.")

    #비밀번호 암호화 후 저장
    user = User(
        name = body.name,
        age = body.age,
        phone_number = body.phone_number,
        password = password_manager.hash_password(body.password),
    )
    session.add(user)

    #동시 가입 요청으로 unique 제약에 걸린 경우도 409 로 응답
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ConflictException("이미 가입된 휴대폰 번호입니다.")

    return {
        "user_id": user.user_id,
        "name": user.name,
        "age": user.age,
        "phone_number": user.phone_number,
    }

#전화번호 중복 확인 API 엔드포인트 (회원가입 「중복 확인」 버튼)
#  형식이 틀리면 422, 이미 가입된 번호면 available = false
@router.get(
    "/user/phone-availability",
    status_code = status.HTTP_200_OK,
)
def check_phone_availability_handler(phone_number: str, session: Session = Depends(get_db)):
    try:
        normalized = normalize_phone_number(phone_number)
    except ValueError:
        raise UnprocessableException("잘못된 전화번호입니다.")
    exists = session.execute(
        select(User.user_id).where(User.phone_number == normalized)
    ).scalar_one_or_none()
    return {"phone_number": normalized, "available": exists is None}

#로그인 API 엔드포인트
@router.post(
    "/user/login",
    status_code = status.HTTP_200_OK
)
def login_user_handler(request:Request, body: UserLoginRequest, session: Session = Depends(get_db)):

    #휴대폰 번호로 사용자 조회
    user = session.execute(
        select(User).where(User.phone_number == body.phone_number)
    ).scalar_one_or_none()

    #비밀번호 검증 및 필요시 해시 업데이트 (사용자가 없으면 검증 실패로 처리)
    is_valid, new_hash = (False, None) if user is None else password_manager.verify_and_update_password(
        plain_password=body.password,
        hashed_password=user.password
    )

    #계정 존재 여부가 드러나지 않도록 같은 메시지로 응답
    if not is_valid:
        raise UnauthorizedException("휴대폰 번호 또는 비밀번호가 일치하지 않습니다.")

    #비밀번호 해시가 업데이트되었다면 데이터베이스에 반영
    if new_hash:
        user.password = new_hash
        session.commit()

    #로그인 성공 시 세션에 사용자 ID 저장
    request.session.clear()
    request.session["user_id"] = user.user_id
    return {"message": "로그인에 성공했습니다."}

#로그아웃 API 엔드포인트
@router.post(
    "/user/logout",
    status_code = status.HTTP_200_OK
)
def logout_user_handler(request: Request):

    #로그인 상태 확인
    if "user_id" not in request.session:
        raise UnauthorizedException("로그인 상태가 아닙니다.")

    #세션에서 사용자 ID 제거
    request.session.clear()
    return {"message":"로그아웃에 성공했습니다."}

#사용자 정보 조회 API 엔드포인트
@router.get(
    "/user/info",
    status_code = status.HTTP_200_OK
)
def get_user_info_handler(request: Request, session: Session = Depends(get_db)):

    #로그인 상태 확인
    if "user_id" not in request.session:
        raise UnauthorizedException("로그인 상태가 아닙니다.")

    user_id = request.session["user_id"]

    #사용자 정보 조회
    user = session.execute(
        select(User).where(
            User.user_id == user_id
        )
    ).scalar_one_or_none()

    #사용자가 존재하지 않으면 UnauthorizedException 발생
    if not user:
        raise UnauthorizedException("사용자를 찾을 수 없습니다.")

    return {
        "user_id": user.user_id,
        "name": user.name,
        "age": user.age,
        "phone_number": user.phone_number,
        #personal | leader | member
        "role": get_role(session, user.user_id),
    }

#로그인 사용자 조회 (세션은 있는데 계정이 삭제된 경우 401)
def _get_current_user(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise UnauthorizedException("사용자를 찾을 수 없습니다.")
    return user

#이름 변경 API 엔드포인트
@router.patch(
    "/user/profile",
    status_code=status.HTTP_200_OK,
    response_model=UserSignUpResponse,
)
def update_user_profile_handler(
    body: UserProfileUpdateRequest,
    user_id: int = Depends(require_user_id),
    session: Session = Depends(get_db),
):
    user = _get_current_user(session, user_id)
    user.name = body.name
    session.commit()
    return {"user_id": user.user_id, "name": user.name, "age": user.age, "phone_number": user.phone_number}

#비밀번호 변경 API 엔드포인트
@router.patch(
    "/user/password",
    status_code=status.HTTP_200_OK,
)
def change_user_password_handler(
    body: UserPasswordChangeRequest,
    user_id: int = Depends(require_user_id),
    session: Session = Depends(get_db),
):
    user = _get_current_user(session, user_id)

    #현재 비밀번호 확인
    if not password_manager.verify_password(body.current_password, user.password):
        raise BadRequestException("현재 비밀번호가 일치하지 않습니다.")
    if body.current_password == body.new_password:
        raise BadRequestException("새 비밀번호가 현재 비밀번호와 같습니다.")

    user.password = password_manager.hash_password(body.new_password)
    session.commit()
    return {"message": "비밀번호를 변경했습니다."}

#사용자 크레딧 조회 API 엔드포인트
@router.get(
    "/user/credits",
    status_code=status.HTTP_200_OK,
)
async def get_user_credits_handler(request: Request, session: Session = Depends(get_db)):

    #로그인된 사용자 ID 조회
    user_id = request.session.get("user_id")
    if user_id is None:
        raise UnauthorizedException("로그인이 필요합니다.")
    user_id = int(user_id)

    #사용자가 활성 조합에 소속되어 무제한 크레딧이 제공된다면 무한 제공값으로 반환
    organization = get_active_organization(session, user_id)
    if organization:
        return {
            "credits_remaining": -1,
            "daily_credits_remaining": -1,
            "purchased_credits": 0,
            "daily_credit_limit": -1,
            "resets_at": organization.paid_until.isoformat(),
            "unlimited": True,
        }

    #개인 사용자라면 잔여 기본 크레딧 반환
    result = await get_daily_credits(user_id)
    return {**result, "unlimited": False}

#사용자 크레딧 초기화 API 엔드포인트
@router.post(
    "/user/credits/reset",
    status_code=status.HTTP_200_OK,
)
async def reset_user_credits_handler(request: Request, session: Session = Depends(get_db)):

    #로그인된 사용자 ID 확인
    user_id = request.session.get("user_id")
    if user_id is None:
        raise UnauthorizedException("로그인이 필요합니다.")

    #사용자가 조합 소속이라 무제한 크레딧이 가능한 상황이라면 크레딧 충전 실패 반환
    if get_active_organization(session, int(user_id)):
        raise BadRequestException("활성 조합 플랜 이용자는 크레딧 충전이 필요하지 않습니다.")

    raise BadRequestException("크레딧은 결제 승인 후 충전됩니다. 크레딧 구매 화면을 이용해 주세요.")
