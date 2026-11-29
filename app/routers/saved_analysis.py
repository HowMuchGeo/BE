from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.auth.session import require_user_id
from app.database.database_connection import get_db
from app.exceptions.exceptions_handler import BadRequestException, NotFoundException
from app.models.saved_analysis import SavedAnalysis
from app.schemas.saved_analysis import SavedAnalysisCreate, SavedAnalysisUpdate

#내 폴더 (개인 분석 저장) 라우터
router = APIRouter(
    prefix="/api/v1/analyses",
    tags=["Saved Analysis Router"]
)

#사용자당 저장 가능한 분석 개수
MAX_SAVED_ANALYSES = 100

#목록용 요약 (scenario 전체는 내려주지 않는다)
def _summary(analysis: SavedAnalysis) -> dict:
    scenario = analysis.scenario_data or {}
    return {
        "id": analysis.analysis_id,
        "name": analysis.name,
        "project_type": analysis.project_type,
        "address": analysis.address,
        "parcel_count": len(scenario.get("pnus") or []),
        "zoning": scenario.get("zoning"),
        "created_at": analysis.created_at.isoformat(),
        "updated_at": analysis.updated_at.isoformat(),
    }

#단건 응답 (분석 화면 복원용 scenario 포함)
def _detail(analysis: SavedAnalysis) -> dict:
    return {**_summary(analysis), "scenario": analysis.scenario_data}

#본인 소유 분석 조회. 다른 사람 것이면 존재하지 않는 것처럼 404
def _get_owned(session: Session, user_id: int, analysis_id: int) -> SavedAnalysis:
    analysis = session.execute(
        select(SavedAnalysis).where(
            SavedAnalysis.analysis_id == analysis_id,
            SavedAnalysis.user_id == user_id,
        )
    ).scalar_one_or_none()
    if analysis is None:
        raise NotFoundException("저장된 분석을 찾을 수 없습니다.")
    return analysis

#내 폴더 목록 API 엔드포인트 (최근 수정 순)
@router.get("")
def list_saved_analyses(user_id: int = Depends(require_user_id), session: Session = Depends(get_db)):
    analyses = session.execute(
        select(SavedAnalysis)
        .where(SavedAnalysis.user_id == user_id)
        .order_by(SavedAnalysis.updated_at.desc(), SavedAnalysis.analysis_id.desc())
    ).scalars().all()
    return {"analyses": [_summary(analysis) for analysis in analyses]}

#저장된 분석 단건 조회 API 엔드포인트
@router.get("/{analysis_id}")
def get_saved_analysis(analysis_id: int, user_id: int = Depends(require_user_id), session: Session = Depends(get_db)):
    return _detail(_get_owned(session, user_id, analysis_id))

#분석 저장 API 엔드포인트
@router.post("", status_code=status.HTTP_201_CREATED)
def create_saved_analysis(
    body: SavedAnalysisCreate,
    user_id: int = Depends(require_user_id),
    session: Session = Depends(get_db),
):
    saved_count = session.execute(
        select(func.count()).select_from(SavedAnalysis).where(SavedAnalysis.user_id == user_id)
    ).scalar_one()
    if saved_count >= MAX_SAVED_ANALYSES:
        raise BadRequestException(f"내 폴더에는 최대 {MAX_SAVED_ANALYSES}개까지 저장할 수 있습니다. 사용하지 않는 분석을 삭제해 주세요.")

    analysis = SavedAnalysis(
        user_id=user_id,
        name=body.name,
        project_type=body.project_type,
        address=body.address,
        scenario_data=body.scenario.model_dump(mode="json"),
    )
    session.add(analysis)
    session.commit()
    session.refresh(analysis)
    return _detail(analysis)

#분석 이름 변경 API 엔드포인트
@router.patch("/{analysis_id}")
def rename_saved_analysis(
    analysis_id: int,
    body: SavedAnalysisUpdate,
    user_id: int = Depends(require_user_id),
    session: Session = Depends(get_db),
):
    analysis = _get_owned(session, user_id, analysis_id)
    analysis.name = body.name
    session.commit()
    session.refresh(analysis)
    return _summary(analysis)

#분석 삭제 API 엔드포인트
@router.delete("/{analysis_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_analysis(analysis_id: int, user_id: int = Depends(require_user_id), session: Session = Depends(get_db)):
    analysis = _get_owned(session, user_id, analysis_id)
    session.delete(analysis)
    session.commit()
