from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database.orm import Base

#개인 분석 저장 DB 모델 ("내 폴더")
#scenario_data 는 조합 기준안과 같은 형식(OrganizationScenarioRequest)이라 분석 화면에서 그대로 복원할 수 있다
class SavedAnalysis(Base):
    __tablename__ = "saved_analysis"

    analysis_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(String(60), nullable=False)

    #재개발 | 재건축 (분석 당시 판정 결과, 모르면 NULL)
    project_type: Mapped[str | None] = mapped_column(String(10), nullable=True)

    #분석을 시작한 주소 (지도로 찾은 경우 역지오코딩 주소)
    address: Mapped[str | None] = mapped_column(String(200), nullable=True)

    scenario_data: Mapped[dict] = mapped_column(JSON, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
