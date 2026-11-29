-- =====================================================================
-- 20261130b 회원가입 나이 입력 (PostgreSQL)
--   user.age 추가. 이전에 가입한 계정은 비어 있다 (nullable)
--
-- 실행: psql "$POSTGRESQL_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/20261130b_user_age.sql
-- 신규 DB 는 이 스크립트 없이 서버 기동 시 create_all 로 생성된다.
-- =====================================================================
ALTER TABLE "user" ADD COLUMN IF NOT EXISTS age INTEGER;
