"""
Phase 4 Verification Suite: Analytics & Performance Control (v3.1).
Kiểm tra:
1. DB trống -> Toàn bộ 17 KPIs trả về `available=False` / "Chưa có dữ liệu" (0 số liệu giả),
   AI Insights trả về "Chưa đủ dữ liệu để kết luận".
2. Chia cho 0 / thiếu đầu vào -> An toàn tuyệt đối, không ZeroDivisionError, trả về "Chưa có dữ liệu".
3. Dữ liệu `mode="simulated"` (cả performance_metrics & published_posts_metrics) tách biệt hoàn toàn,
   KHÔNG làm sai lệch KPI thật.
4. Nhập tay (`POST /api/campaigns/{id}/performance`) + Import CSV (`POST /api/analytics/import-csv`) + từ chối CSV lỗi:
   khớp 100% với truy vấn SQL trực tiếp từ DB; hỗ trợ đủ 7 bộ lọc, so sánh, bài tốt/kém nhất,
   trend theo ngày, budget efficiency, bất thường thống kê và AI Insights kèm căn cứ & cỡ mẫu.
5. Frontend static-string audit: đảm bảo không còn các con số tĩnh Phase 4 trong JSX.
"""

import os
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api_server
import database.models as db_models
import services.scheduler as scheduler_mod
from services.analytics_service import (
    CSV_TEMPLATE_CONTENT,
    compute_analytics_dashboard,
    generate_ai_performance_insights,
    parse_metrics_csv,
)
from services.scheduler import publish_post_now, sync_post_metrics_now


def _create_isolated_sqlite(db_path: Path):
    """Khởi tạo DB SQLite cô lập bằng đúng schema production trong database/models.py."""
    orig_get_conn = db_models.get_connection

    def _connect():
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    db_models.get_connection = _connect
    try:
        db_models.init_database()
    finally:
        db_models.get_connection = orig_get_conn
    return _connect


def test_empty_db_returns_no_data_no_fake_numbers(tmp_path):
    """Tiêu chí nghiệm thu 1: DB trống -> 100% 'Chưa có dữ liệu', không số liệu giả."""
    connect = _create_isolated_sqlite(tmp_path / "empty.db")
    conn = connect()
    try:
        dash = compute_analytics_dashboard(conn)
        assert dash["is_empty"] is True
        assert dash["has_real_metrics"] is False
        assert dash["real_rows_count"] == 0
        assert len(dash["kpis"]) == 17

        expected_keys = {
            "total_campaigns", "active_campaigns", "total_posts", "published_posts",
            "reach", "impressions", "engagement", "engagement_rate",
            "clicks", "ctr", "leads", "conversions", "conversion_rate",
            "spend", "revenue", "cpa", "roas",
        }
        assert set(dash["kpis"].keys()) == expected_keys
        for k, meta in dash["kpis"].items():
            assert meta["available"] is False, f"KPI {k} không được available khi DB trống"
            assert meta["value"] is None
            assert meta["formatted"] == "Chưa có dữ liệu"

        insights = generate_ai_performance_insights(dash)
        assert insights["sufficient_data"] is False
        assert insights["status"] == "insufficient_data"
        assert "chưa đủ dữ liệu để kết luận" in insights["message"].lower()
        assert insights["insights"] == []
    finally:
        conn.close()


def test_zero_division_and_missing_inputs(tmp_path):
    """Mọi KPI tỷ lệ (ER, CTR, CVR, CPA, ROAS) phải an toàn khi mẫu số = 0 hoặc thiếu dữ liệu."""
    connect = _create_isolated_sqlite(tmp_path / "zero_div.db")
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO campaigns (name, product_name, budget, channels, start_date, end_date, status)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("Test Zero Div", "Zero Product", "0", '["Facebook"]', "2026-11-01", "2026-11-30", "In-Progress"),
        )
        cid = cur.lastrowid
        cur.execute(
            """INSERT INTO performance_metrics
               (campaign_id, channel, metric_date, traffic_type, views, impressions, reach,
                engagements, clicks, leads, orders, conversions, gmv, revenue, spend, data_source, mode)
               VALUES (?, ?, ?, ?, 0, 0, 0, 50, 0, 0, 0, 0, 0, 0, 0, 'manual_input', 'manual')""",
            (cid, "Facebook", "2026-11-20", "organic"),
        )
        conn.commit()

        dash = compute_analytics_dashboard(conn)
        kpis = dash["kpis"]
        assert kpis["engagement"]["value"] == 50
        # Tất cả chỉ số có mẫu số = 0 phải trả về unavailable / Chưa có dữ liệu
        for rate_key in ("engagement_rate", "ctr", "conversion_rate", "cpa", "roas", "spend", "revenue"):
            assert kpis[rate_key]["available"] is False, f"{rate_key} phải unavailable khi mẫu số = 0"
            assert kpis[rate_key]["value"] is None
            assert kpis[rate_key]["formatted"] == "Chưa có dữ liệu"
    finally:
        conn.close()


def test_csv_parser_and_validation():
    """CSV có cấu trúc hợp lệ parse chuẩn; dữ liệu âm/sai ngày/thiếu cột bị từ chối rõ ràng."""
    valid_rows, errors = parse_metrics_csv(CSV_TEMPLATE_CONTENT.encode("utf-8"), source_label="csv_import")
    assert errors == []
    assert len(valid_rows) == 2
    assert valid_rows[0]["spend"] == 8500000.0
    assert valid_rows[0]["revenue"] == 32200000.0
    assert valid_rows[0]["data_source"] == "csv_import"
    assert valid_rows[0]["mode"] == "csv"

    bad_csv = (
        "campaign_id,channel,metric_date,spend,revenue\n"
        "1,Facebook,2026-11-20,-500,1000\n"
        "1,TikTok,2026-99-99,100,200\n"
    ).encode("utf-8")
    valid_bad, bad_errors = parse_metrics_csv(bad_csv)
    assert valid_bad == []
    assert len(bad_errors) == 2

    missing_hdr = "impressions,spend\n100,500\n".encode("utf-8")
    v_missing, err_missing = parse_metrics_csv(missing_hdr)
    assert v_missing == []
    assert len(err_missing) == 1


def test_simulated_data_excluded_from_real_totals(tmp_path, monkeypatch):
    """Tiêu chí nghiệm thu 2: Dữ liệu `mode='simulated'` KHÔNG làm sai lệch KPI thật."""
    connect = _create_isolated_sqlite(tmp_path / "sim_iso.db")
    monkeypatch.setattr(scheduler_mod, "get_connection", connect)
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO campaigns (name, product_name, budget, channels, start_date, end_date, status)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("Real Camp", "Real Serum", "10000000 VND", '["Facebook"]', "2026-11-01", "2026-11-30", "In-Progress"),
        )
        cid = cur.lastrowid
        cur.execute(
            """INSERT INTO campaign_posts (campaign_id, stage, channel, title, content, scheduled_date, status)
               VALUES (?, 'Launch', 'Facebook Page', 'Bài Thật #1', 'Nội dung thật', '2026-11-20', 'Approved')""",
            (cid,),
        )
        pid = cur.lastrowid

        # 1 dòng THẬT
        cur.execute(
            """INSERT INTO performance_metrics
               (campaign_id, post_id, channel, metric_date, traffic_type,
                views, impressions, reach, engagements, clicks, leads, orders, conversions,
                gmv, revenue, spend, content_type, data_source, mode)
               VALUES (?, ?, 'Facebook', '2026-11-20', 'paid',
                       5000, 10000, 8000, 500, 200, 25, 20, 20,
                       8000000, 8000000, 2000000, 'carousel', 'manual_input', 'manual')""",
            (cid, pid),
        )
        # 1 dòng MÔ PHỎNG trong performance_metrics (số cực lớn để phát hiện ngay nếu bị cộng nhầm)
        cur.execute(
            """INSERT INTO performance_metrics
               (campaign_id, channel, metric_date, traffic_type,
                views, impressions, reach, engagements, clicks, leads, orders, conversions,
                gmv, revenue, spend, data_source, mode)
               VALUES (?, 'Facebook', '2026-11-21', 'paid',
                       500000, 900000, 700000, 99999, 10000, 500, 200, 200,
                       999000000, 999000000, 99000000, 'simulated', 'simulated')""",
            (cid,),
        )
        conn.commit()
    finally:
        conn.close()

    # Publish & Sync ở chế độ simulated (chưa gắn token MXH thật)
    pub_res = publish_post_now(pid)
    assert pub_res["mode"] == "simulated"
    assert pub_res["simulated"] is True

    sync_res = sync_post_metrics_now(pid)
    assert sync_res["mode"] == "simulated"
    assert sync_res["simulated"] is True

    conn2 = connect()
    try:
        dash = compute_analytics_dashboard(conn2)
        kpis = dash["kpis"]
        assert dash["pm_rows_count"] == 1
        assert dash["ppm_real_rows_count"] == 0
        assert kpis["spend"]["value"] == 2000000.0
        assert kpis["revenue"]["value"] == 8000000.0
        assert kpis["roas"]["value"] == 4.0
        assert kpis["engagement"]["value"] == 500
        assert kpis["impressions"]["value"] == 10000

        # Dữ liệu simulated phải nằm gọn trong simulated_summary
        sim = dash["simulated_summary"]
        assert sim["rows_count"] >= 2
        assert sim["views"] >= 500000
    finally:
        conn2.close()


def test_api_real_data_csv_import_sql_parity_and_filters(tmp_path, monkeypatch):
    """
    Kiểm thử API End-to-End (isolated SQLite DB):
    - Nhập tay (/performance) + Import CSV (/import-csv) + Từ chối CSV lỗi (HTTP 400).
    - Khớp 100% giữa API `/api/analytics/dashboard` và truy vấn SQL trực tiếp.
    - Xác minh 7 bộ lọc, bảng so sánh, xếp hạng bài viết, bất thường thống kê & AI Insights.
    """
    connect = _create_isolated_sqlite(tmp_path / "api_parity.db")
    monkeypatch.setattr(api_server, "get_connection", connect)
    monkeypatch.setattr(scheduler_mod, "get_connection", connect)
    monkeypatch.setattr(api_server, "seed_pureglow_if_needed", lambda: None)
    monkeypatch.setenv("TESTING", "1")

    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO campaigns (name, product_name, target_audience, budget, channels, start_date, end_date, status)
               VALUES ('BrandA Tết 2026', 'Serum Vitamin C', 'Gen Z', '50000000 VND', '["TikTok","Facebook"]', '2026-11-01', '2026-11-30', 'In-Progress')"""
        )
        c1 = cur.lastrowid
        cur.execute(
            """INSERT INTO campaigns (name, product_name, target_audience, budget, channels, start_date, end_date, status)
               VALUES ('BrandB Đông 2026', 'Kem Dưỡng Ẩm B5', 'Office', '30000000 VND', '["Facebook"]', '2026-11-01', '2026-11-30', 'Approved')"""
        )
        c2 = cur.lastrowid

        cur.execute(
            """INSERT INTO campaign_posts (campaign_id, stage, channel, title, content, scheduled_date, status)
               VALUES (?, 'Launch', 'TikTok Reels', 'Video Review Serum', 'Content A', '2026-11-18', 'Published')""",
            (c1,),
        )
        p1 = cur.lastrowid
        cur.execute(
            """INSERT INTO campaign_posts (campaign_id, stage, channel, title, content, scheduled_date, status)
               VALUES (?, 'CTA', 'Facebook Page', 'Album Ảnh Serum', 'Content B', '2026-11-19', 'Approved')""",
            (c1,),
        )
        p2 = cur.lastrowid
        conn.commit()
    finally:
        conn.close()

    with TestClient(api_server.app) as tc:
        # 1. CSV template download
        tpl_res = tc.get("/api/analytics/csv-template")
        assert tpl_res.status_code == 200
        assert "campaign_id,channel,metric_date" in tpl_res.text

        # 2. Nhập tay qua POST /api/campaigns/{id}/performance
        m_res = tc.post(
            f"/api/campaigns/{c1}/performance",
            json={
                "channel": "TikTok",
                "metric_date": "2026-11-18",
                "traffic_type": "paid",
                "post_id": p1,
                "content_type": "video_short",
                "brand_name": "BrandA",
                "product_name": "Serum Vitamin C",
                "impressions": 50000,
                "reach": 40000,
                "views": 45000,
                "engagements": 3500,
                "clicks": 1000,
                "leads": 80,
                "conversions": 40,
                "spend": 2000000,
                "revenue": 10000000,
                "data_source": "manual_input",
                "mode": "manual",
            },
        )
        assert m_res.status_code == 200
        assert m_res.json()["mode"] == "manual"

        # 3. Nhập CSV có cấu trúc qua POST /api/analytics/import-csv (kèm ngày bất thường spend_spike & zero_conv)
        csv_body = (
            "campaign_id,post_id,channel,metric_date,traffic_type,content_type,brand_name,product_name,impressions,reach,views,engagements,clicks,leads,conversions,spend,revenue\n"
            f"{c1},{p2},Facebook,2026-11-19,paid,carousel,BrandA,Serum Vitamin C,30000,25000,15000,1500,600,40,20,1500000,6000000\n"
            f"{c2},,Facebook,2026-11-20,paid,image,BrandB,Kem Dưỡng Ẩm B5,40000,32000,20000,800,400,20,0,9000000,0\n"
        ).encode("utf-8")
        imp_res = tc.post(
            "/api/analytics/import-csv",
            files={"file": ("metrics.csv", csv_body, "text/csv")},
            data={"source_label": "csv_import"},
        )
        assert imp_res.status_code == 200
        assert imp_res.json()["inserted_rows"] == 2

        # 4. CSV lỗi âm -> phải bị HTTP 400
        bad_res = tc.post(
            "/api/analytics/import-csv",
            files={"file": ("bad.csv", b"channel,metric_date,spend\nFacebook,2026-11-20,-100\n", "text/csv")},
        )
        assert bad_res.status_code == 400

        # 5. So sánh 1-1 API Dashboard với câu SQL trực tiếp
        dash_res = tc.get("/api/analytics/dashboard")
        assert dash_res.status_code == 200
        dash = dash_res.json()

        conn_chk = connect()
        try:
            row = conn_chk.execute(
                """SELECT
                       COUNT(*) AS cnt,
                       COALESCE(SUM(impressions), 0) AS impr,
                       COALESCE(SUM(reach), 0) AS reach,
                       COALESCE(SUM(engagements), 0) AS eng,
                       COALESCE(SUM(clicks), 0) AS clicks,
                       COALESCE(SUM(leads), 0) AS leads,
                       COALESCE(SUM(conversions), 0) AS conv,
                       COALESCE(SUM(spend), 0) AS spend,
                       COALESCE(SUM(revenue), 0) AS rev
                   FROM performance_metrics
                   WHERE COALESCE(mode, 'manual') != 'simulated'"""
            ).fetchone()
        finally:
            conn_chk.close()

        kpis = dash["kpis"]
        assert dash["pm_rows_count"] == row["cnt"] == 3
        assert kpis["impressions"]["value"] == row["impr"] == 120000
        assert kpis["reach"]["value"] == row["reach"] == 97000
        assert kpis["engagement"]["value"] == row["eng"] == 5800
        assert kpis["clicks"]["value"] == row["clicks"] == 2000
        assert kpis["leads"]["value"] == row["leads"] == 140
        assert kpis["conversions"]["value"] == row["conv"] == 60
        assert kpis["spend"]["value"] == row["spend"] == 12500000.0
        assert kpis["revenue"]["value"] == row["rev"] == 16000000.0
        assert kpis["roas"]["value"] == round(row["rev"] / row["spend"], 2)  # 1.28
        assert kpis["cpa"]["value"] == round(row["spend"] / row["conv"], 0)
        assert kpis["ctr"]["value"] == round(row["clicks"] / row["impr"] * 100, 2)
        assert kpis["conversion_rate"]["value"] == round(row["conv"] / row["clicks"] * 100, 2)

        # Kiểm tra comparisons, best/worst, trend, budget, anomalies
        assert len(dash["comparisons"]["by_campaign"]) == 2
        assert len(dash["comparisons"]["by_platform"]) == 2
        assert len(dash["comparisons"]["by_content_type"]) == 3
        assert dash["best_worst_posts"]["sufficient_data"] is True
        assert dash["best_worst_posts"]["best"][0]["post_id"] == p1
        assert len(dash["trend_series"]) == 3
        assert len(dash["budget_efficiency"]) == 2
        assert len(dash["anomalies"]) >= 1

        # 6. Kiểm tra đủ 7 bộ lọc
        assert tc.get(f"/api/analytics/dashboard?date_from=2026-11-19&date_to=2026-11-19").json()["pm_rows_count"] == 1
        assert tc.get(f"/api/analytics/dashboard?campaign_id={c1}").json()["kpis"]["spend"]["value"] == 3500000.0
        assert tc.get("/api/analytics/dashboard?brand=BrandB").json()["kpis"]["spend"]["value"] == 9000000.0
        assert tc.get("/api/analytics/dashboard?product=Serum").json()["pm_rows_count"] == 2
        assert tc.get("/api/analytics/dashboard?platform=TikTok").json()["kpis"]["revenue"]["value"] == 10000000.0
        assert tc.get("/api/analytics/dashboard?content_type=carousel").json()["kpis"]["spend"]["value"] == 1500000.0
        assert tc.get("/api/analytics/dashboard?post_status=Published").json()["pm_rows_count"] == 1

        # 7. AI Performance Insights: đủ cỡ mẫu (n=3) vs thiếu cỡ mẫu (n=1)
        ai_ok = tc.post("/api/analytics/ai-insights", json={}).json()
        assert ai_ok["sufficient_data"] is True
        assert ai_ok["sample_size"] == 3
        assert len(ai_ok["insights"]) >= 2
        for item in ai_ok["insights"]:
            assert item["metric_basis"]
            assert item["sample_size"]

        ai_low = tc.post("/api/analytics/ai-insights", json={"platform": "TikTok"}).json()
        assert ai_low["sufficient_data"] is False
        assert "chưa đủ dữ liệu để kết luận" in ai_low["message"].lower()

        # 8. Published metrics mode + exclude_simulated query
        pub = publish_post_now(p1)
        assert pub["mode"] == "simulated"
        all_pm = tc.get("/api/published-metrics").json()
        assert len(all_pm) >= 1
        assert all_pm[0]["mode"] == "simulated"
        assert all_pm[0]["is_simulated"] is True
        real_only_pm = tc.get("/api/published-metrics?exclude_simulated=true").json()
        assert real_only_pm == []


def test_frontend_has_no_phase4_static_placeholders():
    """Tiêu chí nghiệm thu 3: Text search xác nhận các trang Frontend không còn chuỗi số liệu tĩnh Phase 4."""
    root = Path(__file__).resolve().parent.parent / "frontend" / "src" / "pages"
    target_files = [
        "PerformanceControl.jsx",
        "CalendarReview.jsx",
        "StudioCanvas.jsx",
        "Campaigns.jsx",
        "AdminPortal.jsx",
    ]
    forbidden_tokens = [
        "423K",
        "48.2K",
        "3.2x",
        "135M",
        "Tháng 10, 2026",
        "48 BÀI",
        "Approved (39)",
        "Pending Review (9)",
        "2.4k",
        "Draft #12",
        "Hà Linh Beauty",
        "PureGlow",
        "99.98%",
        "4.82M",
        "142.80",
        "24 Seats",
        "Latency: 22ms",
        "Auto-saved 14:28",
        "Hook Retention: 88%",
        "14 từ cấm",
        "cam kết 100% phục hồi",
    ]
    for fname in target_files:
        content = (root / fname).read_text(encoding="utf-8")
        for token in forbidden_tokens:
            assert token not in content, f"Phát hiện chuỗi tĩnh '{token}' còn sót trong {fname}"
