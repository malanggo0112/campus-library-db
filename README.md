# 교내 도서 대출 관리 시스템 (Campus Library Loan Management System)

PostgreSQL 16과 Python Flask를 기반으로 구축한 교내 도서 대출·반납·통계 관리 웹 애플리케이션입니다.
단순 CRUD를 넘어 **DB 레벨 무결성 제약조건(`FK`, `CHECK`, `Partial Unique Index`)**, **`SELECT ... FOR UPDATE` 기반 배타적 행 잠금 동시성 제어**, **단일 트랜잭션 롤백**, 그리고 **복합 인덱스 성능 최적화(`EXPLAIN ANALYZE` 4.1배 개선)**를 5,005건 이상의 가상 데이터 환경에서 실증합니다.

- **작성자**: 최서윤 (학번: 2023111996, 1인 팀)
- **시연 동영상 (YouTube)**: https://youtu.be/JV0ufgmOSek

---

## 1. 실행 환경

| 항목 | 버전 / 사양 |
| :--- | :--- |
| **DBMS** | PostgreSQL 16 |
| **언어** | Python 3.12 |
| **프레임워크 / 라이브러리** | Flask, `psycopg2-binary` (`ThreadedConnectionPool`, `maxconn=5`), `python-dotenv`, Werkzeug |
| **실행 서버** | Ubuntu 24.04.5 LTS (실습 서버 웹 포트 `60996`, DB 포트 `5433`) |
| **데이터 규모** | 가상 사용자 51명(관리자 1 + 학생 50), 도서 20권, 누적 대출 이력 5,005건+ (실제 개인정보 미포함) |

---

## 2. 저장소 구성

```text
campus-library-db/
├── README.md
├── docs/
│   ├── 최서윤_user-scenario.md   # 사용자 시나리오 및 권한 명세
│   ├── 최서윤_erd.pdf            # 데이터베이스 ERD
│   ├── 최서윤_spec.xlsx          # 요구사항·기능-함수-질의·테이블·SQL 13종·테스트 13종 명세서
│   ├── 최서윤_report.tex         # XeLaTeX 최종 보고서 원본
│   ├── 최서윤_report.pdf         # 최종 보고서 PDF
│   └── (*.png / erd.pdf)        # 보고서 컴파일용 다이어그램 및 시연 캡처 이미지
├── slides/
│   └── 2023111996 최서윤_발표자료.pdf  # 최종 발표 자료
├── sql/
│   ├── schema.sql               # 테이블, 무결성 제약조건(PK·FK·CHECK·Partial Unique), 복합 인덱스
│   └── seed.sql                 # 가상 초기 데이터 (사용자 51명, 도서 20권, 대출 이력 5,005건+)
├── app.py                       # Flask 웹 애플리케이션 및 대표 SQL 13종
├── templates/                   # Jinja2 HTML 템플릿 (books, login, my_loans, admin_stats)
├── tests/
│   └── verify_all.py            # 무결성·롤백·동시성·EXPLAIN ANALYZE 자동 검증 스크립트
├── requirements.txt             # Python 의존성 패키지 목록
├── .env.example                 # DB 접속 환경변수 템플릿 (비밀번호 미포함)
└── .gitignore                   # .env, venv, 캐시 파일 제외 설정
```

---

## 3. 실행 절차 (복사 후 바로 실행 가능)

### 1) 스키마 생성 및 초기 데이터 입력 (PostgreSQL 16)
빈 데이터베이스에서 아래 순서대로 스키마와 가상 데이터를 생성합니다. (실습 서버 기준 호스트 `127.0.0.1`, 포트 `5433`, DB명·계정명은 본인 환경에 맞게 변경)

```bash
psql -h 127.0.0.1 -p 5433 -U csy2023 -d csy2023 -f sql/schema.sql
psql -h 127.0.0.1 -p 5433 -U csy2023 -d csy2023 -f sql/seed.sql
```

### 2) 가상환경 생성 및 패키지 설치
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3) 접속 정보 설정 (`.env`)
`.env.example`을 복사해 `.env` 파일을 생성한 뒤, `DB_PASSWORD`와 `FLASK_SECRET_KEY`에 실제 값을 입력합니다. (`.env`는 `.gitignore`에 등록되어 저장소에 올라가지 않습니다.)

```bash
cp .env.example .env
nano .env
```

### 4) 웹 애플리케이션 실행
```bash
source venv/bin/activate
python3 app.py
```

실행 후 브라우저에서 `http://127.0.0.1:60996/books` (또는 실습 서버 주소 `http://203.252.136.17:60996/books`)로 접속합니다.

---

## 4. 시연 상황별 실행 방법 (4가지 핵심 시나리오)

> **참고 (테스트 가상 계정)**
> - 일반 학생: `stu001` / `pass1234` (동시성 검증 계정: `stu002`, `stu003`)
> - 관리자(사서): `admin01` / `admin1234`

### ① 정상 실행과 결과 검증 (웹 브라우저)
1. `python3 app.py`로 웹 서버를 실행하고 `/books`에 접속합니다.
2. **복합 검색 (`QRY-01`)**: 저자명 입력칸에 `톨킨` 입력 후 **[검색]** 클릭(3권 필터링 확인) → **[초기화]** 클릭(전체 20권, 3페이지 확인).
3. **로그인 및 대출 (`QRY-12`, `QRY-02~04`)**: `/login`에서 `stu001` / `pass1234`로 로그인 → `반지의 제왕`(재고 `3/5`)의 **[대출하기]** 클릭 → 잔여 재고가 `2/5`로 차감됨을 확인.
4. **이력 조회 및 반납 (`QRY-05`, `QRY-07~09`)**: 상단 **[내 대출 이력]**(`/my-loans`) 클릭 → 방금 대출한 도서의 **[반납하기]** 클릭 → 상태 `반납완료`·반납일시 기록 및 `/books` 재고 `3/5` 복구 확인.
5. **관리자 통계 (`QRY-06, 10, 11`)**: 로그아웃 후 `admin01` / `admin1234`로 로그인 → **[관리자 통계]**(`/admin/stats`)에서 분류별 집계, CTE 인기 도서 TOP 5, 월별 대출 추이 확인.

### ② 동시 트랜잭션 (`SELECT ... FOR UPDATE` 행 잠금 경합)
공용 DB 연결 수 제한 준수를 위해 실행 중이던 웹 서버를 `Ctrl + C`로 종료한 뒤 자동 검증 스크립트를 실행합니다.

```bash
python3 tests/verify_all.py
```

- 출력의 **`[2] 동시성 제어 (SELECT ... FOR UPDATE)`** 구간(`CONC-01`)에서 잔여 재고 1권인 `book_id=5`(데이터베이스 시스템)에 `stu002`와 `stu003`이 `threading.Barrier(2)`로 동시 대출을 요청합니다.
- 두 스레드(`stu002`, `stu003`) 중 행 잠금을 먼저 선점한 1건만 커밋(`SUCCESS`)되고, 나머지 1건은 선행 커밋 완료까지 대기한 뒤 갱신된 재고 `0`을 확인해 거절(`FAIL`, 재고 부족)됩니다. 최종 재고 `0`(초과 대출 0건)을 검증한 뒤 재시연을 위해 1권으로 자동 원복됩니다.

### ③ 잘못된 입력 (무결성 제약조건 위반 차단)
- **웹 UI 확인**: `/books`에서 재고가 `0`권인 `컴퓨터 네트워킹`의 품절 버튼이 비활성화되어 대출이 차단됨을 확인합니다.
- **자동 검증 확인**: `python3 tests/verify_all.py` 출력의 **`[1] 무결성 제약조건 및 롤백`** 구간(`TC-01`~`TC-04`)에서 아래 4가지 비정상 요청이 모두 DB 오류와 함께 롤백됨을 확인합니다.
  - `TC-01`: 재고 0권 도서(`book_id=6`) 대출 시도 차단
  - `TC-02`: 미존재 `book_id=9999` 삽입 시 외래키(`loans_book_id_fkey`) 위반 롤백
  - `TC-03`: 재고 `-1` 강제 수정 시 `CHECK(books_check)` 위반 롤백
  - `TC-04`: 미반납 동일 도서 중복 대출 시 부분 유니크(`uq_loans_active_user_book`) 위반 롤백

### ④ 실행 중 중단과 롤백 (트랜잭션 원자성)
- `python3 tests/verify_all.py` 출력의 **`TC-05`** 구간에서 단일 트랜잭션 내 1단계로 `book_id=1`의 재고를 차감한 직후, 2단계에서 존재하지 않는 `ghost_user_999` 삽입으로 강제 외래키 오류를 발생시킵니다.
- `ROLLBACK` 수행 후 1단계 재고 차감까지 모두 원복되어 재고(`3 -> 3`)와 전체 대출 이력 건수가 변동 없이 유지됨을 확인합니다.

---

## 5. 시연 동영상

- **YouTube (일부 공개)**: https://youtu.be/JV0ufgmOSek
