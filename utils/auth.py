"""
utils/auth.py — Xác thực bảo mật chuẩn cho AuraAI v3.2:
1. Băm mật khẩu PBKDF2-HMAC-SHA256 kèm salt ngẫu nhiên 16 bytes (260.000 vòng)
   + tương thích ngược kiểm tra & tự nâng cấp hash SHA-256 cũ khi đăng nhập.
2. Ký & xác thực JWT chuẩn RFC 7519 (HMAC-SHA256) không cần phụ thuộc ngoài,
   hỗ trợ kiểm tra chữ ký constant-time và thời hạn hết hạn (exp).
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Dict, Optional

PBKDF2_SCHEME = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 260_000
AUTH_COOKIE_NAME = "aura_access_token"
DEFAULT_TOKEN_TTL_SEC = 60 * 60 * 24  # 24 giờ
REMEMBER_TOKEN_TTL_SEC = 60 * 60 * 24 * 30  # 30 ngày

_CACHED_SECRET: Optional[str] = None


class AuthTokenError(Exception):
    """Lỗi token JWT không hợp lệ hoặc đã hết hạn."""


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + pad).encode("ascii"))


def get_jwt_secret() -> str:
    """Lấy khóa bí mật ký JWT từ biến môi trường JWT_SECRET hoặc sinh khóa cục bộ bền vững."""
    global _CACHED_SECRET
    env_secret = (os.getenv("JWT_SECRET") or "").strip()
    if env_secret and len(env_secret) >= 16 and not env_secret.startswith("your_"):
        return env_secret
    if _CACHED_SECRET:
        return _CACHED_SECRET

    # Lưu khóa tự sinh trong data/.jwt_secret (ưu tiên AURAAI_DATA_DIR khi chạy bản Desktop đóng gói)
    data_dir = (os.getenv("AURAAI_DATA_DIR") or "").strip()
    base_dir = data_dir if data_dir else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    secret_file = os.path.join(base_dir, "data", ".jwt_secret")
    try:
        if os.path.exists(secret_file):
            stored = open(secret_file, "r", encoding="utf-8").read().strip()
            if len(stored) >= 32:
                _CACHED_SECRET = stored
                return _CACHED_SECRET
        os.makedirs(os.path.dirname(secret_file), exist_ok=True)
        generated = secrets.token_urlsafe(48)
        with open(secret_file, "w", encoding="utf-8") as f:
            f.write(generated)
        _CACHED_SECRET = generated
        return _CACHED_SECRET
    except OSError:
        _CACHED_SECRET = secrets.token_urlsafe(48)
        return _CACHED_SECRET


# ---------------------------------------------------------------------------
# Password Hashing (PBKDF2-HMAC-SHA256 + Salted + Legacy SHA-256 upgrade)
# ---------------------------------------------------------------------------

def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Băm mật khẩu bằng PBKDF2-HMAC-SHA256 kèm salt ngẫu nhiên 16 byte."""
    if not isinstance(password, str) or not password:
        raise ValueError("Mật khẩu không được để trống.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{PBKDF2_SCHEME}${iterations}${_b64url_encode(salt)}${_b64url_encode(dk)}"


def needs_rehash(stored_hash: str) -> bool:
    """Kiểm tra hash mật khẩu có phải định dạng SHA-256 cũ (không salt) hoặc vòng lặp thấp hơn chuẩn không."""
    if not stored_hash or "$" not in stored_hash:
        return True
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != PBKDF2_SCHEME:
        return True
    try:
        return int(parts[1]) < PBKDF2_ITERATIONS
    except ValueError:
        return True


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Xác minh mật khẩu constant-time; hỗ trợ cả PBKDF2 mới và SHA-256 cũ để tự nâng cấp."""
    if not plain_password or not stored_hash:
        return False

    if stored_hash.startswith(f"{PBKDF2_SCHEME}$"):
        parts = stored_hash.split("$")
        if len(parts) != 4:
            return False
        try:
            iterations = int(parts[1])
            salt = _b64url_decode(parts[2])
            expected_dk = _b64url_decode(parts[3])
            actual_dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, iterations)
            return hmac.compare_digest(actual_dk, expected_dk)
        except Exception:
            return False

    # Tương thích ngược với tài khoản cũ hash bằng SHA-256 thuần (64 hex chars)
    legacy_hex = hashlib.sha256(plain_password.encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy_hex, stored_hash.strip().lower())


# ---------------------------------------------------------------------------
# Signed JWT (HS256, RFC 7519)
# ---------------------------------------------------------------------------

def create_access_token(
    user_id: int,
    username: str,
    role: str,
    ttl_seconds: Optional[int] = None,
    remember_me: bool = False,
) -> str:
    """Tạo JWT chuẩn ký HMAC-SHA256 kèm thời hạn exp."""
    now = int(time.time())
    ttl = ttl_seconds if ttl_seconds is not None else (REMEMBER_TOKEN_TTL_SEC if remember_me else DEFAULT_TOKEN_TTL_SEC)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "uid": int(user_id),
        "username": str(username),
        "role": str(role or "Content Creator"),
        "iat": now,
        "exp": now + int(ttl),
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def verify_access_token(token: str) -> Dict[str, Any]:
    """Xác thực chữ ký HS256 và hạn sử dụng của JWT. Ném AuthTokenError nếu sai/hết hạn."""
    if not token or not isinstance(token, str):
        raise AuthTokenError("Thiếu token xác thực.")
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise AuthTokenError("Định dạng JWT không hợp lệ.")
    h_b64, p_b64, s_b64 = parts
    try:
        header = json.loads(_b64url_decode(h_b64).decode("utf-8"))
        if header.get("alg") != "HS256":
            raise AuthTokenError("Thuật toán JWT không được hỗ trợ.")
        signing_input = f"{h_b64}.{p_b64}".encode("ascii")
        expected_sig = hmac.new(get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(s_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            raise AuthTokenError("Chữ ký JWT không hợp lệ.")
        payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    except AuthTokenError:
        raise
    except Exception as exc:
        raise AuthTokenError(f"Không thể giải mã JWT: {exc}") from exc

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or time.time() >= float(exp):
        raise AuthTokenError("Phiên đăng nhập (JWT) đã hết hạn.")
    return payload


def extract_token_from_request(request) -> Optional[str]:
    """Trích xuất JWT từ Authorization Bearer header, cookie aura_access_token hoặc query token."""
    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        tok = auth_header[7:].strip()
        if tok:
            return tok
    cookie_tok = (request.cookies.get(AUTH_COOKIE_NAME) or "").strip()
    if cookie_tok:
        return cookie_tok
    query_tok = (request.query_params.get("token") or "").strip()
    if query_tok:
        return query_tok
    return None
