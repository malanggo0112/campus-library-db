import os
from functools import wraps
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, session, flash
import psycopg2
from psycopg2 import pool
from psycopg2.extras import RealDictCursor
from werkzeug.security import check_password_hash

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key")

# 서버 동시 연결 제한 준수: 연결 풀 최대 5개
db_pool = pool.ThreadedConnectionPool(
    minconn=1,
    maxconn=5,
    host=os.getenv("DB_HOST", "127.0.0.1"),
    port=int(os.getenv("DB_PORT", "5433")),
    dbname=os.getenv("DB_NAME", "csy2023"),
    user=os.getenv("DB_USER", "csy2023"),
    password=os.getenv("DB_PASSWORD", ""),
)


def get_conn():
    return db_pool.getconn()


def release_conn(conn):
    if conn is not None:
        db_pool.putconn(conn)


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("로그인이 필요합니다.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("로그인이 필요합니다.", "error")
            return redirect(url_for("login"))
        if session.get("role") != "admin":
            flash("관리자 권한이 필요한 페이지입니다.", "error")
            return redirect(url_for("books_list"))
        return f(*args, **kwargs)
    return wrapper


# ---------- 인증 (로그인 / 로그아웃) ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user_id = request.form.get("user_id", "").strip()
        password = request.form.get("password", "")
        conn = None
        try:
            conn = get_conn()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # QRY-12: 로그인 사용자 조회
                cur.execute(
                    "SELECT user_id, name, role, password_hash FROM users WHERE user_id = %s",
                    (user_id,),
                )
                user = cur.fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session["user_id"] = user["user_id"]
                session["name"] = user["name"]
                session["role"] = user["role"]
                flash(f"{user['name']}({user['role']})님 환영합니다.", "success")
                return redirect(url_for("books_list"))
            flash("아이디 또는 비밀번호가 올바르지 않습니다.", "error")
        finally:
            release_conn(conn)
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("로그아웃되었습니다.", "success")
    return redirect(url_for("login"))


# ---------- 도서 복합 조건 검색 / 정렬 / 페이지네이션 ----------
@app.route("/")
@app.route("/books")
def books_list():
    title = request.args.get("title", "").strip()
    author = request.args.get("author", "").strip()
    category = request.args.get("category", "").strip()
    sort = request.args.get("sort", "book_id")
    page = max(1, request.args.get("page", 1, type=int))
    per_page = 8
    offset = (page - 1) * per_page

    order_map = {
        "book_id": "book_id ASC",
        "title": "title ASC",
        "stock_desc": "stock DESC, book_id ASC",
    }
    order_clause = order_map.get(sort, "book_id ASC")

    conditions = []
    params = []
    if title:
        conditions.append("title ILIKE %s")
        params.append(f"%{title}%")
    if author:
        conditions.append("author ILIKE %s")
        params.append(f"%{author}%")
    if category:
        conditions.append("category = %s")
        params.append(category)

    where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    conn = None
    try:
        conn = get_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT DISTINCT category FROM books ORDER BY category")
            categories = [r["category"] for r in cur.fetchall()]

            cur.execute(f"SELECT COUNT(*) AS cnt FROM books {where_sql}", params)
            total_count = cur.fetchone()["cnt"]
            total_pages = max(1, (total_count + per_page - 1) // per_page)

            # QRY-01: 도서 복합 조건 검색 + 정렬 + 페이지네이션
            cur.execute(
                f"""
                SELECT book_id, title, author, category, total_stock, stock
                FROM books
                {where_sql}
                ORDER BY {order_clause}
                LIMIT %s OFFSET %s
                """,
                params + [per_page, offset],
            )
            books = cur.fetchall()
    finally:
        release_conn(conn)

    return render_template(
        "books.html",
        books=books,
        categories=categories,
        title=title,
        author=author,
        category=category,
        sort=sort,
        page=page,
        total_pages=total_pages,
        total_count=total_count,
    )


# ---------- 도서 대출 (원자적 트랜잭션 + FOR UPDATE 잠금) ----------
@app.route("/borrow/<int:book_id>", methods=["POST"])
@login_required
def borrow_book(book_id):
    user_id = session["user_id"]
    conn = None
    try:
        conn = get_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # QRY-02: 재고 배타적 행 잠금 조회
            cur.execute(
                "SELECT book_id, title, stock FROM books WHERE book_id = %s FOR UPDATE",
                (book_id,),
            )
            book = cur.fetchone()
            if not book:
                conn.rollback()
                flash("존재하지 않는 도서입니다.", "error")
                return redirect(url_for("books_list"))

            if book["stock"] <= 0:
                conn.rollback()
                flash(f"'{book['title']}' 도서는 잔여 재고가 부족하여 대출할 수 없습니다.", "error")
                return redirect(url_for("books_list"))

            # QRY-03: 조건부 재고 차감
            cur.execute(
                "UPDATE books SET stock = stock - 1 WHERE book_id = %s AND stock > 0",
                (book_id,),
            )
            if cur.rowcount != 1:
                conn.rollback()
                flash("재고 차감에 실패하여 롤백되었습니다.", "error")
                return redirect(url_for("books_list"))

            # QRY-04: 대출 이력 등록
            cur.execute(
                "INSERT INTO loans (user_id, book_id, status) VALUES (%s, %s, '대출중') RETURNING loan_id",
                (user_id, book_id),
            )
            loan_id = cur.fetchone()["loan_id"]

        conn.commit()
        flash(
            f"'{book['title']}' 대출 완료 (대출번호 #{loan_id}, 잔여 재고: {book['stock'] - 1}권)",
            "success",
        )
    except psycopg2.errors.UniqueViolation:
        if conn:
            conn.rollback()
        flash("이미 대출 중인 동일 도서는 중복 대출할 수 없습니다.", "error")
    except psycopg2.Error as e:
        if conn:
            conn.rollback()
        flash(f"DB 오류로 롤백되었습니다: {e.pgerror or str(e)}", "error")
    finally:
        release_conn(conn)

    return redirect(url_for("books_list"))


# ---------- 내 누적 대출 이력 조회 ----------
@app.route("/my-loans")
@login_required
def my_loans():
    user_id = session["user_id"]
    page = max(1, request.args.get("page", 1, type=int))
    per_page = 15
    offset = (page - 1) * per_page

    conn = None
    try:
        conn = get_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM loans WHERE user_id = %s", (user_id,))
            total_count = cur.fetchone()["cnt"]
            total_pages = max(1, (total_count + per_page - 1) // per_page)

            # QRY-05: 사용자 누적 대출 이력 조회 (JOIN)
            cur.execute(
                """
                SELECT l.loan_id, b.book_id, b.title, b.author, b.category,
                       l.loan_date, l.return_date, l.status
                FROM loans l
                JOIN books b ON l.book_id = b.book_id
                WHERE l.user_id = %s
                ORDER BY l.loan_date DESC
                LIMIT %s OFFSET %s
                """,
                (user_id, per_page, offset),
            )
            loans = cur.fetchall()
    finally:
        release_conn(conn)

    return render_template(
        "my_loans.html",
        loans=loans,
        page=page,
        total_pages=total_pages,
        total_count=total_count,
    )


# ---------- 도서 반납 (원자적 트랜잭션) ----------
@app.route("/return/<int:loan_id>", methods=["POST"])
@login_required
def return_book(loan_id):
    user_id = session["user_id"]
    conn = None
    try:
        conn = get_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # QRY-07: 반납 대상 대출 건 잠금 조회
            cur.execute(
                """
                SELECT loan_id, book_id, status
                FROM loans
                WHERE loan_id = %s AND user_id = %s
                FOR UPDATE
                """,
                (loan_id, user_id),
            )
            loan = cur.fetchone()
            if not loan:
                conn.rollback()
                flash("본인의 대출 기록을 찾을 수 없습니다.", "error")
                return redirect(url_for("my_loans"))

            if loan["status"] != "대출중":
                conn.rollback()
                flash("이미 반납 처리된 도서입니다.", "error")
                return redirect(url_for("my_loans"))

            # QRY-08: 대출 상태 변경 및 반납 일시 기록
            cur.execute(
                """
                UPDATE loans
                SET status = '반납완료', return_date = CURRENT_TIMESTAMP
                WHERE loan_id = %s
                """,
                (loan_id,),
            )

            # QRY-09: 도서 재고 1 복구
            cur.execute(
                "UPDATE books SET stock = stock + 1 WHERE book_id = %s",
                (loan["book_id"],),
            )

        conn.commit()
        flash(f"대출번호 #{loan_id} 반납이 완료되었습니다.", "success")
    except psycopg2.Error as e:
        if conn:
            conn.rollback()
        flash(f"반납 처리 중 오류가 발생해 롤백되었습니다: {e.pgerror or str(e)}", "error")
    finally:
        release_conn(conn)

    return redirect(url_for("my_loans"))


# ---------- 관리자: 도서 신규 등록 ----------
@app.route("/admin/books/add", methods=["POST"])
@admin_required
def admin_add_book():
    title = request.form.get("title", "").strip()
    author = request.form.get("author", "").strip()
    category = request.form.get("category", "").strip()
    total_stock = request.form.get("total_stock", type=int)

    if not title or not author or not category or total_stock is None or total_stock < 0:
        flash("도서 정보와 0 이상의 재고를 정확히 입력하세요.", "error")
        return redirect(url_for("books_list"))

    conn = None
    try:
        conn = get_conn()
        with conn.cursor() as cur:
            # QRY-13: 관리자 도서 등록
            cur.execute(
                """
                INSERT INTO books (title, author, category, total_stock, stock)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (title, author, category, total_stock, total_stock),
            )
        conn.commit()
        flash(f"신규 도서 '{title}'이(가) 등록되었습니다.", "success")
    except psycopg2.Error as e:
        if conn:
            conn.rollback()
        flash(f"도서 등록 실패: {e.pgerror or str(e)}", "error")
    finally:
        release_conn(conn)

    return redirect(url_for("books_list"))


# ---------- 관리자: 기간별/분류별 통계 및 인기 도서 CTE 보고서 ----------
@app.route("/admin/stats")
@admin_required
def admin_stats():
    days = request.args.get("days", 180, type=int)
    if days not in (30, 90, 180, 365):
        days = 180

    conn = None
    try:
        conn = get_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # QRY-06: 기간별·도서 분류별 대출 통계 집계 (JOIN + GROUP BY)
            cur.execute(
                """
                SELECT b.category,
                       COUNT(*) AS loan_count,
                       SUM(CASE WHEN l.status = '대출중' THEN 1 ELSE 0 END) AS active_count
                FROM loans l
                JOIN books b ON l.book_id = b.book_id
                WHERE l.loan_date >= CURRENT_TIMESTAMP - (%s * INTERVAL '1 day')
                GROUP BY b.category
                ORDER BY loan_count DESC
                """,
                (days,),
            )
            category_stats = cur.fetchall()

            # QRY-10: CTE 기반 기간 내 인기 도서 TOP 5 (CTE + JOIN + 집계)
            cur.execute(
                """
                WITH recent_book_loans AS (
                    SELECT book_id,
                           COUNT(*) AS loan_count,
                           SUM(CASE WHEN status = '대출중' THEN 1 ELSE 0 END) AS active_count
                    FROM loans
                    WHERE loan_date >= CURRENT_TIMESTAMP - (%s * INTERVAL '1 day')
                    GROUP BY book_id
                )
                SELECT b.book_id, b.title, b.author, b.category,
                       r.loan_count, r.active_count, b.stock
                FROM recent_book_loans r
                JOIN books b ON r.book_id = b.book_id
                ORDER BY r.loan_count DESC, b.book_id ASC
                LIMIT 5
                """,
                (days,),
            )
            top_books = cur.fetchall()

            # QRY-11: 월별 대출 추이 집계
            cur.execute(
                """
                SELECT TO_CHAR(DATE_TRUNC('month', loan_date), 'YYYY-MM') AS ym,
                       COUNT(*) AS loan_count
                FROM loans
                WHERE loan_date >= CURRENT_TIMESTAMP - (%s * INTERVAL '1 day')
                GROUP BY DATE_TRUNC('month', loan_date)
                ORDER BY ym DESC
                """,
                (days,),
            )
            monthly_stats = cur.fetchall()
    finally:
        release_conn(conn)

    return render_template(
        "admin_stats.html",
        days=days,
        category_stats=category_stats,
        top_books=top_books,
        monthly_stats=monthly_stats,
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", "60996"))
    app.run(host="0.0.0.0", port=port, debug=False)
