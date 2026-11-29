from fastapi import Request
from app.exceptions.exceptions_handler import UnauthorizedException

#로그인된 사용자 ID 를 돌려주는 의존성 함수 (로그인 안 되어 있으면 401)
def require_user_id(request: Request) -> int:
    user_id = request.session.get("user_id")
    if user_id is None:
        raise UnauthorizedException("로그인이 필요합니다.")
    return int(user_id)
