from pydantic import BaseModel

#알림 수신 설정 요청 · 응답 스키마
class NotificationSettings(BaseModel):
    organization: bool
    payment: bool
