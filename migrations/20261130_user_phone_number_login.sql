-- =====================================================================
-- 20261130 로그인 ID 를 이메일/아이디 → 휴대폰 번호로 전환 (PostgreSQL)
--
-- user 테이블 변경
--   user_name (아이디, UK) → name (이름, 중복 허용)
--   email     (UK)         → 삭제
--   phone_number (UK)      → 추가 (숫자만 11자리 이하, 예: 01012345678)
--
-- 기존 계정 처리
--   user_name 이 휴대폰 번호 형식(하이픈 포함 가능)이면 phone_number 로 옮긴다.
--   형식이 맞지 않는 계정은 phone_number 가 NULL 로 남아 로그인할 수 없으며,
--   이런 계정이 하나라도 있으면 NOT NULL 제약을 걸지 않고 NOTICE 로 개수를 알린다.
--   → 직접 번호를 채운 뒤 ALTER TABLE "user" ALTER COLUMN phone_number SET NOT NULL; 실행
--
-- 실행: psql "$POSTGRESQL_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/20261130_user_phone_number_login.sql
-- 신규 DB 는 이 스크립트 없이 서버 기동 시 create_all 로 새 구조가 생성된다.
-- =====================================================================
BEGIN;

ALTER TABLE "user" ADD COLUMN phone_number VARCHAR(11);

UPDATE "user"
SET phone_number = regexp_replace(user_name, '\D', '', 'g')
WHERE regexp_replace(user_name, '\D', '', 'g') ~ '^(010[0-9]{8}|01[16789][0-9]{7,8})$';

-- 같은 번호가 여러 계정에 들어가면 unique 인덱스 생성이 실패하므로, 가장 먼저 가입한 계정만 남긴다
UPDATE "user" u
SET phone_number = NULL
WHERE phone_number IS NOT NULL
  AND EXISTS (
      SELECT 1 FROM "user" o
      WHERE o.phone_number = u.phone_number AND o.user_id < u.user_id
  );

CREATE UNIQUE INDEX ix_user_phone_number ON "user" (phone_number);

-- user_name → name (이름은 중복 허용)
ALTER TABLE "user" DROP CONSTRAINT IF EXISTS user_user_name_key;
ALTER TABLE "user" RENAME COLUMN user_name TO name;
ALTER TABLE "user" ALTER COLUMN name TYPE VARCHAR(50) USING left(name, 50);

-- email 삭제 (ix_user_email 인덱스도 함께 삭제된다)
ALTER TABLE "user" DROP COLUMN email;

DO $$
DECLARE
    missing INTEGER;
BEGIN
    SELECT count(*) INTO missing FROM "user" WHERE phone_number IS NULL;
    IF missing = 0 THEN
        ALTER TABLE "user" ALTER COLUMN phone_number SET NOT NULL;
    ELSE
        RAISE NOTICE '휴대폰 번호가 없는 계정 % 개 : 번호를 채운 뒤 phone_number 에 NOT NULL 을 걸어 주세요.', missing;
    END IF;
END $$;

COMMIT;
