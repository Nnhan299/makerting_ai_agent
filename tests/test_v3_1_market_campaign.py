"""
AuraAI v3.1 — Phase 3 Automated Test Suite
Kiểm thử toàn diện Phase 3A (Market Analysis 16 mục có nguồn), Phase 3B (Campaign Builder 9 bước + AI Plan + Orchestrator),
Phase 3C (Brand Memory Search & RBAC Delete), Migration SQLite/PG, và test LIVE Web Grounding tùy chọn (`RUN_LIVE_PROVIDER_TESTS=1`).
"""

import io
import os
import sqlite3
import tempfile
import pytest

os.environ["TESTING"] = "1"
os.environ.setdefault("GEMINI_API_KEY", "")

from fastapi.testclient import TestClient
import api_server
from database.models import (
    SQLITE_CAMPAIGNS_TABLE,
    SQLITE_MARKET_REPORTS_TABLE,
    SQLITE_CAMPAIGN_STRATEGIES_TABLE,
    SQLITE_BRAND_MEMORY_TABLE,
)
from database import crud
from services.research_collector import is_safe_public_url
from agents.market_intelligence import REPORT_16_SECTIONS, _sanitize_claims_against_sources


@pytest.fixture(scope="module")
def client():
    with TestClient(api_server.app) as c:
        yield c


def _sample_market_input(with_competitors: bool = False):
    return {
        "business": {
            "name": "PureGlow Vietnam",
            "brand_name": "PureGlow",
            "industry": "Mỹ phẩm & Skincare",
            "size": "SME",
            "website": "",
            "social_channels": ["TikTok", "Facebook", "Instagram"],
            "region": "Việt Nam",
            "target_market": "TP.HCM & Hà Nội",
        },
        "product": {
            "name": "Kem Chống Nắng Sữa PureGlow SPF50+",
            "category": "Kem chống nắng",
            "ingredients_or_specs": "SPF50+ PA++++, Niacinamide 2%, màng lọc Tinosorb S, không cồn khô",
            "benefits": "Hỗ trợ bảo vệ da trước tia UVA/UVB, thấm nhanh khô thoáng",
            "price": "320.000đ / 50ml",
            "usp": "Kết cấu sữa siêu nhẹ không nâng tông bệt trắng",
            "pros": "Thấm nhanh, hợp khí hậu nóng ẩm",
            "cons": "Thương hiệu nội địa mới, độ nhận diện chưa lớn",
        },
        "audience": {
            "age_range": "20 - 32 tuổi",
            "gender": "Chủ yếu nữ & nam văn phòng",
            "income": "10 - 25 triệu/tháng",
            "pain_points": "Sợ bết rít, bóng dầu và vón cục khi trang điểm",
            "personas": [
                {
                    "id": "p1",
                    "name": "Minh Anh (Nhân viên văn phòng da dầu)",
                    "age_range": "23 - 28",
                    "needs": "Kem chống nắng ráo mịn dưới lớp makeup",
                    "pain_points": "Trưa đổ dầu và xuống tông nhanh",
                    "preferred_channels": "TikTok, Instagram",
                },
                {
                    "id": "p2",
                    "name": "Gia Huy (Sinh viên hay di chuyển ngoài trời)",
                    "age_range": "19 - 23",
                    "needs": "Chống nắng dễ dùng, không để lại vệt trắng",
                    "pain_points": "Ngại bôi lại vì dính rít",
                    "preferred_channels": "TikTok, Facebook",
                },
            ],
        },
        "competitors": (
            [
                {
                    "name": "Thương hiệu A",
                    "competing_product": "Sữa chống nắng A 50ml",
                    "price": "420.000đ",
                    "positioning": "Nhập khẩu tầm trung-cao",
                    "strengths": "Độ phủ siêu thị & nhà thuốc lớn",
                    "weaknesses": "Chứa cồn dễ làm khô da nhạy cảm",
                }
            ]
            if with_competitors
            else []
        ),
        "market": {
            "scope": "Việt Nam",
            "timeframe": "2026",
            "trends": "Người tiêu dùng ưu tiên bảng thành phần minh bạch và kết cấu mỏng nhẹ",
            "opportunities": "Nhu cầu chống nắng hằng ngày tăng cao tại đô thị lớn",
            "risks": "Cạnh tranh mạnh từ sản phẩm ngoại nhập",
            "reference_urls": [],
        },
        "analysis_goals": ["Nghiên cứu thị trường mới", "Tìm USP", "Content Gap"],
        "uploaded_docs": [],
    }


def _sample_builder_payload(budget_alloc=None, mix_pct=None, name="Chiến dịch KCN PureGlow Hè 2026"):
    return {
        "basic": {
            "name": name,
            "code": "CAM-2026-SUN99",
            "brand_name": "PureGlow",
            "product_name": "Kem Chống Nắng Sữa PureGlow SPF50+",
            "description": "Chiến dịch ra mắt sản phẩm chống nắng mùa hè 2026",
            "start_date": "2026-06-01",
            "end_date": "2026-06-30",
            "owner": "Nguyễn Hoàng Nhân",
            "status": "Draft",
        },
        "objectives": [
            {"type": "Awareness", "kpi_metric": "Reach", "kpi_target": 200000, "unit": "lượt"},
            {"type": "Sales", "kpi_metric": "Orders", "kpi_target": 500, "unit": "đơn"},
        ],
        "budget": {
            "total_amount": 120000000,
            "currency": "VND",
            "allocation_pct": budget_alloc or {
                "ads": 45,
                "content_production": 20,
                "kol_koc": 20,
                "promotion": 10,
                "contingency": 5,
            },
            "target_roas": "3.0x",
        },
        "audience": {
            "summary": "Nhân viên văn phòng & sinh viên 19-32 tuổi da dầu nhạy cảm",
            "selected_personas": [
                {"name": "Minh Anh", "age_range": "23 - 28", "needs": "Ráo mịn không bóng dầu"}
            ],
        },
        "channels": [
            {"channel": "TikTok", "objective": "Reach", "content_types": "Video ngắn 30s", "frequency": "4 video/tuần", "kpi": "120k views"},
            {"channel": "Facebook", "objective": "Sales", "content_types": "Carousel, Bài phân tích", "frequency": "3 bài/tuần", "kpi": "300 đơn"},
        ],
        "content_strategy": {
            "mix_pct": mix_pct or {
                "educational": 20, "promotional": 20, "entertainment": 10,
                "storytelling": 10, "ugc": 15, "review": 10,
                "demo": 10, "social_proof": 3, "community": 2,
            }
        },
        "creative": {
            "key_message": "Kết cấu sữa mỏng nhẹ bảo vệ da suốt ngày dài nắng nóng",
            "big_idea": "Nhẹ như không, vững trước nắng",
            "slogan": "PureGlow — Dịu nhẹ mỗi sáng",
            "tone_of_voice": "Chuyên gia & Thân thiện",
            "content_pillars": [
                "Giải mã bảng thành phần chống nắng lành tính",
                "Thử nghiệm độ thấm ráo không bóng dầu",
            ],
            "cta": "Khám phá ngay hôm nay",
            "brand_rule_id": 1,
        },
        "kol_partners": [
            {
                "name": "Reviewer Minh Thư",
                "type": "KOC",
                "platform": "TikTok",
                "followers": "85000",
                "engagement_rate": "5.2%",
                "cost": "4500000",
                "deliverable": "1 video review 45s",
                "kpi": "30000 views",
            }
        ],
        "compliance": {
            "forbidden_words": "trị dứt điểm, cam kết 100%, thần dược",
            "allowed_claims": "Hỗ trợ bảo vệ da trước tia UVA/UVB",
            "claims_needing_proof": "SPF50+ PA++++ theo phiếu kiểm nghiệm",
            "industry_regulations": "Luật Quảng cáo Việt Nam",
        },
    }


# =====================================================================
# 1. PHASE 3A TESTS: 16 SECTIONS, ANTI-HALLUCINATION, DRAFT, UPLOAD, SSRF
# =====================================================================

class TestPhase3AMarketAnalysis:
    def test_16_sections_labels_and_no_fabricated_competitors_when_empty(self, client):
        inp = _sample_market_input(with_competitors=False)
        res = client.post(
            "/api/market-reports/analyze",
            json={
                "title": "Test Report 16 Mục Không Đối Thủ",
                "input_payload": inp,
                "enable_web_search": False,
            },
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["success"] is True
        rec = body["report_record"]
        rep = rec["report"]

        # Đủ đúng 16 mục bắt buộc
        expected_keys = [k for k, _ in REPORT_16_SECTIONS]
        assert len(expected_keys) == 16
        for k in expected_keys:
            assert k in rep["sections"], f"Thiếu mục báo cáo: {k}"
            sec = rep["sections"][k]
            assert isinstance(sec.get("items"), list) and len(sec["items"]) >= 1
            for item in sec["items"]:
                assert item["evidence_type"] in {"sourced_data", "user_input", "ai_insight", "hypothesis"}
                assert item["confidence"] in {"high", "medium", "low"}

        # Khi bỏ trống đối thủ -> KHÔNG bịa số liệu đối thủ
        comp_sec = rep["sections"]["competitor_benchmark"]
        assert comp_sec["status"] == "insufficient_data"
        assert comp_sec["competitors"] == []
        assert any("đối thủ" in m.lower() for m in rep["missing_information"])

        # Giữ tương thích ngược JSON v3 cũ
        for v3_key in ("product_specs", "competitor_gaps", "recommended_angles"):
            assert v3_key in rep and rep[v3_key]

    def test_market_draft_save_and_reload_persists_all_fields(self, client):
        inp = _sample_market_input(with_competitors=True)
        res_save = client.post(
            "/api/market-reports/draft",
            json={"title": "Nháp kiểm thử lưu và nạp lại", "input_payload": inp},
        )
        assert res_save.status_code == 200, res_save.text
        rid = res_save.json()["report_id"]

        res_get = client.get(f"/api/market-reports/{rid}")
        assert res_get.status_code == 200
        loaded = res_get.json()
        assert loaded["status"] == "draft"
        assert loaded["input_payload"]["product"]["name"] == inp["product"]["name"]
        assert len(loaded["input_payload"]["audience"]["personas"]) == 2
        assert len(loaded["input_payload"]["competitors"]) == 1

    def test_upload_doc_csv_extraction_and_security_guards(self, client):
        csv_bytes = "San pham,Gia,Thanh phan\nKCN PureGlow,320000,Niacinamide 2% + SPF50+\n".encode("utf-8")
        res = client.post(
            "/api/market-reports/upload-doc",
            files={"file": ("bang_gia.csv", io.BytesIO(csv_bytes), "text/csv")},
        )
        assert res.status_code == 200, res.text
        doc = res.json()["document"]
        assert doc["ok"] is True
        assert "Niacinamide 2%" in doc["text"]

        # Từ chối định dạng nguy hiểm (.exe)
        res_bad = client.post(
            "/api/market-reports/upload-doc",
            files={"file": ("malware.exe", io.BytesIO(b"MZ123"), "application/octet-stream")},
        )
        assert res_bad.status_code == 400

        # Chống SSRF: chặn localhost & metadata IP
        for bad_url in ("http://127.0.0.1:8000/api/health", "http://localhost/admin", "http://169.254.169.254/latest", "file:///etc/passwd"):
            ok, _ = is_safe_public_url(bad_url)
            assert ok is False, f"Phải chặn URL nội bộ/nguy hiểm: {bad_url}"

        # Hậu kiểm lọc URL bịa của LLM
        sanitized = _sanitize_claims_against_sources(
            [{"statement": "Test claim", "evidence_type": "sourced_data", "confidence": "high", "source_urls": ["https://fake-hallucinated.example/123"]}],
            valid_urls={"https://real-source.example/ok"},
        )
        assert sanitized[0]["source_urls"] == []
        assert sanitized[0]["evidence_type"] == "ai_insight"

    def test_providers_status_endpoint(self, client):
        res = client.get("/api/market-reports/providers")
        assert res.status_code == 200
        data = res.json()
        assert data["robots_txt_enforced"] is True
        assert data["ssrf_protection"] is True
        ids = {p["id"] for p in data["providers"]}
        assert {"gemini_google_search", "google_news_rss", "wikipedia_api"}.issubset(ids)


# =====================================================================
# 2. PHASE 3B TESTS: CAMPAIGN BUILDER, BUDGET 100%, AI PLAN, ORCHESTRATOR
# =====================================================================

class TestPhase3BCampaignBuilderAndOrchestrator:
    def test_budget_wrong_percentage_sum_is_blocked(self, client):
        bad_payload = _sample_builder_payload(
            budget_alloc={"ads": 50, "content_production": 20, "kol_koc": 10, "promotion": 5, "contingency": 0}  # 85% != 100%
        )
        res = client.post(
            "/api/campaigns/builder/create",
            json={"is_draft": False, "builder_payload": bad_payload},
        )
        assert res.status_code == 400
        detail = res.json()["detail"]
        assert detail["code"] == "CAMPAIGN_VALIDATION_FAILED"
        assert "100%" in detail["message"]

    def test_content_mix_wrong_percentage_sum_is_blocked(self, client):
        bad_mix_payload = _sample_builder_payload(
            mix_pct={"educational": 50, "promotional": 30}  # 80% != 100%
        )
        res = client.post(
            "/api/campaigns/builder/create",
            json={"is_draft": False, "builder_payload": bad_mix_payload},
        )
        assert res.status_code == 400
        assert "100%" in res.json()["detail"]["message"]

    def test_draft_plan_confirm_and_orchestrator_end_to_end(self, client):
        # 1. Tạo chiến dịch từ Campaign Builder + lưu nháp
        valid_bp = _sample_builder_payload()
        r_create = client.post(
            "/api/campaigns/builder/create",
            json={"is_draft": True, "builder_payload": valid_bp},
        )
        assert r_create.status_code == 200, r_create.text
        camp_id = r_create.json()["campaign_id"]

        # 2. Thoát ra quay lại -> vẫn còn nguyên dữ liệu nháp
        r_get = client.get(f"/api/campaigns/{camp_id}/strategy")
        assert r_get.status_code == 200
        assert r_get.json()["exists"] is True
        assert r_get.json()["strategy"]["builder_payload"]["basic"]["name"] == valid_bp["basic"]["name"]

        # 3. Sinh AI Campaign Plan (kiểm tra nhãn ước tính & lý do)
        r_plan = client.post(
            f"/api/campaigns/{camp_id}/strategy/plan",
            json={"builder_payload": valid_bp, "brand_rule_id": 1},
        )
        assert r_plan.status_code == 200, r_plan.text
        plan = r_plan.json()["ai_plan"]
        assert plan["is_estimate"] is True
        assert "ƯỚC TÍNH" in plan["disclaimer"].upper()
        assert plan["overall_strategy"]["reason"]
        assert all(p.get("reason") for p in plan["phases"])
        assert all(cp.get("reason") for cp in plan["content_pillars"])
        assert "compliance_review" in plan

        # 4. Người dùng xác nhận kế hoạch
        plan["overall_strategy"]["summary"] = "Kế hoạch đã được Marketing Lead chỉnh sửa và phê duyệt."
        r_confirm = client.post(
            f"/api/campaigns/{camp_id}/strategy/confirm",
            json={"builder_payload": valid_bp, "confirmed_plan": plan, "confirmed_by": "Marketing Lead"},
        )
        assert r_confirm.status_code == 200, r_confirm.text
        assert r_confirm.json()["status"] == "confirmed"

        # 5. Chạy Orchestrator theo kế hoạch đã xác nhận -> Brand Auditor chạy bình thường
        r_run = client.post(
            f"/api/campaigns/{camp_id}/run-pipeline",
            json={"brand_rule_id": 1, "num_posts": 3, "run_async": False},
        )
        assert r_run.status_code == 200, r_run.text
        run_data = r_run.json()
        assert run_data["success"] is True
        assert run_data["posts_count"] >= 1
        assert 0 <= run_data["overall_score"] <= 100

    def test_legacy_campaign_without_strategy_still_opens_and_runs(self, client):
        # Tạo chiến dịch bằng form API v3 cũ (không có campaign_strategies)
        r_old = client.post(
            "/api/campaigns",
            json={
                "name": "Legacy v3 Campaign",
                "product_name": "Serum PureGlow Legacy",
                "target_audience": "Gen Z",
                "budget": "$5,000 USD",
                "channels": "Facebook, TikTok",
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
            },
        )
        assert r_old.status_code == 200, r_old.text
        old_id = r_old.json()["id"]

        r_strat = client.get(f"/api/campaigns/{old_id}/strategy")
        assert r_strat.status_code == 200
        assert r_strat.json()["exists"] is False

        r_run = client.post(
            f"/api/campaigns/{old_id}/run-pipeline",
            json={"brand_rule_id": 1, "num_posts": 2, "run_async": False},
        )
        assert r_run.status_code == 200, r_run.text
        assert r_run.json()["success"] is True


# =====================================================================
# 3. PHASE 3C TESTS: BRAND MEMORY SEARCH & RBAC DELETE + SQLITE MIGRATION
# =====================================================================

class TestPhase3CBrandMemoryAndMigration:
    def test_brand_memory_search_and_role_gated_delete(self, client):
        # Chèn 1 bản ghi mẫu trực tiếp để test search & delete
        from database.connection import get_connection, get_db_type
        conn = get_connection()
        is_pg = get_db_type(conn) == "postgres"
        ph = "%s" if is_pg else "?"
        cur = conn.cursor()
        try:
            if is_pg:
                cur.execute(
                    "INSERT INTO brand_memory_embeddings (brand_id, memory_type, channel, original_text, improved_text, feedback_note, performance_score) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    ("default", "human_edit", "TikTok", "Orig text", "Phase3C Unique Memory Pattern 7788", "Giữ giọng tự nhiên", 94.0),
                )
                row = cur.fetchone()
                mem_id = int(row["id"] if isinstance(row, dict) else row[0])
            else:
                cur.execute(
                    "INSERT INTO brand_memory_embeddings (brand_id, memory_type, channel, original_text, improved_text, feedback_note, performance_score) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ("default", "human_edit", "TikTok", "Orig text", "Phase3C Unique Memory Pattern 7788", "Giữ giọng tự nhiên", 94.0),
                )
                mem_id = int(cur.lastrowid)
            conn.commit()
        finally:
            cur.close()
            conn.close()

        # Tìm kiếm theo từ khóa
        r_search = client.get("/api/brand-memory", params={"q": "Unique Memory Pattern 7788", "memory_type": "human_edit", "channel": "TikTok"})
        assert r_search.status_code == 200
        hits = r_search.json()
        assert any(h["id"] == mem_id for h in hits)

        # Quyền Content Creator bị chặn HTTP 403
        r_forbid = client.delete(f"/api/brand-memory/{mem_id}", headers={"X-User-Role": "Content Creator"})
        assert r_forbid.status_code == 403

        # Quyền Marketing Lead xóa thành công
        r_del = client.delete(f"/api/brand-memory/{mem_id}", headers={"X-User-Role": "Marketing Lead"})
        assert r_del.status_code == 200
        assert r_del.json()["deleted_id"] == mem_id

    def test_sqlite_migration_and_crud_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "phase3_test.db")
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            cur.execute(SQLITE_CAMPAIGNS_TABLE)
            cur.execute(SQLITE_MARKET_REPORTS_TABLE)
            cur.execute(SQLITE_CAMPAIGN_STRATEGIES_TABLE)
            cur.execute(SQLITE_BRAND_MEMORY_TABLE)
            conn.commit()

            cid = crud.create_campaign(conn, "SQLite P3 Camp", "Prod X", "Aud", "100M VND", "TikTok", "2026-08-01", "2026-08-30")
            rid = crud.create_or_update_market_report(
                conn, title="SQLite Report", input_payload={"product": {"name": "Prod X"}},
                report={"schema_version": "3.1"}, sources=[{"url": "https://example.com", "accessed_at": "2026-11-23T14:00:00"}],
                status="completed", campaign_id=cid, web_search_used=True,
            )
            loaded_r = crud.get_market_report(conn, rid)
            assert loaded_r["web_search_used"] is True
            assert loaded_r["sources"][0]["url"] == "https://example.com"

            sid = crud.save_campaign_strategy(
                conn, campaign_id=cid, market_report_id=rid,
                builder_payload={"basic": {"name": "SQLite P3 Camp"}}, status="confirmed",
                confirmed_plan={"overall_strategy": {"summary": "OK"}}, confirmed_by="Admin",
            )
            loaded_s = crud.get_campaign_strategy_by_campaign(conn, cid)
            assert loaded_s["id"] == sid
            assert loaded_s["status"] == "confirmed"
            conn.close()


# =====================================================================
# 4. LIVE OPTIONAL TEST: WEB SEARCH GROUNDING (GOOGLE NEWS RSS + WIKI)
# =====================================================================

class TestLivePhase3WebGrounding:
    @pytest.mark.skipif(os.getenv("RUN_LIVE_PROVIDER_TESTS") != "1", reason="Chỉ chạy khi bật RUN_LIVE_PROVIDER_TESTS=1")
    def test_live_auto_web_search_collects_real_urls_and_timestamps(self):
        from dotenv import load_dotenv
        load_dotenv(".env", override=True)
        os.environ["ALLOW_LIVE_WEB_IN_TEST"] = "1"
        try:
            from services.research_collector import collect_market_sources
            from agents.market_intelligence import run_structured_market_analysis

            inp = _sample_market_input(with_competitors=False)
            collected = collect_market_sources(inp, enable_web_search=True, max_web_sources=6)
            assert collected["web_search_used"] is True
            real_sources = [s for s in collected["sources"] if s.get("url") and s.get("accessed_at")]
            assert len(real_sources) >= 2, f"Cần ít nhất 2 nguồn web thật, chỉ thu được: {collected['provider_trace']}"

            rep = run_structured_market_analysis(inp, collected, llm_client=None)
            mkt_items = rep["sections"]["market_overview"]["items"]
            sourced = [it for it in mkt_items if it["evidence_type"] == "sourced_data" and it["source_urls"]]
            assert len(sourced) >= 1
            # Không tự bịa đối thủ ngay cả khi bật web search nếu user chưa nhập đối thủ
            assert rep["sections"]["competitor_benchmark"]["status"] == "insufficient_data"
        finally:
            os.environ.pop("ALLOW_LIVE_WEB_IN_TEST", None)
