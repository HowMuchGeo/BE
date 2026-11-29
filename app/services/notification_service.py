from typing import Literal
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models.notification import Notification, NotificationSetting

NotificationCategory = Literal["organization", "payment"]

#분류별 수신 설정 컬럼
_SETTING_FIELDS: dict[str, str] = {
    "organization": "organization_enabled",
    "payment": "payment_enabled",
}

#사용자 알림 수신 설정 조회 (행이 없으면 기본값 : 모두 수신)
def get_settings(session: Session, user_id: int) -> dict[str, bool]:
    setting = session.get(NotificationSetting, user_id)
    return {
        category: bool(getattr(setting, field)) if setting else True
        for category, field in _SETTING_FIELDS.items()
    }

#사용자 알림 수신 설정 변경 (커밋은 호출한 쪽에서 한다)
def update_settings(session: Session, user_id: int, values: dict[str, bool]) -> dict[str, bool]:
    setting = session.get(NotificationSetting, user_id)
    if setting is None:
        setting = NotificationSetting(user_id=user_id, organization_enabled=True, payment_enabled=True)
        session.add(setting)
    for category, enabled in values.items():
        setattr(setting, _SETTING_FIELDS[category], bool(enabled))
    #방금 add 한 행은 autoflush=False 세션에서 session.get 으로 다시 찾을 수 없다 (DB 에 아직 없음).
    #  다시 조회하지 않고 이 객체에서 바로 읽는다
    return {category: bool(getattr(setting, field)) for category, field in _SETTING_FIELDS.items()}

#알림 생성. 사용자가 해당 분류를 꺼 두었으면 만들지 않는다 (커밋은 호출한 쪽 트랜잭션에 맡긴다)
def notify(
    session: Session,
    user_id: int,
    category: NotificationCategory,
    title: str,
    message: str,
    link: str | None = None,
) -> Notification | None:
    if not get_settings(session, user_id)[category]:
        return None
    notification = Notification(
        user_id=user_id,
        category=category,
        title=title,
        message=message,
        link=link,
        is_read=False,
    )
    session.add(notification)
    return notification

#안 읽은 알림 개수
def count_unread(session: Session, user_id: int) -> int:
    return session.execute(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
    ).scalar_one()
