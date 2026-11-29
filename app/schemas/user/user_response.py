from pydantic import BaseModel

#회원가입 응답 스키마
class UserSignUpResponse(BaseModel):
    user_id: int
    name: str
    age: int | None = None
    phone_number: str
