# 교내 도서 대출 관리 시스템 (Campus Library Loan Management System)

데이터베이스 시스템 팀 프로젝트 (1인 팀: 최서윤 / 2023111996)  
PostgreSQL 16과 Python(Flask)을 기반으로 **데이터 무결성 제약조건**, **`SELECT ... FOR UPDATE` 기반 원자적 트랜잭션 및 동시성 제어**, **복합 인덱스 성능 최적화(`EXPLAIN ANALYZE`)**를 구현하고 검증한 교내 도서 대출 관리 웹 애플리케이션입니다.

---

## 1. 주요 기능

- **인증 및 역할 기반 접근 제어 (RBAC)**: PBKDF2-SHA256 비밀번호 해시 검증, 일반 사용자(`user`)와 관리자(`admin`) 권한 분리
- **도서 복합 조건 검색**: 도서명·저자명 부분 일치(`ILIKE`), 분류 필터, 다중 정렬 및 페이지네이션 (`QRY-01`)
- **원자적 도서 대출 및 반납 트랜잭션**: `SELECT ... FOR UPDATE` 배타적 행 잠금으로 동시 경합 시 초과 대출·음수 재고 방지 (`QRY-02~04`, `QRY-07~09`)
- **사용자 누적 대출 이력 조회**: `loans`–`books` JOIN 및 복합 인덱스(`idx_loans_user_date`) 기반 최신순 조회 (`QRY-05`)
- **관리자 통계 보고서 및 도서 관리**: 기간별·분류별 집계(`QRY-06`), CTE 기반 인기 도서 TOP 5(`QRY-10`), 월별 대출 추이(`QRY-11`), 신규 도서 등록(`QRY-13`)
- **서버 리소스 보호**: `ThreadedConnectionPool(minconn=1, maxconn=5)`으로 DB 동시 연결 수 5개 이하 제한, `.env` 환경변수 분리

---

## 2. 디렉토리 구조

```text
campus_library/
├── app.py                      # Flask 웹 애플리케이션 (대표 SQL QRY-01 ~ QRY-13)
├── requirements.txt            # Python 의존성 목록
├── .env.example                # 환경변수 설정 템플릿 (실제 .env는 .gitignore로 제외)
├── .gitignore                  # 민감 파일(.env, venv/, __pycache__/) 제외 설정
├── sql/
│   ├── schema.sql              # 테이블(users, books, loans), 제약조건, 인덱스 정의
│   ├── seed.sql                # 가상 데이터 생성 (사용자 51, 도서 20, 대출 이력 5,005건)
│   └── queries.sql             # 대표 SQL 13개 모음
├── templates/                  # Jinja2 HTML 템플릿 (base, login, books, my_loans, admin_stats)
├── tests/
│   └── verify_all.py           # 무결성·롤백·동시성·EXPLAIN ANALYZE 자동 검증 스크립트
└── docs/                       # 제출 문서 (ERD, 명세서, 사용자 시나리오, 검증 보고서)
```

---

## 3. 설치 및 실행 방법

### 3.1 환경 설정 및 패키지 설치
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3.2 환경변수 파일(`.env`) 작성
`.env.example`을 복사해 `.env` 파일을 만들고 본인 DB 접속 정보를 입력합니다.
```bash
cp .env.example .env
```
```ini
DB_HOST=127.0.0.1
DB_PORT=5433
DB_NAME=csy2023
DB_USER=csy2023
DB_PASSWORD=<본인_DB_비밀번호>
FLASK_SECRET_KEY=<임의_시크릿_키>
PORT=60996
```

### 3.3 데이터베이스 초기화 (`schema.sql`, `seed.sql`)
```bash
set -a && source .env && set +a
PGPASSWORD="$DB_PASSWORD" psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f sql/schema.sql
PGPASSWORD="$DB_PASSWORD" psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f sql/seed.sql
```

### 3.4 웹 서버 실행
```bash
python3 app.py
# 접속 주소: http://203.252.136.17:60996
```

### 3.5 시연용 가상 계정
- **일반 사용자**: `stu001` / `pass1234`
- **관리자**: `admin01` / `admin1234`

---

## 4. 4대 검증 실행 방법 및 결과 요약

```bash
python3 tests/verify_all.py
```

- **무결성 및 트랜잭션 롤백 (TC-01 ~ TC-05)**: 재고 0권 대출 차단, FK 위반, 음수 재고 CHECK 위반, 중복 대출 Partial Unique 위반, 트랜잭션 중간 강제 오류 전체 롤백 — **5건 모두 PASS**
- **동시성 제어 (`FOR UPDATE`)**: 재고 1권 남은 `book_id=5`에 2개 스레드 동시 대출 요청 → 1건 성공(`157.6 ms`), 1건 대기 후 재고 부족 거절(`309.2 ms`), 최종 재고 `0` — **PASS**
- **인덱스 성능 최적화 (`EXPLAIN (ANALYZE, BUFFERS)`, 5,006건 기준)**:
  - **QRY-05 (`idx_loans_user_date`)**: 실행 시간 `0.237 ms → 0.058 ms` (**4.1배 개선**), 읽은 버퍼 `709 → 21` (**97.0% 감소**)
  - **QRY-06 (`idx_loans_date_status`)**: 실행 시간 `1.041 ms → 0.251 ms` (**4.1배 개선**), 읽은 버퍼 `48 → 20` (**58.3% 감소**)
