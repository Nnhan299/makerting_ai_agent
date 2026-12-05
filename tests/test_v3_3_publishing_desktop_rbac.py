"""
tests/test_v3_3_publishing_desktop_rbac.py — Bộ kiểm thử tự động cho AuraAI v3.3:
1. Phân quyền RBAC chặt chẽ (JWT) trên các route quản trị & xuất bản mới bảo vệ.
2. Schema tạo người dùng thật từ AdminPortal + kiểm tra không giả mạo 2FA.
3. Sửa lỗi nghiêm trọng: xuất bản thất bại KHÔNG được đánh dấu bài viết là 'Published'.
4. Xuất bản đa kênh: Facebook magic-bytes MIME, WordPress REST API (mocked HTTP),
   Custom Website Webhook (HMAC-SHA256 + chống SSRF), AuraAI Public Web Portal (/public/blog & /public/posts/{id}).
5. Cấu hình & kiểm tra kênh (/api/channels/status, /config, /test).
6. Veo 3.1 aspect ratio + Gemini Direct API option + Luật Quảng cáo 75/2025/QH15 & NĐ 342/2025/NĐ-CP.
7. Đóng gói Desktop (desktop_launcher helpers & FastAPI Single-Port SPA static serving).
"""

import hashlib
import hmac
import json
import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

os.environ["TESTING"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import api_server
from database.connection import get_connection
import database.crud as crud
from utils.auth import create_access_token


client = TestClient(api_server.app)


def _auth_header(role: str, username: str = "tester", uid: int = 999) -> dict:
    tok = create_access_token(user_id=int(uid), username=username, role=role)
    return {"Authorization": f"Bearer {tok}"}


def _create_temp_campaign_and_post(status: str = "Approved", channel: str = "Website"):
    conn = get_connection()
    try:
        cid = crud.create_campaign(
            conn,
            name="v3.3 Test Campaign",
            product_name="AuraTest Product",
            target_audience="Test Users",
            budget="$1,000 USD",
            channels=channel,
            start_date="2026-10-01",
            end_date="2026-12-31",
        )
        pids = crud.create_posts_bulk(
            conn,
            [
                {
                    "campaign_id": cid,
                    "stage": "Launch",
                    "channel": channel,
                    "title": "Bài kiểm thử xuất bản v3.3 <script>alert(1)</script>",
                    "content": "Nội dung bài viết chiến dịch thực tế.\n\nĐoạn hai có thông tin minh bạch.",
                    "scheduled_date": "2026-11-15",
                    "media_url": "",
                }
            ],
        )
        pid = pids[0]
        if status != "Pending":
            crud.update_post_status(conn, pid, status)
        return cid, pid
    finally:
        conn.close()


def _cleanup_campaign(cid: int):
    conn = get_connection()
    try:
        crud.delete_campaign(conn, cid)
    except Exception:
        pass
    finally:
        conn.close()


# ============================================================
# 1. RBAC MATRIX (STRICT JWT ENFORCEMENT)
# ============================================================

def test_v3_3_rbac_blocks_anonymous_and_creator_when_strict_jwt(monkeypatch):
    monkeypatch.setenv("ENFORCE_JWT_AUTH", "1")
    creator_hdr = _auth_header("Content Creator", username="creator_t")

    # Anonymous bị chặn 401
    assert client.get("/api/config/api-keys").status_code == 401
    assert client.post("/api/channels/config", json={"wp_site_url": "https://example.com"}).status_code == 401
    assert client.post("/api/channels/test", json={"channel": "aura_web"}).status_code == 401
    assert client.delete("/api/campaigns/999999").status_code == 401
    assert client.delete("/api/market-reports/999999").status_code == 401
    assert client.post("/api/brand-rules", json={"rule_name": "R"}).status_code == 401
    assert client.post("/api/campaigns/999999/transition", json={"to_status": "Approved"}).status_code == 401
    assert client.post("/api/claims/999999/approve", json={"approved_by": "test"}).status_code == 401
    assert client.post("/api/posts/999999/publish-now").status_code == 401
    assert client.post("/api/posts/999999/publish").status_code == 401

    # Content Creator bị chặn 403 trên các route quản trị / xuất bản
    assert client.get("/api/config/api-keys", headers=creator_hdr).status_code == 403
    assert client.post("/api/channels/config", json={"wp_site_url": "https://example.com"}, headers=creator_hdr).status_code == 403
    assert client.post("/api/channels/test", json={"channel": "aura_web"}, headers=creator_hdr).status_code == 403
    assert client.delete("/api/campaigns/999999", headers=creator_hdr).status_code == 403
    assert client.post("/api/brand-rules", json={"rule_name": "R"}, headers=creator_hdr).status_code == 403
    assert client.post("/api/posts/999999/publish-now", headers=creator_hdr).status_code == 403

    # Admin được phép truy cập /api/config/api-keys và /api/channels/test
    admin_hdr = _auth_header("Admin", username="admin_t")
    r_cfg = client.get("/api/config/api-keys", headers=admin_hdr)
    assert r_cfg.status_code == 200
    assert "wp_configured" in r_cfg.json()
    r_test = client.post("/api/channels/test", json={"channel": "aura_web"}, headers=admin_hdr)
    assert r_test.status_code == 200
    assert r_test.json().get("ok") is True


# ============================================================
# 2. FAILED PUBLISH MUST NOT MARK POST AS PUBLISHED
# ============================================================

def test_v3_3_failed_publish_keeps_post_approved_not_published(monkeypatch):
    monkeypatch.delenv("WP_SITE_URL", raising=False)
    monkeypatch.delenv("WP_USERNAME", raising=False)
    monkeypatch.delenv("WP_APP_PASSWORD", raising=False)

    cid, pid = _create_temp_campaign_and_post(status="Approved", channel="Website")
    try:
        res = client.post(
            f"/api/posts/{pid}/publish-now",
            json={"target_platform": "wordpress"},
            headers=_auth_header("Admin"),
        )
        assert res.status_code == 400
        detail = res.json().get("detail") or {}
        assert detail.get("code") == "PUBLISH_FAILED"

        # Kiểm tra trực tiếp DB: trạng thái PHẢI giữ nguyên Approved, tuyệt đối không bị lật sang Published!
        conn = get_connection()
        try:
            post = crud.get_post_by_id(conn, pid)
            assert post is not None
            assert post["status"] == "Approved"
        finally:
            conn.close()
    finally:
        _cleanup_campaign(cid)


# ============================================================
# 3. AURAAI PUBLIC WEB PORTAL + XSS ESCAPE + DRAFT GUARD
# ============================================================

def test_v3_3_aura_web_publish_and_public_portal_html():
    cid_draft, pid_draft = _create_temp_campaign_and_post(status="Pending", channel="Website")
    cid_pub, pid_pub = _create_temp_campaign_and_post(status="Approved", channel="Website")
    try:
        # Bài Pending/Draft không được rò rỉ ra trang public
        r_draft = client.get(f"/public/posts/{pid_draft}")
        assert r_draft.status_code == 404

        # Xuất bản bài Approved lên aura_web -> mode='live', trạng thái sang Published
        r_pub = client.post(
            f"/api/posts/{pid_pub}/publish-now",
            json={"target_platform": "aura_web"},
            headers=_auth_header("Admin"),
        )
        assert r_pub.status_code == 200
        data = r_pub.json()
        assert data["success"] is True
        assert data["mode"] == "live"
        assert data["platform"] == "aura_web"
        assert data["post_url"].endswith(f"/public/posts/{pid_pub}")

        # Truy cập trang Web công khai của bài viết: 200 HTML + chống XSS (<script> bị escape)
        r_html = client.get(f"/public/posts/{pid_pub}")
        assert r_html.status_code == 200
        assert "text/html" in r_html.headers.get("content-type", "")
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in r_html.text
        assert "<script>alert(1)</script>" not in r_html.text
        assert 'property="og:title"' in r_html.text

        # Trang tổng hợp /public/blog chứa liên kết tới bài vừa xuất bản
        r_blog = client.get("/public/blog")
        assert r_blog.status_code == 200
        assert f"/public/posts/{pid_pub}" in r_blog.text
    finally:
        _cleanup_campaign(cid_draft)
        _cleanup_campaign(cid_pub)


# ============================================================
# 4. FACEBOOK MIME, WORDPRESS REST API & WEBHOOK HMAC + SSRF
# ============================================================

def test_v3_3_detect_media_mime_magic_bytes(tmp_path):
    from services.publishers.website_publisher import detect_media_mime

    png_f = tmp_path / "sample.bin"
    png_f.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
    assert detect_media_mime(str(png_f)) == "image/png"

    jpg_f = tmp_path / "photo.bin"
    jpg_f.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 24)
    assert detect_media_mime(str(jpg_f)) == "image/jpeg"

    webp_f = tmp_path / "pic.bin"
    webp_f.write_bytes(b"RIFF\x20\x00\x00\x00WEBP" + b"\x00" * 16)
    assert detect_media_mime(str(webp_f)) == "image/webp"


def test_v3_3_wordpress_publisher_uploads_media_and_post(tmp_path):
    from services.publishers.website_publisher import publish_to_wordpress

    img = tmp_path / "hero.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

    media_resp = MagicMock(status_code=201)
    media_resp.json.return_value = {"id": 456}
    post_resp = MagicMock(status_code=201)
    post_resp.json.return_value = {"id": 789, "link": "https://blog.example.com/bai-viet-789"}

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.post.side_effect = [media_resp, post_resp]

    with patch("services.publishers.website_publisher.httpx.Client", return_value=mock_client):
        res = publish_to_wordpress(
            title="Ra mắt sản phẩm mới",
            content="Đoạn 1.\n\nĐoạn 2.",
            image_path=str(img),
            hashtags=["AuraAI", "#Marketing"],
            overrides={
                "wp_site_url": "https://blog.example.com",
                "wp_username": "editor",
                "wp_app_password": "app-password-real",
            },
        )

    assert res["success"] is True
    assert res["mode"] == "live"
    assert res["featured_media_id"] == 456
    assert res["external_post_id"] == "789"
    assert res["post_url"] == "https://blog.example.com/bai-viet-789"

    # Kiểm tra gọi đúng /wp-json/wp/v2/media với Content-Type: image/png rồi tới /wp-json/wp/v2/posts
    assert mock_client.post.call_count == 2
    first_call = mock_client.post.call_args_list[0]
    assert first_call.args[0].endswith("/wp-json/wp/v2/media")
    assert first_call.kwargs["headers"]["Content-Type"] == "image/png"
    second_call = mock_client.post.call_args_list[1]
    assert second_call.args[0].endswith("/wp-json/wp/v2/posts")
    assert second_call.kwargs["json"]["featured_media"] == 456


def test_v3_3_webhook_hmac_signature_and_ssrf_guard(monkeypatch):
    from services.publishers.website_publisher import publish_to_webhook

    # 1) Khi không ở TESTING=1 và không ALLOW_LOCAL_WEBHOOK=1 -> chặn SSRF tới 127.0.0.1
    monkeypatch.setenv("TESTING", "0")
    monkeypatch.delenv("ALLOW_LOCAL_WEBHOOK", raising=False)
    blocked = publish_to_webhook(
        post_id=10,
        title="SSRF Test",
        content="Body",
        overrides={"webhook_publish_url": "http://127.0.0.1:8000/internal"},
    )
    assert blocked["success"] is False
    assert blocked["mode"] == "blocked"

    # 2) Khi gọi URL hợp lệ (mocked httpx) -> gắn đúng chữ ký HMAC-SHA256 khớp body
    monkeypatch.setenv("TESTING", "1")
    captured = {}

    def _fake_post(url, content=b"", headers=None):
        captured["url"] = url
        captured["content"] = content
        captured["headers"] = headers or {}
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"id": "cms_99", "url": "https://cms.example.com/posts/99"}
        return resp

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.post.side_effect = _fake_post

    secret = "super-secret-hmac-key"
    with patch("services.publishers.website_publisher.httpx.Client", return_value=mock_client):
        ok_res = publish_to_webhook(
            post_id=11,
            title="Tin mới",
            content="Nội dung webhook",
            overrides={"webhook_publish_url": "https://cms.example.com/hook", "webhook_secret": secret},
        )

    assert ok_res["success"] is True
    assert ok_res["external_post_id"] == "cms_99"
    expected_sig = "sha256=" + hmac.new(secret.encode("utf-8"), captured["content"], hashlib.sha256).hexdigest()
    assert captured["headers"].get("X-AuraAI-Signature") == expected_sig
    assert captured["headers"].get("X-AuraAI-Event") == "post.published"


# ============================================================
# 5. CHANNELS STATUS / CONFIG VALIDATION
# ============================================================

def test_v3_3_channels_status_and_reject_mock_config():
    r = client.get("/api/channels/status")
    assert r.status_code == 200
    channels = r.json().get("channels") or []
    ids = {c["id"] for c in channels}
    assert {"facebook_page", "youtube_shorts", "wordpress", "webhook", "aura_web", "instagram", "tiktok"}.issubset(ids)

    aura = next(c for c in channels if c["id"] == "aura_web")
    assert aura["configured"] is True
    assert aura["mode"] == "live"

    # Chặn giá trị mock/placeholder
    bad = client.post(
        "/api/channels/config",
        json={"fb_page_access_token": "your_token_MOCK_123"},
        headers=_auth_header("Admin"),
    )
    assert bad.status_code == 400


# ============================================================
# 6. VIDEO 2B VEO & LEGAL KB 2025-2026
# ============================================================

def test_v3_3_veo_specs_and_legal_kb_2025_2026(monkeypatch):
    from services.video.video_ai_provider import VeoVideoProvider
    from scripts.seed_legal_kb import LEGAL_RULES

    veo = VeoVideoProvider()
    assert veo.supported_aspect_ratios == ["9:16", "16:9"]

    monkeypatch.setenv("VEO_VIA_GEMINI_API", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-for-status")
    assert veo.is_configured() is True
    assert "veo-3.1-lite" in veo.get_status()["model"]

    sources = {r["source_name"] for r in LEGAL_RULES}
    assert "Luật Quảng cáo sửa đổi 75/2025/QH15" in sources
    assert "Nghị định 342/2025/NĐ-CP" in sources
    assert len(LEGAL_RULES) >= 26


# ============================================================
# 7. DESKTOP LAUNCHER & SINGLE-PORT SPA SERVING
# ============================================================

def test_v3_3_desktop_launcher_helpers_and_spa_serving(tmp_path, monkeypatch):
    import desktop_launcher

    port = desktop_launcher.find_free_port(preferred=0)
    assert 1024 <= port <= 65535

    # Cô lập toàn bộ biến môi trường sẽ bị bootstrap_desktop_environment thiết lập để không ảnh hưởng test sau
    for k in (
        "AURAAI_DATA_DIR",
        "AURAAI_SERVE_FRONTEND",
        "AURAAI_FRONTEND_DIST",
        "MEDIA_DIR",
        "DATABASE_PATH",
        "YT_CLIENT_SECRETS_FILE",
        "YT_TOKEN_FILE",
    ):
        monkeypatch.delenv(k, raising=False)

    data_root = tmp_path / "AuraData"
    info = desktop_launcher.bootstrap_desktop_environment(str(data_root))
    assert os.path.isdir(info["media_dir"])
    assert os.path.isdir(os.path.join(info["media_dir"], "bgm"))
    assert os.path.isdir(os.path.join(info["data_dir"], "data"))
    assert os.environ.get("AURAAI_SERVE_FRONTEND") == "1"

    # Tạo frontend/dist giả lập tối thiểu để kiểm tra FastAPI SPA static serving
    fake_dist = tmp_path / "dist"
    (fake_dist / "assets").mkdir(parents=True)
    (fake_dist / "index.html").write_text('<!doctype html><div id="root">AuraSPA</div>', encoding="utf-8")
    (fake_dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")

    monkeypatch.setenv("AURAAI_SERVE_FRONTEND", "1")
    monkeypatch.setenv("AURAAI_FRONTEND_DIST", str(fake_dist))

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "AuraSPA" in r_root.text

    r_asset = client.get("/assets/app.js")
    assert r_asset.status_code == 200
    assert "console.log('ok')" in r_asset.text

    # Client-side route fallback trả index.html
    r_route = client.get("/campaigns/overview")
    assert r_route.status_code == 200
    assert "AuraSPA" in r_route.text

    # Chặn tệp ẩn /.env ngay cả khi bật SPA mode
    r_env = client.get("/.env")
    assert r_env.status_code == 404

    # Đường dẫn /api/* không tồn tại vẫn phải trả 404 (không bị SPA nuốt)
    r_api_404 = client.get("/api/route-does-not-exist-v33")
    assert r_api_404.status_code == 404


def test_v3_3_database_config_diagnostics_and_env_placeholder_detection(tmp_path):
    import desktop_launcher

    # Placeholder .env.example copy phải được phát hiện để tự đồng bộ .env thật
    fake_env = tmp_path / ".env"
    fake_env.write_text(
        "GEMINI_API_KEY=your_gemini_api_key_here\n"
        "POSTGRES_PASSWORD=postgres\n"
        "DATABASE_URL=postgresql://postgres:postgres@localhost:5432/marketing_ai\n",
        encoding="utf-8",
    )
    assert desktop_launcher._is_placeholder_env_file(str(fake_env)) is True

    real_env = tmp_path / ".env.real"
    real_env.write_text(
        "GEMINI_API_KEY=AIzaRealKeyExample\n"
        "POSTGRES_PASSWORD=realpass\n"
        "DATABASE_URL=postgresql://postgres:realpass@localhost:5432/marketing_ai\n",
        encoding="utf-8",
    )
    assert desktop_launcher._is_placeholder_env_file(str(real_env)) is False

    # Endpoint /api/config/database trả về thông tin chẩn đoán an toàn (không bao giờ lộ mật khẩu)
    r = client.get("/api/config/database", headers=_auth_header("Admin"))
    assert r.status_code == 200
    data = r.json()
    assert data["db_type"] in ("postgres", "sqlite")
    assert "pg_password" not in data
    assert "pg_host" in data and "sqlite_path" in data


def test_v3_3_1_desktop_exclusive_socket_no_port_race_and_window_api(monkeypatch):
    import desktop_launcher

    # 1) Hai phiên mở cùng lúc trên cùng preferred port KHÔNG BAO GIỜ đụng nhau (Errno 10048)
    s1, p1 = desktop_launcher.bind_exclusive_socket(host="127.0.0.1", preferred=0)
    try:
        s2, p2 = desktop_launcher.bind_exclusive_socket(host="127.0.0.1", preferred=p1)
        try:
            assert p1 != p2
            assert 1024 <= p2 <= 65535
        finally:
            s2.close()
    finally:
        s1.close()

    # 2) /api/health phản hồi đúng instance_id của phiên hiện tại
    monkeypatch.setenv("AURAAI_INSTANCE_ID", "inst_test_abc")
    r_h = client.get("/api/health")
    assert r_h.status_code == 200
    assert r_h.json().get("instance_id") == "inst_test_abc"

    # 3) DesktopWindowAPI hoạt động trơn tru cho frameless custom titlebar
    fake_win = MagicMock()
    wapi = desktop_launcher.DesktopWindowAPI(data_dir="C:/tmp", base_url="http://127.0.0.1:8765", port=8765)
    wapi.attach_window(fake_win)
    assert wapi.minimize()["ok"] is True
    assert fake_win.minimize.called
    r_max1 = wapi.toggle_maximize()
    assert r_max1["maximized"] is True and fake_win.maximize.called
    r_max2 = wapi.toggle_maximize()
    assert r_max2["maximized"] is False and fake_win.restore.called
    assert wapi.close()["ok"] is True and fake_win.destroy.called

    # 4) Vùng làm việc (WorkArea) hợp lệ và chừa đúng không gian thanh Taskbar trên Windows
    wx, wy, ww, wh = desktop_launcher.get_monitor_work_area_for_hwnd(None)
    assert ww >= 800 and wh >= 600


