-- ============================================================
-- 교내 도서 대출 관리 시스템 대표 SQL 모음 (QRY-01 ~ QRY-13)
-- PostgreSQL 16 기준
-- ============================================================

-- [QRY-01] 도서 복합 조건 검색 + 정렬 + 페이지네이션
SELECT book_id, title, author, category, total_stock, stock
FROM books
WHERE title ILIKE '%반지%' AND author ILIKE '%톨킨%'
ORDER BY book_id ASC
LIMIT 8 OFFSET 0;

-- [QRY-02] 대출 트랜잭션 1단계: 배타적 행 잠금 조회 (FOR UPDATE)
SELECT book_id, title, stock
FROM books
WHERE book_id = 1
FOR UPDATE;

-- [QRY-03] 대출 트랜잭션 2단계: 조건부 재고 차감
UPDATE books
SET stock = stock - 1
WHERE book_id = 1 AND stock > 0;

-- [QRY-04] 대출 트랜잭션 3단계: 대출 이력 등록
INSERT INTO loans (user_id, book_id, status)
VALUES ('stu001', 1, '대출중')
RETURNING loan_id;

-- [QRY-05] 사용자 누적 대출 이력 조회 (JOIN + 정렬 + 페이지네이션)
SELECT l.loan_id, b.book_id, b.title, b.author, b.category,
       l.loan_date, l.return_date, l.status
FROM loans l
JOIN books b ON l.book_id = b.book_id
WHERE l.user_id = 'stu001'
ORDER BY l.loan_date DESC
LIMIT 15 OFFSET 0;

-- [QRY-06] 관리자 기간별·분류별 대출 통계 집계 (JOIN + GROUP BY)
SELECT b.category,
       COUNT(*) AS loan_count,
       SUM(CASE WHEN l.status = '대출중' THEN 1 ELSE 0 END) AS active_count
FROM loans l
JOIN books b ON l.book_id = b.book_id
WHERE l.loan_date >= CURRENT_TIMESTAMP - INTERVAL '180 days'
GROUP BY b.category
ORDER BY loan_count DESC;

-- [QRY-07] 반납 트랜잭션 1단계: 본인 대출 건 행 잠금 조회
SELECT loan_id, book_id, status
FROM loans
WHERE loan_id = 5001 AND user_id = 'stu011'
FOR UPDATE;

-- [QRY-08] 반납 트랜잭션 2단계: 대출 상태 및 반납일시 갱신
UPDATE loans
SET status = '반납완료', return_date = CURRENT_TIMESTAMP
WHERE loan_id = 5001;

-- [QRY-09] 반납 트랜잭션 3단계: 도서 재고 복구
UPDATE books
SET stock = stock + 1
WHERE book_id = 1;

-- [QRY-10] 기간 내 인기 도서 TOP 5 (CTE + JOIN + 집계)
WITH recent_book_loans AS (
    SELECT book_id,
           COUNT(*) AS loan_count,
           SUM(CASE WHEN status = '대출중' THEN 1 ELSE 0 END) AS active_count
    FROM loans
    WHERE loan_date >= CURRENT_TIMESTAMP - INTERVAL '180 days'
    GROUP BY book_id
)
SELECT b.book_id, b.title, b.author, b.category,
       r.loan_count, r.active_count, b.stock
FROM recent_book_loans r
JOIN books b ON r.book_id = b.book_id
ORDER BY r.loan_count DESC, b.book_id ASC
LIMIT 5;

-- [QRY-11] 월별 대출 추이 집계 (DATE_TRUNC + GROUP BY)
SELECT TO_CHAR(DATE_TRUNC('month', loan_date), 'YYYY-MM') AS ym,
       COUNT(*) AS loan_count
FROM loans
WHERE loan_date >= CURRENT_TIMESTAMP - INTERVAL '180 days'
GROUP BY DATE_TRUNC('month', loan_date)
ORDER BY ym DESC;

-- [QRY-12] 로그인 사용자 인증 정보 조회
SELECT user_id, name, role, password_hash
FROM users
WHERE user_id = 'stu001';

-- [QRY-13] 관리자 신규 도서 등록
INSERT INTO books (title, author, category, total_stock, stock)
VALUES ('모던 데이터베이스', '홍길동', '컴퓨터공학', 3, 3);
