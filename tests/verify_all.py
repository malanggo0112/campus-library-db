import os
import re
import time
import threading
from io import StringIO
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import RealDictCursor

load_dotenv()


def connect_db():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5433")),
        dbname=os.getenv("DB_NAME", "csy2023"),
        user=os.getenv("DB_USER", "csy2023"),
        password=os.getenv("DB_PASSWORD", ""),
    )


class Logger:
    def __init__(self):
        self.buf = StringIO()

    def log(self, msg=""):
        print(msg)
        self.buf.write(msg + "\n")

    def save(self, path="verification_result.txt"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.buf.getvalue())


logger = Logger()


def section(title):
    logger.log("\n" + "=" * 72)
    logger.log(f"  {title}")
    logger.log("=" * 72)


# ----------------------------------------------------------------------
# 1. 무결성 및 트랜잭션 롤백 검증
# ----------------------------------------------------------------------
def test_integrity_and_rollback():
    section("1. 무결성 제약조건 및 트랜잭션 롤백 검증")
    conn = connect_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # (1-1) 재고 0권 도서 대출 차단 검증
            cur.execute("SELECT book_id, title, stock FROM books WHERE book_id = 6")
            b6_before = cur.fetchone()
            cur.execute("SELECT COUNT(*) AS cnt FROM loans")
            loans_before = cur.fetchone()["cnt"]

            cur.execute("SELECT stock FROM books WHERE book_id = 6 FOR UPDATE")
            row = cur.fetchone()
            blocked = False
            if row["stock"] <= 0:
                conn.rollback()
                blocked = True

            cur.execute("SELECT stock FROM books WHERE book_id = 6")
            b6_after = cur.fetchone()["stock"]
            cur.execute("SELECT COUNT(*) AS cnt FROM loans")
            loans_after = cur.fetchone()["cnt"]

            logger.log(
                f"[TC-01 재고 0권 대출 차단] 대상: book_id=6 ({b6_before['title']})\n"
                f"  - 기대 결과: 대출 차단 및 롤백, 재고 0 유지, loans 건수 불변\n"
                f"  - 실제 결과: 차단됨={blocked}, 재고({b6_before['stock']} -> {b6_after}), "
                f"loans 건수({loans_before} -> {loans_after}) => {'PASS' if blocked and b6_after == 0 and loans_before == loans_after else 'FAIL'}"
            )

            # (1-2) 외래키(FK) 제약조건 위반 검증
            fk_ok = False
            fk_msg = ""
            try:
                cur.execute(
                    "INSERT INTO loans (user_id, book_id, status) VALUES ('stu001', 9999, '대출중')"
                )
                conn.commit()
            except psycopg2.errors.ForeignKeyViolation as e:
                fk_ok = True
                fk_msg = (e.pgerror or str(e)).splitlines()[0]
                conn.rollback()

            logger.log(
                f"\n[TC-02 FK 제약조건 위반] 존재하지 않는 book_id=9999 INSERT 시도\n"
                f"  - 기대 결과: ForeignKeyViolation 오류 발생 및 롤백\n"
                f"  - 실제 결과: {fk_msg} => {'PASS' if fk_ok else 'FAIL'}"
            )

            # (1-3) CHECK 제약조건 위반 (음수 재고 방지)
            chk_ok = False
            chk_msg = ""
            try:
                cur.execute("UPDATE books SET stock = -1 WHERE book_id = 1")
                conn.commit()
            except psycopg2.errors.CheckViolation as e:
                chk_ok = True
                chk_msg = (e.pgerror or str(e)).splitlines()[0]
                conn.rollback()

            logger.log(
                f"\n[TC-03 CHECK 제약조건 위반] book_id=1 재고를 -1로 강제 수정 시도\n"
                f"  - 기대 결과: CheckViolation(stock >= 0) 오류 발생 및 롤백\n"
                f"  - 실제 결과: {chk_msg} => {'PASS' if chk_ok else 'FAIL'}"
            )

            # (1-4) Partial Unique Index 위반 (동일 사용자 동일 도서 중복 대출 방지)
            uq_ok = False
            uq_msg = ""
            try:
                cur.execute(
                    "INSERT INTO loans (user_id, book_id, status) VALUES ('stu011', 1, '대출중')"
                )
                conn.commit()
            except psycopg2.errors.UniqueViolation as e:
                uq_ok = True
                uq_msg = (e.pgerror or str(e)).splitlines()[0]
                conn.rollback()

            logger.log(
                f"\n[TC-04 중복 대출 방지] 이미 대출중인 (stu011, book_id=1) 재대출 시도\n"
                f"  - 기대 결과: UniqueViolation(uq_loans_active_user_book) 오류 발생 및 롤백\n"
                f"  - 실제 결과: {uq_msg} => {'PASS' if uq_ok else 'FAIL'}"
            )

            # (1-5) 트랜잭션 중간 강제 오류 시 원자적 롤백 검증
            cur.execute("SELECT stock FROM books WHERE book_id = 1")
            before_stock = cur.fetchone()["stock"]
            cur.execute("SELECT COUNT(*) AS cnt FROM loans")
            before_loans = cur.fetchone()["cnt"]

            rollback_ok = False
            err_msg = ""
            try:
                cur.execute("UPDATE books SET stock = stock - 1 WHERE book_id = 1 AND stock > 0")
                # 두 번째 단계에서 존재하지 않는 user_id로 강제 오류 유발
                cur.execute(
                    "INSERT INTO loans (user_id, book_id, status) VALUES ('ghost_user_999', 1, '대출중')"
                )
                conn.commit()
            except psycopg2.Error as e:
                err_msg = (e.pgerror or str(e)).splitlines()[0]
                conn.rollback()
                rollback_ok = True

            cur.execute("SELECT stock FROM books WHERE book_id = 1")
            after_stock = cur.fetchone()["stock"]
            cur.execute("SELECT COUNT(*) AS cnt FROM loans")
            after_loans = cur.fetchone()["cnt"]

            passed = rollback_ok and (before_stock == after_stock) and (before_loans == after_loans)
            logger.log(
                f"\n[TC-05 트랜잭션 원자성·롤백 검증] 1단계 재고 차감 후 2단계 강제 FK 오류 유발\n"
                f"  - 기대 결과: 1단계 재고 차감까지 전체 롤백되어 재고({before_stock}) 및 loans 건수 불변\n"
                f"  - 발생 오류: {err_msg}\n"
                f"  - 실행 후 DB 상태: book_id=1 재고({before_stock} -> {after_stock}), "
                f"loans 건수({before_loans} -> {after_loans}) => {'PASS' if passed else 'FAIL'}"
            )
    finally:
        conn.close()


# ----------------------------------------------------------------------
# 2. 동시성 제어 검증 (재고 1권 도서에 2건 동시 대출 요청)
# ----------------------------------------------------------------------
def test_concurrency():
    section("2. 동시성 제어 검증 (SELECT ... FOR UPDATE 행 잠금)")
    target_book_id = 5  # 데이터베이스 시스템 (초기 잔여 재고 1권)
    users = ["stu002", "stu003"]

    # 사전 상태 확인
    conn = connect_db()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT book_id, title, total_stock, stock FROM books WHERE book_id = %s", (target_book_id,))
            b_before = cur.fetchone()
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM loans WHERE book_id = %s AND status = '대출중'",
                (target_book_id,),
            )
            active_before = cur.fetchone()["cnt"]
    finally:
        conn.close()

    logger.log(
        f"[사전 DB 상태] book_id={b_before['book_id']} ({b_before['title']}), "
        f"잔여 재고={b_before['stock']}권 / 전체={b_before['total_stock']}권, 현재 대출중={active_before}건"
    )
    if b_before["stock"] != 1:
        logger.log("  ※ 경고: book_id=5의 재고가 1권이 아닙니다. 테스트 전 재고를 1권으로 맞춘 뒤 다시 실행하세요.")
        return

    barrier = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def worker(uid):
        c = connect_db()
        t0 = time.perf_counter()
        try:
            barrier.wait()  # 두 스레드가 정확히 같은 시점에 시작
            with c.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT stock FROM books WHERE book_id = %s FOR UPDATE",
                    (target_book_id,),
                )
                row = cur.fetchone()
                # 첫 번째 스레드가 잠금을 쥔 상태를 확실히 재현하기 위한 짧은 지연
                time.sleep(0.15)
                if row["stock"] <= 0:
                    c.rollback()
                    elapsed = (time.perf_counter() - t0) * 1000
                    with lock:
                        results.append((uid, "FAIL(재고 부족)", None, elapsed))
                    return

                cur.execute(
                    "UPDATE books SET stock = stock - 1 WHERE book_id = %s AND stock > 0",
                    (target_book_id,),
                )
                cur.execute(
                    "INSERT INTO loans (user_id, book_id, status) VALUES (%s, %s, '대출중') RETURNING loan_id",
                    (uid, target_book_id),
                )
                loan_id = cur.fetchone()["loan_id"]
            c.commit()
            elapsed = (time.perf_counter() - t0) * 1000
            with lock:
                results.append((uid, "SUCCESS", loan_id, elapsed))
        except psycopg2.Error as e:
            c.rollback()
            elapsed = (time.perf_counter() - t0) * 1000
            with lock:
                results.append((uid, f"ERROR({e.pgerror})", None, elapsed))
        finally:
            c.close()

    threads = [threading.Thread(target=worker, args=(u,)) for u in users]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # 사후 상태 확인
    conn = connect_db()
    created_loan_ids = [r[2] for r in results if r[2] is not None]
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT stock FROM books WHERE book_id = %s", (target_book_id,))
            stock_after = cur.fetchone()["stock"]
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM loans WHERE book_id = %s AND status = '대출중'",
                (target_book_id,),
            )
            active_after = cur.fetchone()["cnt"]

            succ_cnt = sum(1 for r in results if r[1] == "SUCCESS")
            fail_cnt = sum(1 for r in results if r[1].startswith("FAIL"))

            logger.log("[동시 실행 결과 (2개 스레드 동시 요청)]")
            for uid, status, lid, ms in sorted(results, key=lambda x: x[3]):
                logger.log(f"  - 사용자 {uid}: {status} (loan_id={lid}, 소요시간={ms:.1f} ms)")

            passed = (succ_cnt == 1 and fail_cnt == 1 and stock_after == 0 and active_after == active_before + 1)
            logger.log(
                f"[실행 후 DB 상태] book_id={target_book_id} 최종 재고={stock_after}권, "
                f"대출중 건수({active_before} -> {active_after}) => {'PASS' if passed else 'FAIL'}"
            )

            # 발표 시연 시 다시 실행할 수 있도록 테스트 데이터 원복
            for lid in created_loan_ids:
                cur.execute("DELETE FROM loans WHERE loan_id = %s", (lid,))
                cur.execute("UPDATE books SET stock = stock + 1 WHERE book_id = %s", (target_book_id,))
            conn.commit()
            logger.log("[원복 완료] 향후 시연 재실행을 위해 동시성 테스트 대출 1건을 정리하고 book_id=5 재고를 1권으로 복구했습니다.")
    finally:
        conn.close()


# ----------------------------------------------------------------------
# 3. 인덱스 적용 전/후 성능 비교 (EXPLAIN ANALYZE + BUFFERS)
# ----------------------------------------------------------------------
def parse_explain(lines):
    text = "\n".join(lines)
    exec_m = re.search(r"Execution Time:\s*([\d.]+)\s*ms", text)
    plan_m = re.search(r"Planning Time:\s*([\d.]+)\s*ms", text)
    buf_m = re.search(r"Buffers:\s*shared hit=(\d+)(?:\s+read=(\d+))?", text)
    exec_ms = float(exec_m.group(1)) if exec_m else 0.0
    plan_ms = float(plan_m.group(1)) if plan_m else 0.0
    hits = int(buf_m.group(1)) if buf_m else 0
    reads = int(buf_m.group(2)) if (buf_m and buf_m.group(2)) else 0
    scan_types = re.findall(r"(Seq Scan|Index Only Scan|Index Scan|Bitmap Index Scan|Bitmap Heap Scan)", text)
    return exec_ms, plan_ms, hits + reads, " -> ".join(dict.fromkeys(scan_types))


def run_explain(cur, sql, params=None):
    # 캐시 편차를 줄이기 위해 1회 워밍업 후 측정
    cur.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}", params or ())
    cur.fetchall()
    cur.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}", params or ())
    return [r[0] for r in cur.fetchall()]


def test_performance():
    section("3. 인덱스 적용 전/후 성능 비교 (EXPLAIN ANALYZE, loans 5,005건)")
    conn = connect_db()
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            # --- 벤치마크 A: QRY-05 사용자 누적 대출 이력 조회 ---
            q_a = """
                SELECT l.loan_id, b.title, l.loan_date, l.status
                FROM loans l
                JOIN books b ON l.book_id = b.book_id
                WHERE l.user_id = %s
                ORDER BY l.loan_date DESC
                LIMIT 15
            """
            logger.log("[벤치마크 A] QRY-05: 특정 사용자(stu001) 최신 대출 이력 15건 조회")

            cur.execute("DROP INDEX IF EXISTS idx_loans_user_date;")
            cur.execute("ANALYZE loans;")
            before_a = run_explain(cur, q_a, ("stu001",))
            ex_b, pl_b, buf_b, scan_b = parse_explain(before_a)
            logger.log("\n  [Before: idx_loans_user_date 제거 상태]")
            for ln in before_a:
                logger.log("    " + ln)

            cur.execute("CREATE INDEX idx_loans_user_date ON loans (user_id, loan_date DESC);")
            cur.execute("ANALYZE loans;")
            after_a = run_explain(cur, q_a, ("stu001",))
            ex_a, pl_a, buf_a, scan_a = parse_explain(after_a)
            logger.log("\n  [After: idx_loans_user_date 적용 상태]")
            for ln in after_a:
                logger.log("    " + ln)

            speedup_a = (ex_b / ex_a) if ex_a > 0 else 0
            logger.log(
                f"\n  => [벤치마크 A 요약] 스캔 방식: ({scan_b}) -> ({scan_a}) | "
                f"실행 시간: {ex_b:.3f} ms -> {ex_a:.3f} ms ({speedup_a:.1f}배 개선) | "
                f"읽은 버퍼(페이지): {buf_b} -> {buf_a}"
            )

            # --- 벤치마크 B: QRY-06 최근 30일 분류별 대출 집계 ---
            q_b = """
                SELECT b.category, COUNT(*) AS loan_count
                FROM loans l
                JOIN books b ON l.book_id = b.book_id
                WHERE l.loan_date >= CURRENT_TIMESTAMP - INTERVAL '30 days'
                GROUP BY b.category
                ORDER BY loan_count DESC
            """
            logger.log("\n" + "-" * 72)
            logger.log("[벤치마크 B] QRY-06: 최근 30일 도서 분류별 대출 통계 집계")

            cur.execute("DROP INDEX IF EXISTS idx_loans_date_status;")
            cur.execute("ANALYZE loans;")
            before_b = run_explain(cur, q_b)
            ex_b2, pl_b2, buf_b2, scan_b2 = parse_explain(before_b)
            logger.log("\n  [Before: idx_loans_date_status 제거 상태]")
            for ln in before_b:
                logger.log("    " + ln)

            cur.execute("CREATE INDEX idx_loans_date_status ON loans (loan_date, status);")
            cur.execute("ANALYZE loans;")
            after_b = run_explain(cur, q_b)
            ex_a2, pl_a2, buf_a2, scan_a2 = parse_explain(after_b)
            logger.log("\n  [After: idx_loans_date_status 적용 상태]")
            for ln in after_b:
                logger.log("    " + ln)

            speedup_b = (ex_b2 / ex_a2) if ex_a2 > 0 else 0
            logger.log(
                f"\n  => [벤치마크 B 요약] 스캔 방식: ({scan_b2}) -> ({scan_a2}) | "
                f"실행 시간: {ex_b2:.3f} ms -> {ex_a2:.3f} ms ({speedup_b:.1f}배 개선) | "
                f"읽은 버퍼(페이지): {buf_b2} -> {buf_a2}"
            )
    finally:
        # 예외가 나더라도 두 인덱스는 반드시 복원
        try:
            with conn.cursor() as cur:
                cur.execute("CREATE INDEX IF NOT EXISTS idx_loans_user_date ON loans (user_id, loan_date DESC);")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_loans_date_status ON loans (loan_date, status);")
                cur.execute("ANALYZE loans;")
        except Exception:
            pass
        conn.close()


if __name__ == "__main__":
    test_integrity_and_rollback()
    test_concurrency()
    test_performance()
    logger.log("\n" + "=" * 72)
    logger.log("  전체 검증 완료! 결과가 verification_result.txt 에 저장되었습니다.")
    logger.log("=" * 72)
    logger.save("verification_result.txt")
