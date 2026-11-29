from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database.orm import Base

#알림 분류 : organization(조합 가입·승인·제외·탈퇴) | payment(결제 완료)
NOTIFICATION_CATEGORIES = ("organization", "payment")

#알림 DB 모델 ("알림함")
class Notification(Base):
    __tablename__ = "notification"
    __table_args__ = (
        CheckConstraint("category IN ('organization', 'payment')", name="ck_notification_category"),
        #알림함 목록 · 안 읽은 개수 조회용
        Index("ix_notification_user_read", "user_id", "is_read"),
    )

    notification_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.user_id", ondelete="CASCADE"),
        nullable=False,
    )

    category: Mapped[str] = mapped_column(String(20), nullable=False)

    title: Mapped[str] = mapped_column(String(100), nullable=False)

    message: Mapped[str] = mapped_column(String(500), nullable=False)

    #알림을 눌렀을 때 이동할 프론트 경로 (예: /organization)
    link: Mapped[str | None] = mapped_column(String(200), nullable=True)

    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

#알림 수신 설정 DB 모델
#행이 없으면 모든 분류를 받는 것으로 본다
class NotificationSetting(Base):
    __tablename__ = "notification_setting"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.user_id", ondelete="CASCADE"),
        primary_key=True,
    )

    organization_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    payment_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
