from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from app.database.orm import Base

#사용자 테이블 구조 정의
#로그인 ID 는 휴대폰 번호(숫자만, 하이픈 없이 저장)다
class User(Base):
    __tablename__ = "user"

    user_id: Mapped[int] = mapped_column(
        Integer,
        primary_key = True,
        autoincrement = True,
    )

    #이름 (화면 표시용, 중복 허용)
    name: Mapped[str] = mapped_column(
        String(50),
        nullable = False,
    )

    #나이 (회원가입 시 입력. 이전 가입 계정은 비어 있다)
    age: Mapped[int | None] = mapped_column(
        Integer,
        nullable = True,
    )

    #휴대폰 번호 : 01012345678 형태로 정규화해 저장
    phone_number: Mapped[str] = mapped_column(
        String(11),
        unique = True,
        index = True,
        nullable = False,
    )

    password: Mapped[str] = mapped_column(
        String(255),
        nullable = False,
    )
