"""
tests/test_v3_2_hardening.py — Bộ kiểm thử toàn diện cho gói nâng cấp P0 -> P1 -> P2 (AuraAI v3.2):
- P0.1: PBKDF2-HMAC-SHA256 + tự nâng cấp SHA-256 cũ, HS256 JWT ký thật, strict production RBAC (chặn bypass header), bảo vệ /media/{path}, last_login thật.
- P0.2: Chặn publish bài chưa Approved, chặn dữ liệu simulated nhiễm độc Brand Memory, tắt số liệu bịa ở quantitative_engine, tắt mock ở LLMClient production.
- P0.3: Clear-cache xóa thật media/temp & cooldown LLM, kiểm tra timeout FFmpeg.
- P1.1: BackgroundJobWorker bất đồng bộ, polling tiến độ %, hủy job, recover orphaned jobs, async_mode cho image/video.
- P1.2: Composite cutout gradient + text wrap, KOC weighted penalty & DB rules, VectorMemory NumPy cosine.
- P2.1: Kling HS256 JWT, magic-bytes MIME detection, thư viện 4 file BGM royalty-free.
- P2.2: Analytics Z-score anomaly detection & period_comparison.
"""

import hashlib
import io
import os
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import api_server
import database.crud as crud
import database.models as db_models
import services.scheduler as scheduler_mod
import services.vector_memory as vm_mod
from agents.quantitative_engine import QuantitativeMarketingEngine
from services.analytics_service import compute_analytics_dashboard
from services.image_provider import extract_product_cutout, _render_text_overlays_pillow
from services.job_worker import BackgroundJobWorker, recover_orphaned_jobs
from services.video.koc_video_auditor import _compute_violation_penalty
from services.video.video_ai_provider import _build_kling_hs256_jwt, _detect_image_mime
from utils.auth import (
    AuthTokenError,
    create_access_token,
    hash_password,
    needs_rehash,
    verify_access_token,
    verify_password,
)
from utils.llm_client import LLMClient, LLMUnavailableError


def _make_isolated_sqlite(db_path: Path):
    def _conn():
        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    orig = db_models.get_connection
    db_models.get_connection = _conn
    try:
        db_models.init_database()
    finally:
        db_models.get_connection = orig
    return _conn


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    db_file = tmp_path / "v32_hardening.db"
    conn_fn = _make_isolated_sqlite(db_file)
    monkeypatch.setattr(api_server, "get_connection", conn_fn)
    monkeypatch.setattr(scheduler_mod, "get_connection", conn_fn)
    monkeypatch.setattr(vm_mod, "get_connection", conn_fn)
    monkeypatch.setattr(api_server, "seed_pureglow_if_needed", lambda: None)
    monkeypatch.setenv("TESTING", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    conn = conn_fn()
    try:
        crud.create_user(conn, "admin_t", "AdminPass#123", "Sys Admin", "a@test.vn", "Admin")
        crud.create_user(conn, "lead_t", "LeadPass#123", "Mkt Lead", "l@test.vn", "Marketing Lead")
        crud.create_user(conn, "creator_t", "CreatorPass#123", "Creator A", "c@test.vn", "Content Creator")
    finally:
        conn.close()

    with TestClient(api_server.app) as tc:
        yield tc, conn_fn, tmp_path


def test_p0_1_pbkdf2_rehash_and_real_hs256_jwt(isolated_env):
    """P0.1: PBKDF2 có salt, tự nâng cấp SHA-256 cũ khi đăng nhập, và JWT HS256 kiểm chữ ký & exp."""
    _, conn_fn, _ = isolated_env

    # 1. Salt ngẫu nhiên khác nhau cho cùng 1 mật khẩu
    h1 = hash_password("Secret@2026")
    h2 = hash_password("Secret@2026")
    assert h1.startswith("pbkdf2_sha256$260000$")
    assert h1 != h2
    assert verify_password("Secret@2026", h1) is True
    assert verify_password("wrong", h1) is False
    assert needs_rehash(h1) is False

    # 2. Tài khoản hash SHA-256 cũ tự nâng cấp sang PBKDF2 & cập nhật last_login khi đăng nhập
    legacy_sha = hashlib.sha256(b"LegacyPass1").hexdigest()
    assert needs_rehash(legacy_sha) is True
    conn = conn_fn()
    try:
        conn.execute(
            "INSERT INTO users (username, password_hash, full_name, email, role, is_active) VALUES (?, ?, ?, ?, ?, 1)",
            ("legacy_u", legacy_sha, "Legacy User", "old@test.vn", "Content Creator"),
        )
        conn.commit()
        authed = crud.authenticate_user(conn, "legacy_u", "LegacyPass1")
        assert authed is not None and authed["username"] == "legacy_u"
        row = conn.execute("SELECT password_hash, last_login FROM users WHERE username = 'legacy_u'").fetchone()
        assert row["password_hash"].startswith("pbkdf2_sha256$")
        assert row["last_login"] is not None
    finally:
        conn.close()

    # 3. JWT HS256: hợp lệ, giả mạo bị chặn, hết hạn bị chặn
    tok = create_access_token(user_id=99, username="admin_t", role="Admin", ttl_seconds=60)
    claims = verify_access_token(tok)
    assert claims["uid"] == 99 and claims["role"] == "Admin"

    tampered = tok[:-4] + ("AAAA" if not tok.endswith("AAAA") else "BBBB")
    with pytest.raises(AuthTokenError):
        verify_access_token(tampered)

    expired = create_access_token(user_id=99, username="admin_t", role="Admin", ttl_seconds=-5)
    with pytest.raises(AuthTokenError):
        verify_access_token(expired)


def test_p0_1_strict_production_rbac_and_protected_media(isolated_env, monkeypatch):
    """P0.1: Chế độ production chặn hoàn toàn bypass không token hoặc giả mạo X-User-Role + bảo vệ /media."""
    tc, conn_fn, tmp_path = isolated_env
    monkeypatch.setenv("ENFORCE_JWT_AUTH", "1")

    # 1. Không có JWT hoặc giả mạo X-User-Role: Admin -> đều bị chặn 401
    r_anon = tc.post("/api/admin/clear-cache")
    assert r_anon.status_code == 401
    r_spoof = tc.post("/api/admin/clear-cache", headers={"X-User-Role": "Admin"})
    assert r_spoof.status_code == 401
    r_create_spoof = tc.post(
        "/api/users",
        headers={"X-User-Role": "Admin"},
        json={"username": "hacker", "name": "Hacker", "role": "Admin", "password": "Password123"},
    )
    assert r_create_spoof.status_code == 401

    # 2. Đăng nhập Creator -> nhận JWT thật, nhưng gọi route Admin -> bị chặn 403 (kể cả tự gửi X-User-Role: Admin!)
    r_login_c = tc.post("/api/auth/login", json={"username": "creator_t", "password": "CreatorPass#123"})
    assert r_login_c.status_code == 200
    creator_tok = r_login_c.json()["token"]
    r_c_admin = tc.post(
        "/api/config/api-keys",
        headers={"Authorization": f"Bearer {creator_tok}", "X-User-Role": "Admin"},
        json={"gemini_api_key": "AIzaRealLookingKey123456"},
    )
    assert r_c_admin.status_code == 403

    # 3. Đăng nhập Admin -> được phép tạo user mới (nhưng mật khẩu < 6 ký tự bị từ chối 400)
    r_login_a = tc.post("/api/auth/login", json={"username": "admin_t", "password": "AdminPass#123"})
    assert r_login_a.status_code == 200
    admin_tok = r_login_a.json()["token"]
    r_weak = tc.post(
        "/api/users",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"username": "new_u", "name": "New User", "password": "123"},
    )
    assert r_weak.status_code == 400
    r_ok = tc.post(
        "/api/users",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"username": "new_u", "name": "New User", "password": "StrongPass#1"},
    )
    assert r_ok.status_code == 200

    # 4. Endpoint /media/{path} chặn Path Traversal & chặn Content Creator tải tệp thuộc owner khác
    r_trav = tc.get("/media/../../.env")
    assert r_trav.status_code in (400, 403, 404)

    media_dir = tmp_path / "media_sec"
    (media_dir / "products").mkdir(parents=True, exist_ok=True)
    secret_png = media_dir / "products" / "owner_other.png"
    Image.new("RGB", (32, 32), (10, 20, 30)).save(secret_png)
    monkeypatch.setenv("MEDIA_DIR", str(media_dir))

    conn = conn_fn()
    try:
        crud.create_media_asset(
            conn,
            asset_type="product_raw",
            file_path=str(secret_png),
            file_url="/media/products/owner_other.png",
            owner_id="other_creator_999",
        )
    finally:
        conn.close()

    # Clear cookie trên client trước khi test ẩn danh
    tc.post("/api/auth/logout")
    r_m_anon = tc.get("/media/products/owner_other.png")
    assert r_m_anon.status_code == 401
    r_m_creator = tc.get("/media/products/owner_other.png", headers={"Authorization": f"Bearer {creator_tok}"})
    assert r_m_creator.status_code == 403
    r_m_admin = tc.get("/media/products/owner_other.png", headers={"Authorization": f"Bearer {admin_tok}"})
    assert r_m_admin.status_code == 200


def test_p0_2_logic_guards_no_simulated_learning_no_fake_swot_no_prod_mock(isolated_env, monkeypatch):
    """P0.2: Chặn xuất bản bài chưa Approved, chặn simulated vào Brand Memory, không bịa SWOT, không mock production LLM."""
    tc, conn_fn, _ = isolated_env

    conn = conn_fn()
    try:
        cid = crud.create_campaign(conn, "Test Camp", "Test Prod", "Adults", "10000000", "Facebook", "2026-11-01", "2026-12-01")
        pids = crud.create_posts_bulk(conn, [{
            "campaign_id": cid, "stage": "Launch", "channel": "Facebook",
            "title": "Bài chưa duyệt", "content": "Nội dung bài chưa duyệt", "scheduled_date": "2026-11-28",
        }])
        pid = pids[0]
    finally:
        conn.close()

    # 1. Bài đang Pending -> publish-now bị chặn 400 POST_NOT_APPROVED
    r_unapp = tc.post(f"/api/posts/{pid}/publish-now")
    assert r_unapp.status_code == 400
    assert r_unapp.json()["detail"]["code"] == "POST_NOT_APPROVED"

    # 2. Duyệt bài qua /feedback (is_approved=True) -> tự chuyển status='Approved' -> publish-now thành công
    r_fb = tc.post(f"/api/posts/{pid}/feedback", json={"is_approved": True, "feedback_note": "OK"})
    assert r_fb.status_code == 200
    r_pub = tc.post(f"/api/posts/{pid}/publish-now")
    assert r_pub.status_code == 200 and r_pub.json()["mode"] == "simulated"

    # 3. Sync metrics ở chế độ simulated -> KHÔNG được nạp vào brand_memory_embeddings làm top_performing
    r_sync = tc.post(f"/api/posts/{pid}/sync-metrics")
    assert r_sync.status_code == 200
    assert r_sync.json()["mode"] == "simulated"
    assert r_sync.json()["learned_to_brand_memory"] is False

    # 4. QuantitativeMarketingEngine không còn số liệu bịa cứng (68% Apple, Xpring, La Roche-Posay)
    swot_out = QuantitativeMarketingEngine.analyze_swot_quantitative({
        "strengths": "Kem dưỡng ẩm chứa Ceramide 3%",
        "weaknesses": "Thương hiệu mới",
        "opportunities": "Khách quan tâm thành phần minh bạch",
        "threats": "Nhiều đối thủ giảm giá",
    })
    assert "CHIẾN LƯỢC S-O" in swot_out
    assert "La Roche-Posay" not in swot_out
    assert "68%" not in swot_out

    # 5. LLMClient ở chế độ production (TESTING=0) không trả mock giả mà báo LLMUnavailableError
    monkeypatch.setenv("TESTING", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    client_prod = LLMClient()
    with pytest.raises(LLMUnavailableError):
        client_prod.call("sys", "user")


def test_p0_3_real_clear_cache_cleans_temp_and_cooldown(isolated_env, monkeypatch):
    """P0.3: /api/admin/clear-cache xóa thật file rác trong media/temp và reset model cooldown."""
    import utils.llm_client as llm_mod
    tc, _, tmp_path = isolated_env

    mroot = tmp_path / "media_cache"
    tdir = mroot / "temp"
    tdir.mkdir(parents=True, exist_ok=True)
    f1 = tdir / "leftover_1.tmp"
    f2 = tdir / "leftover_2.mp3"
    f1.write_bytes(b"12345")
    f2.write_bytes(b"abcdefghij")
    monkeypatch.setenv("MEDIA_DIR", str(mroot))
    llm_mod._DEGRADED_MODELS["gemini-test-model"] = time.time()

    r = tc.post("/api/admin/clear-cache")
    assert r.status_code == 200
    body = r.json()
    assert body["deleted_temp_files"] == 2
    assert body["freed_bytes"] == 15
    assert body["cleared_model_cooldowns"] >= 1
    assert not f1.exists() and not f2.exists()
    assert "gemini-test-model" not in llm_mod._DEGRADED_MODELS


def test_p1_1_background_job_worker_async_polling_cancel_and_recovery(isolated_env):
    """P1.1: BackgroundJobWorker chạy nền, polling tiến độ %, hủy job & recover job treo khi restart."""
    tc, conn_fn, _ = isolated_env

    # 1. Async generate-variants trả về ngay job_key & status=queued -> poll đến succeeded
    r_async = tc.post(
        "/api/images/generate-variants",
        json={"product_name": "Async Prod", "variants_count": 1, "allow_local_fallback": True, "async_mode": True},
    )
    assert r_async.status_code == 200
    info = r_async.json()
    assert info["async_mode"] is True and info["job_key"].startswith("image_")

    deadline = time.time() + 15
    final_state = None
    while time.time() < deadline:
        st = tc.get(f"/api/jobs/{info['job_key']}").json()
        if st["status"] in ("succeeded", "failed", "cancelled"):
            final_state = st
            break
        time.sleep(0.15)
    assert final_state is not None and final_state["status"] == "succeeded"
    assert final_state["progress_pct"] == 100

    # 2. Hủy job đang chạy trên BackgroundJobWorker
    worker = BackgroundJobWorker(max_workers=2)
    try:
        def _slow(progress_cb, cancel_ev):
            progress_cb(30, "Đang chạy...")
            for _ in range(40):
                if cancel_ev.is_set():
                    return {"cancelled": True}
                time.sleep(0.05)
            return {"ok": True}

        st_slow = worker.submit_job("image", _slow, job_key="test_cancel_1")
        assert worker.cancel_job(st_slow.job_key) is True
        assert worker.get_job(st_slow.job_key)["status"] == "cancelled"
    finally:
        worker.shutdown()

    # 3. Recover orphaned jobs khi server restart
    conn = conn_fn()
    try:
        jid = crud.create_image_generation_job(conn, provider="test", status="running")
        rec = recover_orphaned_jobs(conn)
        assert rec["image_jobs"] >= 1
        job = crud.get_image_generation_job(conn, jid)
        assert job["status"] == "failed"
    finally:
        conn.close()


def test_p1_2_composite_cutout_multiline_and_koc_penalties():
    """P1.2: Cutout tách được nền có gradient nhẹ, text overlay đa dòng & KOC trừ điểm theo trọng số."""
    # Ảnh nền gradient xám nhẹ có vật thể xanh ở giữa
    im = Image.new("RGB", (120, 120))
    px = im.load()
    for y in range(120):
        for x in range(120):
            bg = 235 - int(y * 0.15)
            px[x, y] = (bg, bg, bg)
    for y in range(30, 90):
        for x in range(35, 85):
            px[x, y] = (20, 90, 200)
    cut = extract_product_cutout(im)
    assert cut.width < 90 and cut.height < 90  # Đã cắt gọn nền ngoài

    # Text overlay đa dòng không lỗi
    out_canvas = _render_text_overlays_pillow(
        Image.new("RGBA", (600, 600), (240, 240, 245, 255)),
        badge_text="ƯU ĐÃI MỚI",
        slogan_text="Đây là khẩu hiệu quảng cáo dài nhiều chữ cần tự động xuống dòng hợp lý",
        cta_text="Mua ngay",
    )
    assert out_canvas.size == (600, 600)

    # KOC penalty theo mức độ nghiêm trọng
    assert _compute_violation_penalty({"offending_text": "chữa khỏi", "violation_type": "y tế"}) == 25.0
    assert _compute_violation_penalty({"offending_text": "số 1", "violation_type": "so sánh"}) == 18.0
    assert _compute_violation_penalty({"offending_text": "được tài trợ", "violation_type": "thiếu nhãn"}) == 10.0


def test_p2_kling_jwt_mime_bgm_and_analytics_zscore(isolated_env):
    """P2.1 & P2.2: Kling HS256 JWT, MIME magic-bytes, 4 BGM files, và Z-score anomaly + period comparison."""
    # 1. Kling JWT HS256 gồm đúng 3 phần chuẩn
    jwt_kling = _build_kling_hs256_jwt("ak_demo_123", "sk_secret_456")
    assert len(jwt_kling.split(".")) == 3

    # 2. Magic-bytes MIME detection
    _, conn_fn, tmp_path = isolated_env
    jpg_p = tmp_path / "sample.jpg"
    Image.new("RGB", (16, 16), (255, 0, 0)).save(jpg_p, format="JPEG")
    assert _detect_image_mime(str(jpg_p)) == "image/jpeg"

    # 3. BGM library đã có >= 4 file MP3 royalty-free
    bgm_files = list(Path("media/bgm").glob("*.mp3"))
    assert len(bgm_files) >= 4

    # 4. Z-score anomaly detection & period_comparison trên Analytics
    conn = conn_fn()
    try:
        cid = crud.create_campaign(conn, "ZScore Camp", "Prod Z", "All", "50000000", "TikTok", "2026-11-01", "2026-11-30")
        rows = [
            ("2026-11-01", 1000000, 4000000, 10),
            ("2026-11-02", 1050000, 4200000, 11),
            ("2026-11-03", 980000, 4100000, 10),
            ("2026-11-04", 1020000, 4300000, 12),
            ("2026-11-05", 5500000, 4000000, 10),  # Đột biến chi phí (Z > 1.8)
        ]
        for dt, sp, rv, cv in rows:
            conn.execute(
                """INSERT INTO performance_metrics
                   (campaign_id, channel, metric_date, traffic_type, impressions, reach, engagements, clicks, conversions, spend, revenue, mode, data_source)
                   VALUES (?, 'TikTok', ?, 'paid', 10000, 8000, 500, 200, ?, ?, ?, 'manual', 'csv_import')""",
                (cid, dt, cv, sp, rv),
            )
        conn.commit()
        dash = compute_analytics_dashboard(conn)
        spike_anoms = [a for a in dash["anomalies"] if a["type"] == "spend_spike"]
        assert len(spike_anoms) >= 1
        assert spike_anoms[0]["z_score"] is not None and spike_anoms[0]["z_score"] >= 1.8
        assert dash["period_comparison"]["available"] is True
    finally:
        conn.close()
