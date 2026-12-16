DROP TABLE IF EXISTS loans;
DROP TABLE IF EXISTS books;
DROP TABLE IF EXISTS users;

-- 1. 사용자 테이블 (역할 구분 + 비밀번호 해시)
CREATE TABLE users (
    user_id VARCHAR(20) PRIMARY KEY,
    name VARCHAR(50) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'user'
        CHECK (role IN ('user', 'admin')),
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2. 도서 테이블 (재고 음수 방지 CHECK 제약조건)
CREATE TABLE books (
    book_id SERIAL PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    author VARCHAR(100) NOT NULL,
    category VARCHAR(50) NOT NULL,
    total_stock INT NOT NULL CHECK (total_stock >= 0),
    stock INT NOT NULL CHECK (stock >= 0 AND stock <= total_stock),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3. 대출 이력 테이블 (외래키 + 상태/반납일 정합성 제약)
CREATE TABLE loans (
    loan_id SERIAL PRIMARY KEY,
    user_id VARCHAR(20) NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    book_id INT NOT NULL REFERENCES books(book_id) ON DELETE RESTRICT,
    loan_date TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    return_date TIMESTAMP NULL,
    status VARCHAR(20) NOT NULL DEFAULT '대출중'
        CHECK (status IN ('대출중', '반납완료')),
    CHECK (
        (status = '대출중' AND return_date IS NULL) OR
        (status = '반납완료' AND return_date IS NOT NULL)
    )
);

-- 동일 사용자의 동일 도서 미반납 중복 대출 방지
CREATE UNIQUE INDEX uq_loans_active_user_book
    ON loans (user_id, book_id)
    WHERE status = '대출중';

-- 조회 및 통계 성능 향상을 위한 인덱스
CREATE INDEX idx_books_category_title ON books (category, title);
CREATE INDEX idx_loans_user_date ON loans (user_id, loan_date DESC);
CREATE INDEX idx_loans_date_status ON loans (loan_date, status);
