from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app.auth.session import require_user_id
from app.database.database_connection import get_db
from app.exceptions.exceptions_handler import NotFoundException
from app.models.notification import Notification
from app.schemas.notification import NotificationSettings
from app.services import notification_service

#알림함 라우터
router = APIRouter(
    prefix="/api/v1/notifications",
    tags=["Notification Router"]
)

def _serialize(notification: Notification) -> dict:
    return {
        "id": notification.notification_id,
        "category": notification.category,
        "title": notification.title,
        "message": notification.message,
        "link": notification.link,
        "is_read": notification.is_read,
        "created_at": notification.created_at.isoformat(),
    }

def _get_owned(session: Session, user_id: int, notification_id: int) -> Notification:
    notification = session.execute(
        select(Notification).where(
            Notification.notification_id == notification_id,
            Notification.user_id == user_id,
        )
    ).scalar_one_or_none()
    if notification is None:
        raise NotFoundException("알림을 찾을 수 없습니다.")
    return notification

#알림 목록 API 엔드포인트 (최신순)
@router.get("")
def list_notifications(
    unread_only: bool = Query(False, description="안 읽은 알림만"),
    limit: int = Query(50, ge=1, le=100),
    user_id: int = Depends(require_user_id),
    session: Session = Depends(get_db),
):
    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    notifications = session.execute(
        stmt.order_by(Notification.created_at.desc(), Notification.notification_id.desc()).limit(limit)
    ).scalars().all()
    return {
        "notifications": [_serialize(notification) for notification in notifications],
        "unread_count": notification_service.count_unread(session, user_id),
    }

#안 읽은 알림 개수 API 엔드포인트 (프로필 아이콘 배지용)
@router.get("/unread-count")
def get_unread_count(user_id: int = Depends(require_user_id), session: Session = Depends(get_db)):
    return {"unread_count": notification_service.count_unread(session, user_id)}

#알림 수신 설정 조회 API 엔드포인트
@router.get("/settings", response_model=NotificationSettings)
def get_notification_settings(user_id: int = Depends(require_user_id), session: Session = Depends(get_db)):
    return notification_service.get_settings(session, user_id)

#알림 수신 설정 변경 API 엔드포인트
@router.put("/settings", response_model=NotificationSettings)
def update_notification_settings(
    body: NotificationSettings,
    user_id: int = Depends(require_user_id),
    session: Session = Depends(get_db),
):
    result = notification_service.update_settings(session, user_id, body.model_dump())
    session.commit()
    return result

#전체 읽음 처리 API 엔드포인트
@router.post("/read-all")
def read_all_notifications(user_id: int = Depends(require_user_id), session: Session = Depends(get_db)):
    result = session.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    session.commit()
    return {"updated": result.rowcount, "unread_count": 0}

#단건 읽음 처리 API 엔드포인트
@router.post("/{notification_id}/read")
def read_notification(notification_id: int, user_id: int = Depends(require_user_id), session: Session = Depends(get_db)):
    notification = _get_owned(session, user_id, notification_id)
    notification.is_read = True
    session.commit()
    return _serialize(notification)

#알림 삭제 API 엔드포인트
@router.delete("/{notification_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notification(notification_id: int, user_id: int = Depends(require_user_id), session: Session = Depends(get_db)):
    notification = _get_owned(session, user_id, notification_id)
    session.delete(notification)
    session.commit()
