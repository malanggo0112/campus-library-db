-- 1. 가상 관리자 및 학생 50명 (개인정보 미포함, PBKDF2 해시 저장)
INSERT INTO users (user_id, name, role, password_hash) VALUES
('admin01', '관리자01', 'admin', 'pbkdf2:sha256:1000000$dF0ugOfGLJgxyKro$4e7e11ed9b5582335b726055c68363a399e852d50da89249c08b2455e9a960a8');

INSERT INTO users (user_id, name, role, password_hash)
SELECT
    'stu' || LPAD(gs::TEXT, 3, '0'),
    '학생' || LPAD(gs::TEXT, 3, '0'),
    'user',
    'pbkdf2:sha256:1000000$k9FztNnlp7op6pGU$7d6a655421d1a8f849e879e38094dd17ac02404074c2941f9cba02fb00fb494e'
FROM generate_series(1, 50) AS gs;

-- 2. 도서 20권 (book_id 1: 검색/정상대출용, book_id 5: 재고 1권 동시성 테스트용, book_id 6: 품절 테스트용)
INSERT INTO books (title, author, category, total_stock, stock) VALUES
('반지의 제왕', 'J.R.R. 톨킨', '판타지', 5, 3),
('호빗', 'J.R.R. 톨킨', '판타지', 3, 2),
('실마릴리온', 'J.R.R. 톨킨', '판타지', 4, 4),
('운영체제 공룡책', '실버샤츠', '컴퓨터공학', 6, 6),
('데이터베이스 시스템', '실버샤츠', '컴퓨터공학', 2, 1),
('컴퓨터 네트워킹', '쿠로스', '컴퓨터공학', 1, 0),
('알고리즘 문제 해결 전략', '구종만', '컴퓨터공학', 5, 5),
('클린 코드', '로버트 마틴', '컴퓨터공학', 4, 4),
('사피엔스', '유발 하라리', '인문학', 5, 5),
('총 균 쇠', '재레드 다이아몬드', '인문학', 4, 4),
('정의란 무엇인가', '마이클 샌델', '인문학', 3, 3),
('코스모스', '칼 세이건', '과학', 5, 5),
('이기적 유전자', '리처드 도킨스', '과학', 4, 4),
('시간의 역사', '스티븐 호킹', '과학', 3, 3),
('국부론', '애덤 스미스', '경제경영', 3, 3),
('넛지', '리처드 탈러', '경제경영', 4, 4),
('자료구조와 함께 배우는 C++', '김민수', '컴퓨터공학', 6, 6),
('파이썬 웹 프로그래밍', '이영희', '컴퓨터공학', 5, 5),
('SQL 첫걸음', '아사이 아츠시', '컴퓨터공학', 5, 5),
('네트워크 보안 개론', '박철수', '컴퓨터공학', 4, 4);

-- 3. 과거 반납완료 대출 이력 5,000건 (인덱스 및 통계 집계 검증용)
INSERT INTO loans (user_id, book_id, loan_date, return_date, status)
SELECT
    'stu' || LPAD(((gs % 50) + 1)::TEXT, 3, '0'),
    ((gs % 20) + 1),
    CURRENT_TIMESTAMP - ((gs % 360 + 10) * INTERVAL '1 day') - ((gs % 24) * INTERVAL '1 hour'),
    CURRENT_TIMESTAMP - ((gs % 360 + 10) * INTERVAL '1 day') - ((gs % 24) * INTERVAL '1 hour') + INTERVAL '5 days',
    '반납완료'
FROM generate_series(1, 5000) AS gs;

-- 4. 현재 대출중 이력 5건 (각 도서의 total_stock - stock과 정확히 일치)
INSERT INTO loans (user_id, book_id, loan_date, return_date, status) VALUES
('stu011', 1, CURRENT_TIMESTAMP - INTERVAL '2 days', NULL, '대출중'),
('stu012', 1, CURRENT_TIMESTAMP - INTERVAL '1 day',  NULL, '대출중'),
('stu013', 2, CURRENT_TIMESTAMP - INTERVAL '3 days', NULL, '대출중'),
('stu014', 5, CURRENT_TIMESTAMP - INTERVAL '1 day',  NULL, '대출중'),
('stu015', 6, CURRENT_TIMESTAMP - INTERVAL '4 days', NULL, '대출중');

ANALYZE users; ANALYZE books; ANALYZE loans;
