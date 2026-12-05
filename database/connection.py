"""
Module kết nối cơ sở dữ liệu hỗ trợ Dual-Database (PostgreSQL & SQLite tự động chuyển đổi).
Tối ưu hóa tốc độ tải trang cực cao (Ultra-fast latency < 0.005s):
- Connection Pooling: Tái sử dụng kết nối liên tục, triệt tiêu độ trễ TCP handshake.
- Memory State Caching: Không tạo socket lặp lại trên mỗi truy vấn.
"""

import os
import time
import socket
import sqlite3
import queue
from urllib.parse import urlparse
from contextlib import contextmanager
from dotenv import load_dotenv

load_dotenv()
_DATA_DIR_ENV = (os.getenv("AURAAI_DATA_DIR") or "").strip()
if _DATA_DIR_ENV and os.path.isfile(os.path.join(_DATA_DIR_ENV, ".env")):
    load_dotenv(os.path.join(_DATA_DIR_ENV, ".env"), override=False)

# Cấu hình PostgreSQL
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", 5432))
POSTGRES_DB = os.getenv("POSTGRES_DB", "marketing_ai")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "nhan1903")
DATABASE_URL = os.getenv("DATABASE_URL", None)

# Cấu hình SQLite fallback (ưu tiên DATABASE_PATH -> AURAAI_DATA_DIR/data/marketing.db -> repo/data/marketing.db)
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_SQLITE_ROOT = _DATA_DIR_ENV if _DATA_DIR_ENV else _BASE_DIR
SQLITE_DB_PATH = os.getenv("DATABASE_PATH", os.path.join(_DEFAULT_SQLITE_ROOT, "data", "marketing.db"))
if not os.path.isabs(SQLITE_DB_PATH):
    SQLITE_DB_PATH = os.path.join(_DEFAULT_SQLITE_ROOT, SQLITE_DB_PATH)

try:
    import psycopg
    from psycopg.rows import dict_row
    HAS_PSYCOPG = True
except ImportError:
    HAS_PSYCOPG = False

# Connection Pool & State
_PG_POOL = queue.Queue(maxsize=15)
_PG_AVAILABLE = None  # Tự kiểm tra động ngay ở lần kết nối đầu tiên
_LAST_SOCKET_CHECK = 0.0
_LAST_PG_FAIL_TS = 0.0
_LAST_PG_ERROR = None


def _get_pg_config():
    """Đọc động cấu hình PostgreSQL từ biến môi trường (hỗ trợ cập nhật trực tiếp từ AdminPortal / Desktop)."""
    host = (os.getenv("POSTGRES_HOST") or POSTGRES_HOST or "localhost").strip()
    try:
        port = int(os.getenv("POSTGRES_PORT") or POSTGRES_PORT or 5432)
    except ValueError:
        port = 5432
    dbname = (os.getenv("POSTGRES_DB") or POSTGRES_DB or "marketing_ai").strip()
    user = (os.getenv("POSTGRES_USER") or POSTGRES_USER or "postgres").strip()
    password = os.getenv("POSTGRES_PASSWORD")
    if password is None:
        password = POSTGRES_PASSWORD
    db_url = (os.getenv("DATABASE_URL") or "").strip() or None
    if db_url:
        try:
            parsed = urlparse(db_url)
            if parsed.hostname:
                host = parsed.hostname
            if parsed.port:
                port = parsed.port
            if parsed.path and parsed.path.strip("/"):
                dbname = parsed.path.strip("/")
            if parsed.username:
                user = parsed.username
        except Exception:
            pass
    return {
        "host": host,
        "port": port,
        "dbname": dbname,
        "user": user,
        "password": password,
        "database_url": db_url,
    }


def _friendly_pg_error(exc: Exception) -> str:
    """Chuyển lỗi psycopg sang thông điệp tiếng Việt dễ hiểu (không bao giờ làm lộ mật khẩu)."""
    raw = str(exc or "").strip()
    low = raw.lower()
    if "password authentication failed" in low:
        return "Sai mật khẩu hoặc tài khoản PostgreSQL (password authentication failed). Hãy cập nhật lại ở mục Cấu hình Database."
    if "does not exist" in low and "database" in low:
        return f"Cơ sở dữ liệu PostgreSQL chưa tồn tại ({raw[:160]})."
    if "connection refused" in low or "actively refused" in low or "timeout" in low or "timed out" in low:
        return "Không kết nối được máy chủ PostgreSQL (service chưa chạy hoặc sai Host/Port)."
    return raw[:220] or "Lỗi kết nối PostgreSQL không xác định."


class PooledConnectionWrapper:
    """Wrapper cho PostgreSQL connection để tái sử dụng thay vì ngắt socket."""
    def __init__(self, raw_conn):
        self._raw_conn = raw_conn

    def close(self):
        """Trả connection về pool thay vì đóng socket TCP."""
        try:
            if not self._raw_conn.closed:
                # Rollback nếu còn transaction dở dang
                self._raw_conn.rollback()
                _PG_POOL.put_nowait(self._raw_conn)
        except Exception:
            try:
                self._raw_conn.close()
            except Exception:
                pass

    def __getattr__(self, name):
        return getattr(self._raw_conn, name)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


def reset_postgres_check():
    """Xóa cache kiểm tra kết nối và làm rỗng pool cũ để nạp lại thông số DB mới."""
    global _PG_AVAILABLE, _LAST_SOCKET_CHECK, _LAST_PG_FAIL_TS, _LAST_PG_ERROR
    _PG_AVAILABLE = None
    _LAST_SOCKET_CHECK = 0.0
    _LAST_PG_FAIL_TS = 0.0
    _LAST_PG_ERROR = None
    while not _PG_POOL.empty():
        try:
            c = _PG_POOL.get_nowait()
            c.close()
        except Exception:
            pass


def is_postgres_available() -> bool:
    """
    Kiểm tra nhanh trạng thái PostgreSQL (có backoff 30s khi lỗi đăng nhập/kết nối để không làm chậm API).
    """
    global _PG_AVAILABLE, _LAST_SOCKET_CHECK
    if os.getenv("AURAAI_FORCE_SQLITE", "").strip() == "1":
        return False

    if _PG_AVAILABLE is True:
        return True

    now = time.time()
    # Nếu vừa lỗi kết nối/xác thực PG gần đây (< 30s), giữ trạng thái fallback SQLite ngay lập tức (0ms)
    if _PG_AVAILABLE is False and (now - _LAST_PG_FAIL_TS) < 30.0:
        return False
    if _PG_AVAILABLE is False and (now - _LAST_SOCKET_CHECK) < 10.0:
        return False

    _LAST_SOCKET_CHECK = now
    if not HAS_PSYCOPG:
        _PG_AVAILABLE = False
        return False

    cfg = _get_pg_config()
    host = "127.0.0.1" if cfg["host"] in ("localhost", "::1") else cfg["host"]
    port = cfg["port"]

    try:
        with socket.create_connection((host, port), timeout=0.25):
            return True
    except Exception as exc:
        _PG_AVAILABLE = False
        _LAST_PG_FAIL_TS = now
        _LAST_PG_ERROR = _friendly_pg_error(exc)
        return False


def get_active_db_name() -> str:
    """Trả về tên database đang hoạt động."""
    return "PostgreSQL" if _PG_AVAILABLE else "SQLite (Dual-DB)"


def get_db_type(conn) -> str:
    """Trả về 'postgres' hoặc 'sqlite'."""
    if isinstance(conn, PooledConnectionWrapper):
        return "postgres"
    if HAS_PSYCOPG and isinstance(conn, psycopg.Connection):
        return "postgres"
    return "sqlite"


def _create_raw_postgres_connection(overrides=None):
    """Tạo mới 1 socket connection PostgreSQL theo cấu hình động hiện tại."""
    cfg = _get_pg_config()
    if overrides:
        for k in ("host", "port", "dbname", "user", "password", "database_url"):
            if overrides.get(k) not in (None, ""):
                cfg[k] = overrides[k]
    if cfg.get("database_url") and not (overrides and any(overrides.get(k) for k in ("host", "port", "dbname", "user", "password"))):
        return psycopg.connect(cfg["database_url"], row_factory=dict_row, connect_timeout=2)
    host = "127.0.0.1" if cfg["host"] in ("localhost", "::1") else cfg["host"]
    return psycopg.connect(
        host=host,
        port=int(cfg["port"]),
        dbname=cfg["dbname"],
        user=cfg["user"],
        password=cfg["password"],
        row_factory=dict_row,
        connect_timeout=2,
    )


def _get_postgres_connection():
    """Lấy connection từ pool (0.0001s) hoặc tạo mới nếu pool trống."""
    global _PG_AVAILABLE, _LAST_PG_FAIL_TS, _LAST_PG_ERROR
    while not _PG_POOL.empty():
        try:
            raw_conn = _PG_POOL.get_nowait()
            if not raw_conn.closed:
                return PooledConnectionWrapper(raw_conn)
        except queue.Empty:
            break
        except Exception:
            pass

    try:
        raw = _create_raw_postgres_connection()
        _PG_AVAILABLE = True
        _LAST_PG_ERROR = None
        return PooledConnectionWrapper(raw)
    except Exception as exc:
        _PG_AVAILABLE = False
        _LAST_PG_FAIL_TS = time.time()
        _LAST_PG_ERROR = _friendly_pg_error(exc)
        return None


def _resolve_sqlite_path() -> str:
    env_db = (os.getenv("DATABASE_PATH") or "").strip()
    env_data = (os.getenv("AURAAI_DATA_DIR") or "").strip()
    if env_db:
        return env_db if os.path.isabs(env_db) else os.path.join(env_data or _BASE_DIR, env_db)
    if env_data:
        return os.path.join(env_data, "data", "marketing.db")
    return SQLITE_DB_PATH


def test_postgres_connection(
    host: str = None,
    port: int = None,
    dbname: str = None,
    user: str = None,
    password: str = None,
    database_url: str = None,
):
    """Kiểm tra kết nối trực tiếp tới PostgreSQL với thông số tùy chọn (không thay đổi pool đang chạy)."""
    if not HAS_PSYCOPG:
        return {"ok": False, "message": "Thiếu thư viện psycopg để kết nối PostgreSQL."}
    t0 = time.time()
    try:
        raw = _create_raw_postgres_connection(
            overrides={
                "host": host,
                "port": port,
                "dbname": dbname,
                "user": user,
                "password": password,
                "database_url": database_url,
            }
        )
        try:
            cur = raw.cursor()
            cur.execute("SELECT version() AS ver, current_database() AS db")
            row = cur.fetchone()
            cur.close()
            ver = (row["ver"] if isinstance(row, dict) else row[0]) if row else "PostgreSQL"
            db = (row["db"] if isinstance(row, dict) else row[1]) if row else (dbname or "")
            ms = round((time.time() - t0) * 1000, 1)
            return {
                "ok": True,
                "database": db,
                "version": str(ver).split(",")[0],
                "latency_ms": ms,
                "message": f"Kết nối PostgreSQL thành công tới '{db}' ({ms}ms).",
            }
        finally:
            raw.close()
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": round((time.time() - t0) * 1000, 1),
            "message": _friendly_pg_error(exc),
        }


def get_database_diagnostics():
    """Trả về thông tin chẩn đoán kết nối DB (che tuyệt đối mật khẩu)."""
    cfg = _get_pg_config()
    force_sqlite = os.getenv("AURAAI_FORCE_SQLITE", "").strip() == "1"
    return {
        "has_psycopg": HAS_PSYCOPG,
        "pg_available": bool(_PG_AVAILABLE),
        "force_sqlite": force_sqlite,
        "pg_host": cfg["host"],
        "pg_port": cfg["port"],
        "pg_db": cfg["dbname"],
        "pg_user": cfg["user"],
        "pg_password_set": bool(cfg["password"]),
        "sqlite_path": _resolve_sqlite_path(),
        "last_pg_error": None if force_sqlite else _LAST_PG_ERROR,
    }


def reconnect_database():
    """Làm mới toàn bộ kết nối DB theo biến môi trường mới nhất và trả về loại DB đang chạy."""
    reset_postgres_check()
    conn = get_connection()
    try:
        db_type = get_db_type(conn)
        return {"db_type": db_type, "is_postgres": db_type == "postgres", **get_database_diagnostics()}
    finally:
        conn.close()


def _get_sqlite_connection():
    """Tạo kết nối SQLite an toàn (đọc động DATABASE_PATH / AURAAI_DATA_DIR nếu thay đổi lúc khởi động Desktop)."""
    db_path = _resolve_sqlite_path()
    db_dir = os.path.dirname(db_path)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_connection():
    """
    Tạo hoặc tái sử dụng kết nối Database với độ trễ cực thấp (< 0.001s).
    """
    if os.getenv("AURAAI_FORCE_SQLITE", "").strip() == "1":
        return _get_sqlite_connection()

    if _PG_AVAILABLE:
        conn = _get_postgres_connection()
        if conn is not None:
            return conn

    if is_postgres_available():
        conn = _get_postgres_connection()
        if conn is not None:
            return conn
            
    return _get_sqlite_connection()


@contextmanager
def get_db_context():
    """Context manager cho kết nối Database."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
