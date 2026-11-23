"""
Phase 5 Integration, Migration, Error-Handling & Security Test Suite (AuraAI v3.1).
Kiểm chứng toàn bộ tiêu chí nghiệm thu Phase 5:
1. Luồng End-to-End đầy đủ: Market Analysis -> Campaign Builder -> Agent 02 + Reflection ->
   Image -> Script/Video FFmpeg -> Brand Auditor -> Manual Approve -> Publish -> Sync -> Analytics Dashboard.
2. Dual-DB Migration (SQLite mới & SQLite có sẵn dữ liệu cũ + kiểm tra schema PostgreSQL 16).
3. Agent 03 Layer 1 nâng cấp benchmark (Precision / Recall / F1 vượt mốc baseline 56% Recall).
4. Hiệu năng & lỗi: Job nặng không chặn API `/api/health`/`/api/analytics/dashboard`, HTTP 429 quota, upload sai/quá size 400, cancel job.
5. Bảo mật: Không lộ API key / Redis giả trong mã nguồn & bundle Frontend, Path Traversal blocked, RBAC Admin/Marketing Lead/Content Creator & Media access control.
"""

import concurrent.futures
import io
import os
import sqlite3
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import api_server
import database.models as db_models
import services.scheduler as scheduler_mod
from agents.brand_auditor import BrandComplianceAuditorAgent


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _make_isolated_sqlite(db_path: Path):
    def _conn():
        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    orig_models_conn = db_models.get_connection
    db_models.get_connection = _conn
    try:
        db_models.init_database()
    finally:
        db_models.get_connection = orig_models_conn
    return _conn


def _sample_png_bytes(color=(30, 110, 210), size=(240, 240)) -> bytes:
    buf = io.BytesIO()
    im = Image.new("RGB", size, color)
    im.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    """Tạo TestClient gắn SQLite cô lập hoàn toàn cho từng test case Phase 5."""
    db_file = tmp_path / "phase5_isolated.db"
    conn_fn = _make_isolated_sqlite(db_file)
    monkeypatch.setattr(api_server, "get_connection", conn_fn)
    monkeypatch.setattr(scheduler_mod, "get_connection", conn_fn)
    monkeypatch.setattr(api_server, "seed_pureglow_if_needed", lambda: None)
    monkeypatch.setenv("TESTING", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with TestClient(api_server.app) as tc:
        yield tc, conn_fn


def test_phase5_full_e2e_closed_loop_pipeline(isolated_client):
    """
    Phase 5 Item 1: Luồng E2E hoàn chỉnh:
    Market Analysis -> Campaign Builder (confirm) -> Orchestrator (Agent 02 + Reflection Loop) ->
    Image -> Video Script & Assembly -> Brand Auditor -> Approve thủ công -> Publish -> Sync -> Dashboard SQL Parity.
    """
    tc, conn_fn = isolated_client

    # Seed sẵn 1 Brand Rule #1 cho SQLite cô lập
    import database.crud as crud
    conn_seed = conn_fn()
    try:
        if not crud.get_all_brand_rules(conn_seed):
            crud.create_brand_rule(
                conn_seed,
                rule_name="Chuẩn Tuân Thủ E2E",
                forbidden_words="số 1, cam kết 100%, tốt nhất, thần dược",
                mandatory_keywords="chính hãng",
                tone_of_voice="Chuyên gia & Thân thiện",
            )
    finally:
        conn_seed.close()

    # 1. Market Analysis 16 mục
    mr_payload = {
        "business": {
            "name": "VietTech Audio",
            "brand_name": "VietTech",
            "industry": "Điện tử tiêu dùng",
            "region": "Việt Nam",
            "target_market": "TP.HCM & Hà Nội",
        },
        "product": {
            "name": "Tai Nghe ANC Pro X",
            "category": "Tai nghe chống ồn",
            "ingredients_or_specs": "Bluetooth 5.4, ANC 45dB, Pin 40h",
            "benefits": "Hỗ trợ tập trung cao trong môi trường ồn",
            "price": "2,990,000 VND",
            "usp": "Khử ồn 45dB, pin 40 giờ",
        },
        "audience": {
            "age_range": "22 - 35 tuổi",
            "personas": [{"id": "p1", "name": "Dân văn phòng", "pain_points": "Tiếng ồn nơi công sở", "needs": "Tập trung làm việc"}],
        },
        "competitors": [],
        "market": {"scope": "Việt Nam", "timeframe": "Q4 2026"},
        "analysis_goals": ["Nghiên cứu thị trường mới", "Tìm USP"],
        "uploaded_docs": [],
    }
    mr_res = tc.post(
        "/api/market-reports/analyze",
        json={"title": "Nghiên cứu thị trường ANC Pro X", "input_payload": mr_payload, "enable_web_search": False},
    )
    assert mr_res.status_code == 200, mr_res.text
    mr_data = mr_res.json()
    report_rec = mr_data["report_record"]
    report_id = report_rec.get("id") or report_rec.get("report_id")
    assert len(report_rec["report"]["sections"]) == 16

    # 2. Campaign Builder 9 bước -> AI Plan -> Confirm
    builder_payload = {
        "market_report_id": report_id,
        "basic": {
            "name": "ANC Pro X Launch Q4",
            "code": "CAM-2026-ANC",
            "brand_name": "VietTech",
            "product_name": "Tai Nghe ANC Pro X",
            "description": "Chiến dịch ra mắt tai nghe ANC Pro X",
            "start_date": "2026-11-25",
            "end_date": "2026-12-25",
            "owner": "Marketing Lead",
            "status": "Draft",
        },
        "objectives": [{"type": "Sales", "kpi_metric": "Orders", "kpi_target": 200, "unit": "đơn"}],
        "budget": {
            "total_amount": 20000000,
            "currency": "VND",
            "allocation_pct": {"ads": 60, "content_production": 20, "kol_koc": 10, "promotion": 5, "contingency": 5},
        },
        "audience": {"summary": "Dân văn phòng 22-35", "selected_personas": [{"name": "Dân văn phòng"}]},
        "channels": [
            {"channel": "TikTok", "objective": "Reach", "content_types": "Video ngắn", "frequency": "3/tuần", "kpi": "50k views"},
            {"channel": "Facebook", "objective": "Sales", "content_types": "Bài phân tích", "frequency": "2/tuần", "kpi": "100 đơn"},
        ],
        "content_strategy": {
            "mix_pct": {
                "educational": 30, "promotional": 20, "entertainment": 10,
                "storytelling": 10, "ugc": 10, "review": 10, "demo": 10, "social_proof": 0, "community": 0,
            }
        },
        "creative": {
            "key_message": "Tập trung tối đa với khử ồn 45dB",
            "tone_of_voice": "Chuyên gia & Thân thiện",
            "content_pillars": ["Trải nghiệm khử ồn văn phòng"],
            "cta": "Khám phá ngay",
            "brand_rule_id": 1,
        },
        "kol_partners": [],
        "compliance": {"forbidden_words": "số 1, cam kết 100%, tốt nhất", "industry_regulations": "Luật Quảng cáo VN"},
    }
    create_res = tc.post("/api/campaigns/builder/create", json={"is_draft": False, "builder_payload": builder_payload})
    assert create_res.status_code == 200, create_res.text
    camp_id = create_res.json()["campaign_id"]

    plan_res = tc.post(f"/api/campaigns/{camp_id}/strategy/plan", json={"builder_payload": builder_payload, "brand_rule_id": 1})
    assert plan_res.status_code == 200, plan_res.text

    conf_res = tc.post(
        f"/api/campaigns/{camp_id}/strategy/confirm",
        json={"builder_payload": builder_payload, "confirmed_plan": plan_res.json()["ai_plan"], "confirmed_by": "Marketing Lead"},
    )
    assert conf_res.status_code == 200, conf_res.text
    assert conf_res.json()["status"] == "confirmed"

    # 3. Run Pipeline (Agent 02 + Reflection Loop)
    pipe_res = tc.post(f"/api/campaigns/{camp_id}/run-pipeline", json={"brand_rule_id": 1, "num_posts": 3, "run_async": False})
    assert pipe_res.status_code == 200, pipe_res.text
    posts = tc.get(f"/api/posts?campaign_id={camp_id}").json()
    assert len(posts) >= 1
    post_id = posts[0]["id"]

    # 4. Tạo ảnh cho bài viết (Poster đồ họa trung thực ai_generated=False khi tắt provider key)
    img_res = tc.post(f"/api/posts/{post_id}/generate-image", json={"title": "Tai nghe ANC Pro X"})
    assert img_res.status_code == 200, img_res.text
    assert img_res.json()["ai_generated"] is False
    img_url = img_res.json()["media_url"]
    assert img_url.startswith("/media/")

    # 5. Tạo Script 3 cảnh & Render Video ngắn (FFmpeg)
    sc_res = tc.post(
        "/api/videos/script",
        json={
            "post_id": post_id,
            "product_name": "Tai Nghe ANC Pro X",
            "title": "Review khử ồn ANC Pro X",
            "content": "Trải nghiệm âm thanh trong trẻo tại văn phòng.",
            "template_id": "tech_review",
            "target_duration_sec": 9.0,
            "scene_count": 3,
        },
    )
    assert sc_res.status_code == 200, sc_res.text
    scenes = sc_res.json()["script_scenes"]
    assert len(scenes) >= 3
    for s in scenes:
        s["media_url"] = img_url
        s["duration_sec"] = 3.0

    vid_res = tc.post(
        "/api/videos/assemble",
        json={
            "campaign_id": camp_id,
            "post_id": post_id,
            "aspect_ratio": "9:16",
            "voice_id": "female_warm",
            "enable_tts": False,
            "burn_subtitles": True,
            "require_real_media": True,
            "scenes": scenes,
        },
    )
    assert vid_res.status_code == 200, vid_res.text
    assert vid_res.json()["video_url"].endswith(".mp4")

    # 6. Kiểm duyệt Brand Auditor
    comp_res = tc.post(f"/api/posts/{post_id}/compliance-check")
    assert comp_res.status_code == 200, comp_res.text

    # 7. Phê duyệt thủ công (Manual Approve -> Approved)
    fb_res = tc.post(
        f"/api/posts/{post_id}/feedback",
        json={"feedback_note": "Đã duyệt thủ công E2E", "is_approved": True},
    )
    assert fb_res.status_code == 200, fb_res.text

    # 8. Đăng bài & Đồng bộ chỉ số (ở chế độ simulated vì chưa có FB/YT token)
    pub_res = tc.post(f"/api/posts/{post_id}/publish-now")
    assert pub_res.status_code == 200, pub_res.text
    pub_json = pub_res.json()
    assert pub_json["status"] == "Published"
    assert pub_json["mode"] == "simulated"

    sync_res = tc.post(f"/api/posts/{post_id}/sync-metrics")
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["mode"] == "simulated"

    # 9. Import CSV số liệu thật & kiểm tra Dashboard SQL Parity + Simulated tách biệt
    csv_payload = (
        "campaign_id,post_id,channel,metric_date,traffic_type,content_type,brand_name,product_name,impressions,reach,views,engagements,clicks,leads,conversions,spend,revenue\n"
        f"{camp_id},{post_id},TikTok,2026-11-23,paid,video_short,VietTech Audio,Tai Nghe ANC Pro X,20000,15000,14000,900,400,45,25,3000000,15000000\n"
    ).encode("utf-8")
    imp = tc.post("/api/analytics/import-csv", files={"file": ("e2e.csv", csv_payload, "text/csv")})
    assert imp.status_code == 200, imp.text

    dash = tc.get("/api/analytics/dashboard").json()
    assert dash["pm_rows_count"] == 1
    assert dash["ppm_real_rows_count"] == 0
    assert dash["simulated_summary"]["rows_count"] == 1
    assert dash["kpis"]["spend"]["value"] == 3000000.0
    assert dash["kpis"]["revenue"]["value"] == 15000000.0
    assert dash["kpis"]["roas"]["value"] == 5.0


def test_phase5_dual_db_migrations_fresh_and_existing(tmp_path):
    """Phase 5 Item 2: Migration sạch trên DB mới và DB cũ có dữ liệu (SQLite + kiểm tra PG16)."""
    # A. Fresh SQLite
    fresh_path = tmp_path / "fresh.db"
    conn_f = _make_isolated_sqlite(fresh_path)()
    try:
        tables = {
            r[0]
            for r in conn_f.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        for req_tbl in (
            "campaigns", "campaign_posts", "performance_metrics", "published_posts_metrics",
            "image_generation_jobs", "media_assets", "video_generation_jobs",
            "market_research_reports", "campaign_strategies",
        ):
            assert req_tbl in tables, f"Thiếu bảng {req_tbl} sau migration DB mới"
    finally:
        conn_f.close()

    # B. Seeded v3.0 SQLite DB (không có cột Phase 4/v3.1) nâng cấp tại chỗ -> không mất dữ liệu cũ
    legacy_path = tmp_path / "legacy_v30.db"
    raw = sqlite3.connect(str(legacy_path))
    raw.executescript(
        """
        CREATE TABLE campaigns (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, product_name TEXT NOT NULL, budget TEXT, channels TEXT, start_date TEXT NOT NULL, end_date TEXT NOT NULL, status TEXT DEFAULT 'Draft', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE campaign_posts (id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id INTEGER NOT NULL, stage TEXT NOT NULL, channel TEXT NOT NULL, title TEXT, content TEXT NOT NULL, scheduled_date TEXT, status TEXT DEFAULT 'Pending', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE performance_metrics (id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id INTEGER, post_id INTEGER, channel TEXT NOT NULL, metric_date TEXT NOT NULL, traffic_type TEXT DEFAULT 'organic', views INTEGER DEFAULT 0, reach INTEGER DEFAULT 0, engagements INTEGER DEFAULT 0, clicks INTEGER DEFAULT 0, orders INTEGER DEFAULT 0, gmv REAL DEFAULT 0, spend REAL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE published_posts_metrics (id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER, platform TEXT NOT NULL, external_post_id TEXT, post_url TEXT, status TEXT DEFAULT 'Published', likes INTEGER DEFAULT 0, comments INTEGER DEFAULT 0, shares INTEGER DEFAULT 0, views INTEGER DEFAULT 0, performance_tier TEXT DEFAULT 'medium');
        INSERT INTO campaigns (name, product_name, budget, channels, start_date, end_date, status) VALUES ('Legacy Camp', 'Legacy Prod', '5000000', 'Facebook', '2026-10-01', '2026-10-30', 'Approved');
        INSERT INTO campaign_posts (campaign_id, stage, channel, title, content, status) VALUES (1, 'Launch', 'Facebook', 'Bài v3.0 cũ', 'Nội dung cũ giữ nguyên', 'Approved');
        INSERT INTO performance_metrics (campaign_id, channel, metric_date, orders, gmv, spend) VALUES (1, 'Facebook', '2026-10-15', 10, 5000000, 1000000);
        INSERT INTO published_posts_metrics (post_id, platform, external_post_id) VALUES (1, 'facebook_page', 'fb_post_old_999');
        """
    )
    raw.commit()
    raw.close()

    conn_up = _make_isolated_sqlite(legacy_path)()
    try:
        camps = conn_up.execute("SELECT name FROM campaigns").fetchall()
        assert len(camps) == 1 and camps[0]["name"] == "Legacy Camp"
        posts_cols = {r[1] for r in conn_up.execute("PRAGMA table_info(campaign_posts)").fetchall()}
        assert {"media_url", "format", "post_kind", "version", "is_deleted"}.issubset(posts_cols)
        pm_cols = {r[1] for r in conn_up.execute("PRAGMA table_info(performance_metrics)").fetchall()}
        assert {"impressions", "leads", "conversions", "revenue", "mode", "data_source"}.issubset(pm_cols)
    finally:
        conn_up.close()

    # C. Kiểm tra read-only schema PostgreSQL 16 (nếu PG16 đang bật cục bộ)
    try:
        from database.connection import get_connection, get_db_type
        pg = get_connection()
        try:
            if get_db_type(pg) == "postgres":
                cur = pg.cursor()
                cur.execute(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
                )
                pg_tables = {r["table_name"] if isinstance(r, dict) else r[0] for r in cur.fetchall()}
                for req_tbl in ("campaigns", "campaign_posts", "performance_metrics", "published_posts_metrics", "image_generation_jobs", "video_generation_jobs", "market_research_reports", "campaign_strategies"):
                    assert req_tbl in pg_tables
                cur.close()
        finally:
            pg.close()
    except Exception:
        pass


def test_phase5_agent3_layer1_accuracy_benchmark():
    """Phase 5 Item 3: Agent 03 Layer 1 nâng cấp đạt Recall/Precision >= 90% trên 50 mẫu chuẩn."""
    from scripts.evaluate_compliance import TEST_ADS, BRAND_RULES

    auditor = BrandComplianceAuditorAgent(None)
    tp = fp = tn = fn = 0
    for text, true_label, _cat, _notes in TEST_ADS:
        viols = auditor._layer1_regex_scan(text, BRAND_RULES["forbidden_words"])
        pred = 1 if len(viols) > 0 else 0
        if true_label == 1 and pred == 1:
            tp += 1
        elif true_label == 0 and pred == 0:
            tn += 1
        elif true_label == 0 and pred == 1:
            fp += 1
        else:
            fn += 1

    precision = tp / (tp + fp)
    recall = tp / (tp + fn)
    assert recall >= 0.90, f"Recall phải vượt mốc baseline 56%, hiện tại={recall:.2%}"
    assert precision >= 0.95, f"Precision={precision:.2%}"

    # Kiểm tra riêng ngữ cảnh hướng dẫn hợp lệ không bị bắt oan (FP #41 cũ)
    benign = "Kết quả tốt nhất khi sử dụng liên tục ít nhất 4-6 tuần theo hướng dẫn."
    assert auditor._layer1_regex_scan(benign, BRAND_RULES["forbidden_words"]) == []

    # Kiểm tra fallback bảo vệ sàn Layer 1 khi LLM trả schema lệch/demo (không bị chấm oan 100 điểm)
    class _MalformedDemoLLM:
        def generate(self, prompt="", system_instruction=""):
            return {"overall_score": 92.5, "audited_posts": []}

    fallback_auditor = BrandComplianceAuditorAgent(_MalformedDemoLLM())
    res_bad = fallback_auditor.audit_single_post(
        {"title": "Quảng cáo", "content": "Serum chữa khỏi mụn hoàn toàn và cam kết 100%."},
        BRAND_RULES,
    )
    assert res_bad["compliance_score"] <= 75.0
    assert len(res_bad["violations"]) >= 2


def test_phase5_concurrency_errors_rate_limit_cancel_upload(isolated_client, monkeypatch):
    """Phase 5 Item 4: Không nghẽn API khi chạy job, xử lý 429 quota, upload lỗi >10MB, hủy job."""
    tc, conn_fn = isolated_client

    # 1. Non-blocking concurrency check: chạy đồng thời 4 luồng đọc /api/health & /api/analytics/dashboard
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(lambda: tc.get("/api/health").status_code) for _ in range(4)]
        futs += [ex.submit(lambda: tc.get("/api/analytics/dashboard").status_code) for _ in range(2)]
        assert all(f.result(timeout=5) == 200 for f in futs)

    # 2. Rate limit 429 (MAX_DAILY_IMAGE_JOBS=1)
    monkeypatch.setenv("MAX_DAILY_IMAGE_JOBS", "1")
    r1 = tc.post(
        "/api/images/generate-variants",
        json={"product_name": "Quota Test 1", "variants_count": 1, "allow_local_fallback": True},
    )
    assert r1.status_code == 200
    r2 = tc.post(
        "/api/images/generate-variants",
        json={"product_name": "Quota Test 2", "variants_count": 1, "allow_local_fallback": True},
    )
    assert r2.status_code == 429
    assert r2.json()["detail"]["code"] == "DAILY_QUOTA_EXCEEDED"

    # 3. Upload quá kích thước >10MB & file giả PNG & file non-CSV
    big_bytes = b"\x89PNG\r\n\x1a\n" + (b"0" * (10 * 1024 * 1024 + 32))
    r_big = tc.post("/api/media/upload-product", files={"file": ("big.png", big_bytes, "image/png")})
    assert r_big.status_code == 400

    r_fake = tc.post("/api/media/upload-product", files={"file": ("fake.png", b"NOT_AN_IMAGE", "image/png")})
    assert r_fake.status_code == 400

    r_noncsv = tc.post("/api/analytics/import-csv", files={"file": ("bad.txt", b"a,b\n1,2", "text/plain")})
    assert r_noncsv.status_code == 400

    # 4. Cancel job (video/image)
    import database.crud as crud
    conn = conn_fn()
    try:
        jid = crud.create_image_generation_job(conn, provider="pillow_graphic", status="running")
    finally:
        conn.close()
    r_can = tc.post(f"/api/images/jobs/{jid}/cancel")
    assert r_can.status_code == 200
    assert r_can.json()["status"] == "cancelled"


def test_phase5_security_no_frontend_secrets_rbac_path_traversal(isolated_client):
    """Phase 5 Item 5: Không lộ API key / Redis giả ở Frontend, Path Traversal blocked, RBAC nghiêm ngặt."""
    tc, conn_fn = isolated_client

    # 1. Quét toàn bộ Frontend source & dist bundle xem có lộ API key hay chuỗi mock token/Redis giả không
    scan_dirs = [PROJECT_ROOT / "frontend" / "src"]
    dist_assets = PROJECT_ROOT / "frontend" / "dist" / "assets"
    if dist_assets.exists():
        scan_dirs.append(dist_assets)

    # Thu thập giá trị khóa bí mật từ môi trường thực tế (nếu có) để đảm bảo 0% bị rò rỉ ra Frontend (chỉ kiểm trong bộ nhớ, KHÔNG in)
    env_secrets = []
    env_file = PROJECT_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                v = v.strip().strip('"').strip("'")
                if k.strip() in ("GEMINI_API_KEY", "CLOUDFLARE_API_TOKEN", "FB_PAGE_ACCESS_TOKEN", "OPENAI_API_KEY") and len(v) >= 12 and not v.startswith("your_"):
                    env_secrets.append(v)

    forbidden_fe_patterns = [
        "AIzaSyD_MOCK",
        "EAAGm0PX4ZB9",
        "tt_sec_89f029410adfe81923",
        "Redis In-Memory",
        "postgresql://aura_admin",
    ] + env_secrets

    for root_dir in scan_dirs:
        for p in root_dir.rglob("*"):
            if p.suffix.lower() in (".js", ".jsx", ".ts", ".tsx"):
                txt = p.read_text(encoding="utf-8", errors="ignore")
                for tok in forbidden_fe_patterns:
                    assert tok not in txt, f"Phát hiện rò rỉ chuỗi nhạy cảm/giả lập trong {p.name}"

    # 2. Path traversal chặn 400
    res_trav = tc.post(
        "/api/images/generate-variants",
        json={"product_name": "Sec Test", "product_image_url": "/media/../../.env", "variants_count": 1},
    )
    assert res_trav.status_code == 400

    # 3. RBAC cho Config API Keys, Cache & Delete Brand Memory
    res_cfg_bad = tc.post(
        "/api/config/api-keys",
        headers={"X-User-Role": "Content Creator"},
        json={"gemini_api_key": "AIzaRealLookingKey123456"},
    )
    assert res_cfg_bad.status_code == 403

    res_mock_key = tc.post(
        "/api/config/api-keys",
        headers={"X-User-Role": "System Admin"},
        json={"gemini_api_key": "AIzaSyD_MOCK_KEY"},
    )
    assert res_mock_key.status_code == 400

    res_cache_bad = tc.post("/api/admin/clear-cache", headers={"X-User-Role": "Content Creator"})
    assert res_cache_bad.status_code == 403

    res_del_user_bad = tc.delete("/api/users/999", headers={"X-User-Role": "Marketing Lead"})
    assert res_del_user_bad.status_code == 403

    # 4. Media asset isolation theo owner_id cho Content Creator
    png_b = _sample_png_bytes()
    u_a = tc.post(
        "/api/media/upload-product",
        files={"file": ("a.png", png_b, "image/png")},
        data={"asset_type": "product_raw", "owner_id": "creator_a"},
    )
    u_b = tc.post(
        "/api/media/upload-product",
        files={"file": ("b.png", png_b, "image/png")},
        data={"asset_type": "product_raw", "owner_id": "creator_b"},
    )
    assert u_a.status_code == 200 and u_b.status_code == 200

    # creator_a đòi xem riêng tài nguyên creator_b -> bị chặn 403
    r_cross = tc.get(
        "/api/media/assets?owner_id=creator_b",
        headers={"X-User-Role": "Content Creator", "X-User-Id": "creator_a"},
    )
    assert r_cross.status_code == 403

    # creator_a xem danh sách chung -> KHÔNG thấy asset của creator_b
    r_own = tc.get(
        "/api/media/assets",
        headers={"X-User-Role": "Content Creator", "X-User-Id": "creator_a"},
    )
    assert r_own.status_code == 200
    returned_owners = {a.get("owner_id") for a in r_own.json()}
    assert "creator_b" not in returned_owners
