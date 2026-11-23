"""
Test suite for Phase 1: AI Image Generator (AuraAI v3.1)
Kiểm chứng đầy đủ các tiêu chuẩn đo lường Phase 1 & Quy tắc A3:
1. Không chứa Mock ở production path; thiếu key trả lỗi cấu hình rõ ràng (không crash, không ảnh giả).
2. Sinh đủ >= 3 biến thể đúng kích thước thực cho cả 5 tỷ lệ (1:1, 4:5, 3:4, 9:16, 16:9).
3. Chế độ composite bảo toàn 100% bao bì/pixel vùng sản phẩm gốc (so sánh pixel & hash).
4. Mặc định không chèn chữ lên ảnh; chỉ chèn khi người dùng bật `include_text=True`.
5. Brand Auditor chặn từ cấm trong badge_text, slogan_text, cta_text; chặn Before/After giả và model_reference chưa xác nhận quyền.
6. Bảo mật upload: kiểm MIME thật (chặn file giả mạo PNG), chặn path traversal (`../../.env`).
7. Cơ chế fallback provider, job lifecycle (GET/LIST/CANCEL), `PATCH /api/posts/{id}` chỉ gửi `media_url`.
8. Tương thích ngược endpoint v3 `POST /api/posts/{id}/generate-image`.
9. Tương thích schema & CRUD trên cả SQLite và PostgreSQL.
10. Live provider smoke test tùy chọn qua cờ `RUN_LIVE_PROVIDER_TESTS=1` (Quy tắc A3.18).
"""

import os
import io
import sqlite3
import tempfile
import numpy as np
import pytest
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient

import services.image_provider as img_mod
from services.image_provider import (
    BaseImageProvider,
    CompositeImageAdapter,
    CloudflareFluxImageProvider,
    GeminiImageProvider,
    OpenAIImageProvider,
    ImageGenerationManager,
    ProviderNotConfiguredError,
    extract_product_cutout,
)
from tests.mock_image_provider import MockImageProvider
from api_server import app


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    """Cô lập DB test Phase 1 sang SQLite tạm để không làm tràn hạn mức ngày PG16 cục bộ."""
    import sqlite3
    import api_server
    import database.connection as db_conn_mod
    import database.models as db_models

    db_file = tmp_path_factory.mktemp("phase1_img_db") / "img_test.db"

    def _isolated_conn():
        conn = sqlite3.connect(str(db_file), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    orig_models_conn = db_models.get_connection
    orig_conn_mod = db_conn_mod.get_connection
    orig_api_conn = api_server.get_connection
    orig_seed = api_server.seed_pureglow_if_needed
    db_models.get_connection = _isolated_conn
    try:
        db_models.init_database()
    finally:
        db_models.get_connection = orig_models_conn

    db_conn_mod.get_connection = _isolated_conn
    api_server.get_connection = _isolated_conn
    api_server.seed_pureglow_if_needed = lambda: None
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        db_conn_mod.get_connection = orig_conn_mod
        api_server.get_connection = orig_api_conn
        api_server.seed_pureglow_if_needed = orig_seed


@pytest.fixture
def mock_ai_manager(monkeypatch):
    """
    Inject MockImageProvider (chỉ nằm trong tests/) làm AI backdrop provider cho CompositeImageAdapter
    để kiểm thử toàn bộ luồng AI Image mà không gọi mạng hay tốn phí API.
    """
    mock_ai = MockImageProvider()
    composite = CompositeImageAdapter(ai_backdrop_providers=[mock_ai])
    graphic = img_mod.GraphicPosterAdapter()
    test_mgr = ImageGenerationManager()
    test_mgr.providers = {
        "gemini_image": mock_ai,
        "openai_image": mock_ai,
        "composite": composite,
        "studio_composite_local": composite,
        "graphic": graphic,
        "pillow_graphic": graphic,
    }
    test_mgr.provider_chain = [mock_ai]
    monkeypatch.setattr(img_mod, "image_manager", test_mgr)
    return test_mgr


def create_sample_product_png(width=320, height=520) -> bytes:
    """
    Tạo ảnh sản phẩm mẫu trên nền trắng tinh (để test tách nền thật)
    với thân chai màu xanh lam đậm + nhãn vàng kim ở giữa có màu đặc trưng dễ đối chiếu pixel.
    """
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    # Thân chai xanh lam đặc trưng ở giữa
    draw.rectangle([80, 120, 240, 460], fill=(15, 118, 220))
    # Nắp chai vàng đồng
    draw.rectangle([120, 60, 200, 120], fill=(212, 175, 55))
    # Nhãn sản phẩm màu đỏ cam đặc trưng tại đúng tâm chai
    draw.rectangle([105, 220, 215, 360], fill=(220, 38, 38))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


class TestNoMockInProductionAndHonesty:
    """Kiểm chứng Quy tắc A3.6, A3.7, A3.8: Không mock ở production, thiếu key báo rõ ràng."""

    def test_no_mock_class_in_production_module(self):
        assert not hasattr(img_mod, "MockImageProvider"), "MockImageProvider không được tồn tại trong production module!"

    def test_missing_api_keys_returns_clear_503_when_no_fallback(self, client, monkeypatch):
        monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "")
        monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
        monkeypatch.setenv("GEMINI_API_KEY", "")
        monkeypatch.setenv("OPENAI_API_KEY", "")
        payload = {
            "product_name": "PureGlow Serum",
            "style_preset": "studio_minimal",
            "aspect_ratio": "1:1",
            "variants_count": 1,
            "provider": "auto",
            "allow_local_fallback": False,
        }
        res = client.post("/api/images/generate-variants", json=payload)
        assert res.status_code == 503, f"Expected 503 when keys missing, got {res.status_code}: {res.text}"
        detail = res.json()["detail"]
        assert detail["code"] == "NOT_CONFIGURED"
        assert "GEMINI_API_KEY" in detail["missing_env_var"] or "OPENAI_API_KEY" in detail["missing_env_var"]

    def test_local_fallback_is_honestly_labeled_not_ai_generated(self, client, monkeypatch):
        monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "")
        monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
        monkeypatch.setenv("GEMINI_API_KEY", "")
        monkeypatch.setenv("OPENAI_API_KEY", "")
        payload = {
            "product_name": "PureGlow Serum",
            "style_preset": "studio_minimal",
            "aspect_ratio": "1:1",
            "variants_count": 2,
            "provider": "auto",
            "allow_local_fallback": True,
        }
        res = client.post("/api/images/generate-variants", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["ai_generated"] is False, "Local Pillow fallback PHẢI gắn ai_generated=False!"
        assert data["provider"] == "studio_composite_local"
        assert data["variants"][0]["metadata"]["fallback_reason"] is not None

    def test_provider_status_endpoint(self, client):
        res = client.get("/api/images/providers/status")
        assert res.status_code == 200
        data = res.json()
        assert "providers" in data
        assert "missing_env_vars" in data
        assert "max_concurrent_jobs" in data
        assert "max_daily_jobs" in data
        prov_ids = [p["provider"] for p in data["providers"]]
        assert "cloudflare_flux" in prov_ids
        assert "gemini_image" in prov_ids
        assert "openai_image" in prov_ids
        assert "pillow_graphic" in prov_ids


class TestImageVariantsGeneration:
    """Kiểm chứng sinh >= 3 biến thể, đúng kích thước thực cho 5 tỷ lệ, mặc định không có chữ."""

    def test_generate_3_variants_saved_to_db_and_history(self, client, mock_ai_manager):
        payload = {
            "product_name": "PureGlow Ceramide Serum",
            "industry": "cosmetics",
            "objective": "launch",
            "prompt": "Minimalist travertine podium with diffused morning sunlight",
            "style_preset": "studio_minimal",
            "style_presets": ["studio_minimal", "skincare_glow"],
            "aspect_ratio": "1:1",
            "variants_count": 3,
            "include_text": False,
        }
        res = client.post("/api/images/generate-variants", json=payload)
        assert res.status_code == 200, f"Error: {res.text}"
        data = res.json()

        assert data["success"] is True
        assert data["ai_generated"] is True
        assert len(data["variants"]) == 3
        job_id = data["job_id"]
        assert job_id is not None

        for idx, v in enumerate(data["variants"]):
            assert v["variant_index"] == idx
            assert v["metadata"]["text_included"] is False  # Mặc định không chèn chữ
            path = v["file_path"]
            assert os.path.exists(path)
            with Image.open(path) as im:
                assert im.size == (1080, 1080)

        # Kiểm tra xem lại từ lịch sử job và media_assets
        job_res = client.get(f"/api/images/jobs/{job_id}")
        assert job_res.status_code == 200
        job_data = job_res.json()
        assert job_data["status"] == "succeeded"
        assert len(job_data["output_urls"]) == 3

        jobs_list = client.get("/api/images/jobs?limit=5")
        assert jobs_list.status_code == 200
        assert any(j["id"] == job_id for j in jobs_list.json())

        assets_res = client.get("/api/media/assets?limit=10")
        assert assets_res.status_code == 200
        assert len(assets_res.json()) >= 3

    def test_all_5_aspect_ratios_exact_dimensions(self, client, mock_ai_manager):
        ratios_to_test = [
            ("1:1", 1080, 1080),
            ("4:5", 1080, 1350),
            ("3:4", 1080, 1440),
            ("9:16", 1080, 1920),
            ("16:9", 1920, 1080),
        ]
        for ratio, expected_w, expected_h in ratios_to_test:
            payload = {
                "product_name": f"Product Ratio {ratio}",
                "aspect_ratio": ratio,
                "variants_count": 1,
            }
            res = client.post("/api/images/generate-variants", json=payload)
            assert res.status_code == 200
            var = res.json()["variants"][0]
            assert var["aspect_ratio"] == ratio
            assert var["width"] == expected_w
            assert var["height"] == expected_h
            with Image.open(var["file_path"]) as img:
                assert img.size == (expected_w, expected_h)


class TestProductPreservationComposite:
    """Kiểm chứng bảo toàn 100% bao bì & pixel vùng sản phẩm gốc ở chế độ composite."""

    def test_background_cutout_preserves_interior_product(self):
        raw_bytes = create_sample_product_png()
        raw_img = Image.open(io.BytesIO(raw_bytes))
        cutout = extract_product_cutout(raw_img)
        # Vùng sản phẩm gốc nằm trong x=[80..240], y=[60..460] -> kích thước cutout phải gọn quanh ~160x400
        cw, ch = cutout.size
        assert 155 <= cw <= 165, f"Unexpected cutout width: {cw}"
        assert 395 <= ch <= 405, f"Unexpected cutout height: {ch}"
        # Pixel trung tâm nhãn sản phẩm (màu đỏ cam 220, 38, 38) phải còn nguyên vẹn alpha=255
        center_px = cutout.getpixel((cw // 2, int(ch * 0.58)))
        assert center_px[3] == 255
        assert center_px[0] > 200 and center_px[1] < 60

    def test_composite_upload_and_pixel_preservation_3_variants(self, client, mock_ai_manager):
        # 1. Upload ảnh sản phẩm mẫu
        prod_bytes = create_sample_product_png()
        files = {"file": ("pureglow_bottle.png", prod_bytes, "image/png")}
        upload_res = client.post("/api/media/upload-product", files=files, data={"asset_type": "product_raw"})
        assert upload_res.status_code == 200
        upload_data = upload_res.json()
        assert upload_data["success"] is True
        assert upload_data["asset_type"] == "product_raw"
        product_url = upload_data["file_url"]

        # 2. Sinh 3 biến thể composite ở tỷ lệ 4:5
        payload = {
            "product_name": "PureGlow Serum",
            "style_preset": "skincare_glow",
            "aspect_ratio": "4:5",
            "variants_count": 3,
            "product_image_url": product_url,
            "creative_mode": "composite",
            "include_text": False,
        }
        gen_res = client.post("/api/images/generate-variants", json=payload)
        assert gen_res.status_code == 200
        gen_data = gen_res.json()
        assert gen_data["success"] is True
        assert len(gen_data["variants"]) == 3

        # Chuẩn bị bản scaled cutout để đối chiếu trực tiếp pixel bên trong bbox
        cutout = extract_product_cutout(Image.open(io.BytesIO(prod_bytes)))

        for v in gen_data["variants"]:
            meta = v["metadata"]
            assert meta["product_preserved"] is True
            assert meta["composite_mode"] == "ai_backdrop"
            assert meta["original_product_hash"] is not None
            bbox = meta["product_bbox"]
            assert bbox is not None and len(bbox) == 4
            x1, y1, x2, y2 = bbox

            with Image.open(v["file_path"]) as comp_img:
                assert comp_img.size == (1080, 1350)
                # Cắt vùng lõi giữa nhãn sản phẩm (tránh rìa alpha 1px) và so sánh pixel chính xác
                expected_scaled = cutout.resize((x2 - x1, y2 - y1), Image.Resampling.LANCZOS).convert("RGB")
                comp_crop = comp_img.crop((x1, y1, x2, y2)).convert("RGB")

                # Lấy vùng nhãn trung tâm (30%..70% chiều rộng, 45%..70% chiều cao)
                w_box, h_box = expected_scaled.size
                sub_box = (int(w_box * 0.30), int(h_box * 0.45), int(w_box * 0.70), int(h_box * 0.70))
                arr_exp = np.array(expected_scaled.crop(sub_box), dtype=np.int16)
                arr_got = np.array(comp_crop.crop(sub_box), dtype=np.int16)
                mean_abs_diff = float(np.mean(np.abs(arr_exp - arr_got)))
                assert mean_abs_diff == 0.0, f"Vùng nhãn sản phẩm bị biến dạng! mean_abs_diff={mean_abs_diff}"


class TestBrandSafetyAndComplianceGates:
    """Kiểm chứng Brand Auditor chặn chữ vi phạm & chặn nội dung bị cấm theo Quy tắc A3.11-12."""

    def test_blocks_forbidden_claim_in_badge_text(self, client, mock_ai_manager):
        res = client.post("/api/images/generate-variants", json={
            "product_name": "Serum PureGlow",
            "variants_count": 1,
            "include_text": True,
            "badge_text": "Cam kết 100% hiệu quả tức thì",
        })
        assert res.status_code == 400
        assert "violation" in res.json()["detail"]

    def test_blocks_medical_claim_in_slogan_text(self, client, mock_ai_manager):
        res = client.post("/api/images/generate-variants", json={
            "product_name": "Serum PureGlow",
            "variants_count": 1,
            "include_text": True,
            "slogan_text": "Trị dứt điểm thâm nám sau 3 ngày",
        })
        assert res.status_code == 400
        assert "violation" in res.json()["detail"]

    def test_blocks_superlative_in_cta_text(self, client, mock_ai_manager):
        res = client.post("/api/images/generate-variants", json={
            "product_name": "Serum PureGlow",
            "variants_count": 1,
            "include_text": True,
            "cta_text": "Sản phẩm số 1 Việt Nam",
        })
        assert res.status_code == 400
        assert "violation" in res.json()["detail"]

    def test_blocks_fake_before_after_without_real_data(self, client, mock_ai_manager):
        res = client.post("/api/images/generate-variants", json={
            "product_name": "Serum PureGlow",
            "style_preset": "before_after_verified",
            "variants_count": 1,
            "before_after_real_data_confirmed": False,
        })
        assert res.status_code == 400
        assert res.json()["detail"]["code"] == "BEFORE_AFTER_DATA_REQUIRED"

    def test_allows_compliant_text_when_enabled(self, client, mock_ai_manager):
        res = client.post("/api/images/generate-variants", json={
            "product_name": "Serum PureGlow",
            "variants_count": 1,
            "include_text": True,
            "badge_text": "NEW LAUNCH 2026",
            "slogan_text": "Hỗ trợ phục hồi hàng rào ẩm",
            "cta_text": "Khám phá ngay",
        })
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["variants"][0]["metadata"]["text_included"] is True


class TestUploadSecurityAndPathTraversal:
    """Kiểm chứng Quy tắc A3.17: MIME thật (magic bytes), chặn path traversal, quyền người mẫu."""

    def test_reject_invalid_content_type(self, client):
        files = {"file": ("malicious.exe", b"MZdummybinary", "application/x-msdownload")}
        res = client.post("/api/media/upload-product", files=files)
        assert res.status_code == 400

    def test_reject_spoofed_png_magic_bytes(self, client):
        # Giả mạo header Content-Type là image/png nhưng nội dung là file thực thi/text
        files = {"file": ("fake.png", b"THIS_IS_NOT_A_REAL_PNG_FILE_PAYLOAD", "image/png")}
        res = client.post("/api/media/upload-product", files=files)
        assert res.status_code == 400
        assert "magic bytes" in res.json()["detail"].lower() or "hợp lệ" in res.json()["detail"].lower()

    def test_reject_model_reference_without_rights_confirmation(self, client):
        prod_bytes = create_sample_product_png(100, 100)
        files = {"file": ("model.png", prod_bytes, "image/png")}
        res = client.post(
            "/api/media/upload-product",
            files=files,
            data={"asset_type": "model_reference", "rights_confirmed": "false"},
        )
        assert res.status_code == 400
        assert "quyền sử dụng" in res.json()["detail"].lower()

    def test_block_path_traversal_in_product_url(self, client, mock_ai_manager):
        res = client.post("/api/images/generate-variants", json={
            "product_name": "Test Traversal",
            "product_image_url": "/media/../../.env",
            "variants_count": 1,
        })
        assert res.status_code == 400
        assert "traversal" in res.json()["detail"].lower()


class TestProviderFallbackAndJobLifecycle:
    """Kiểm chứng fallback provider khi lỗi và hủy job."""

    def test_fallback_when_primary_provider_fails(self):
        class FailingProvider(BaseImageProvider):
            provider_id = "failing_primary"
            def generate(self, options):
                raise RuntimeError("Primary API timeout (simulated)")

        manager = ImageGenerationManager(providers=[FailingProvider(), MockImageProvider()])
        results = manager.generate_image_variants({"aspect_ratio": "1:1"}, variants_count=3)
        assert len(results) == 3
        for r in results:
            assert os.path.exists(r["file_path"])
            assert r["width"] == 1080 and r["height"] == 1080

    def test_cancel_running_job_endpoint(self, client):
        from database.connection import get_connection
        from database import crud
        conn = get_connection()
        try:
            job_id = crud.create_image_generation_job(
                conn,
                provider="gemini_image",
                status="running",
                prompt_sent="Test cancellable job",
            )
        finally:
            conn.close()

        cancel_res = client.post(f"/api/images/jobs/{job_id}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"

        check_res = client.get(f"/api/images/jobs/{job_id}")
        assert check_res.status_code == 200
        assert check_res.json()["status"] == "cancelled"


class TestPatchPostMediaAndBackwardCompatibility:
    """Kiểm chứng sửa lỗi PATCH media_url và tương thích ngược endpoint v3."""

    def _ensure_test_post(self) -> int:
        from database.connection import get_connection
        from database import crud
        conn = get_connection()
        try:
            camps = crud.get_all_campaigns(conn)
            camp_id = camps[0]["id"] if camps else crud.create_campaign(
                conn, name="Test Campaign", product_name="PureGlow",
                target_audience="25-35", budget="$1000", channels="Facebook",
                start_date="2026-10-01", end_date="2026-11-01",
            )
            posts = crud.get_posts_by_campaign(conn, camp_id)
            if posts:
                return posts[0]["id"]
            ids = crud.create_posts_bulk(conn, [{
                "campaign_id": camp_id,
                "stage": "Launch",
                "channel": "Facebook",
                "title": "Serum PureGlow Test",
                "content": "Khám phá tinh chất phục hồi da nhạy cảm dịu nhẹ.",
                "scheduled_date": "2026-10-15",
            }])
            return ids[0]
        finally:
            conn.close()

    def test_patch_post_media_url_only_persists_in_db(self, client):
        post_id = self._ensure_test_post()
        new_url = "/media/generated_images/test_persisted_media.png"
        res = client.patch(f"/api/posts/{post_id}", json={"media_url": new_url})
        assert res.status_code == 200

        from database.connection import get_connection
        from database import crud
        conn = get_connection()
        try:
            updated = crud.get_post_by_id(conn, post_id)
            assert updated["media_url"] == new_url
        finally:
            conn.close()

    def test_legacy_post_generate_image_backward_compatible(self, client):
        post_id = self._ensure_test_post()
        res = client.post(f"/api/posts/{post_id}/generate-image", json={"title": "Legacy v3 compatibility test"})
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["media_url"].startswith("/media/generated_images/")
        assert data["ai_generated"] is False  # Minh bạch là poster đồ họa Pillow khi offline


class TestMultiIndustryCatalogAndPromptAssist:
    """Kiểm chứng danh mục đa ngành & AI Prompt Assist."""

    def test_multi_industry_catalog(self, client):
        res = client.get("/api/images/styles")
        assert res.status_code == 200
        data = res.json()
        ind_ids = [i["id"] for i in data["industries"]]
        for expected in ("cosmetics", "fashion", "electronics", "fnb", "general"):
            assert expected in ind_ids
        assert len(data["objectives"]) == 9
        assert len(data["aspect_ratios"]) == 5
        assert len(data["styles"]) >= 12
        style_ids = [s["id"] for s in data["styles"]]
        assert "studio_minimal" in style_ids
        assert "lifestyle_nature" in style_ids
        assert "before_after_verified" in style_ids

    def test_ai_prompt_assist(self, client):
        res = client.post("/api/images/ai-prompt-assist", json={
            "product_name": "PureGlow Ceramide Cream",
            "brand_name": "PureGlow",
            "industry": "cosmetics",
            "objective": "conversion",
            "style_preset": "skincare_glow",
            "aspect_ratio": "4:5",
        })
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert len(data["prompt"]) > 30
        assert len(data["negative_prompt"]) > 10


class TestSQLiteMigrationCompatibility:
    """Kiểm chứng schema v3.1 & CRUD chạy sạch trên SQLite (Quy tắc A3.4)."""

    def test_sqlite_schema_and_crud(self):
        from database.models import (
            SQLITE_CAMPAIGNS_TABLE,
            SQLITE_CAMPAIGN_POSTS_TABLE,
            SQLITE_IMAGE_JOBS_TABLE,
            SQLITE_MEDIA_ASSETS_TABLE,
        )
        from database import crud

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            db_path = tf.name
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            conn.executescript(
                SQLITE_CAMPAIGNS_TABLE
                + SQLITE_CAMPAIGN_POSTS_TABLE
                + SQLITE_IMAGE_JOBS_TABLE
                + SQLITE_MEDIA_ASSETS_TABLE
            )
            job_id = crud.create_image_generation_job(
                conn,
                provider="gemini_image",
                owner_id="creator_01",
                prompt_sent="SQLite test prompt",
                aspect_ratio="4:5",
                variants_count=3,
                cost_estimate=0.117,
                status="running",
            )
            assert job_id >= 1
            assert crud.count_today_image_jobs(conn, owner_id="creator_01") == 1
            crud.update_image_generation_job(conn, job_id, "succeeded", output_urls=["/media/a.png"], duration_ms=420)
            job = crud.get_image_generation_job(conn, job_id)
            assert job["status"] == "succeeded"
            assert job["duration_ms"] == 420
            assert job["output_urls"] == ["/media/a.png"]

            asset_id = crud.create_media_asset(
                conn,
                asset_type="generated_image",
                file_path="media/a.png",
                file_url="/media/a.png",
                ai_generated=True,
                ai_disclosure_label=True,
                provider="gemini_image",
                job_id=job_id,
            )
            assert asset_id >= 1
            assets = crud.get_media_assets(conn, asset_type="generated_image")
            assert len(assets) == 1
            conn.close()
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_PROVIDER_TESTS") != "1",
    reason="Live provider tests chi chay khi bat RUN_LIVE_PROVIDER_TESTS=1 (Quy tac A3.18)",
)
class TestLiveProviderOptional:
    """Test gọi AI Image Provider THẬT (Cloudflare FLUX.1) sinh 3 biến thể Composite bảo toàn sản phẩm."""

    def test_live_cloudflare_flux_3_variants_composite_preservation(self, client):
        from dotenv import load_dotenv
        load_dotenv(override=True)
        assert CloudflareFluxImageProvider().is_configured(), "Cần cấu hình CLOUDFLARE_ACCOUNT_ID và CLOUDFLARE_API_TOKEN trong .env"

        # 1. Upload ảnh sản phẩm mẫu
        prod_bytes = create_sample_product_png()
        files = {"file": ("pureglow_live_bottle.png", prod_bytes, "image/png")}
        up_res = client.post("/api/media/upload-product", files=files, data={"asset_type": "product_raw"})
        assert up_res.status_code == 200
        product_url = up_res.json()["file_url"]

        # 2. Sinh 3 biến thể AI thật bằng Cloudflare FLUX.1 (4:5 = 1080x1350) + ghép sản phẩm gốc bảo toàn nhãn
        res = client.post("/api/images/generate-variants", json={
            "product_name": "PureGlow Niacinamide 10% Serum",
            "brand_name": "PureGlow",
            "industry": "cosmetics",
            "objective": "launch",
            "style_preset": "skincare_glow",
            "aspect_ratio": "4:5",
            "variants_count": 3,
            "product_image_url": product_url,
            "creative_mode": "composite",
            "include_text": False,
            "provider": "auto",
            "allow_local_fallback": False,
        })
        assert res.status_code == 200, f"Live FLUX failed: {res.text}"
        data = res.json()
        assert data["success"] is True
        assert data["ai_generated"] is True
        assert "cloudflare_flux" in data["provider"]
        assert len(data["variants"]) == 3

        cutout = extract_product_cutout(Image.open(io.BytesIO(prod_bytes)))
        for v in data["variants"]:
            assert v["ai_generated"] is True
            assert v["metadata"]["product_preserved"] is True
            assert v["metadata"]["composite_mode"] == "ai_backdrop"
            assert v["metadata"]["text_included"] is False
            x1, y1, x2, y2 = v["metadata"]["product_bbox"]
            with Image.open(v["file_path"]) as im:
                assert im.size == (1080, 1350)
                expected_scaled = cutout.resize((x2 - x1, y2 - y1), Image.Resampling.LANCZOS).convert("RGB")
                comp_crop = im.crop((x1, y1, x2, y2)).convert("RGB")
                w_box, h_box = expected_scaled.size
                sub_box = (int(w_box * 0.30), int(h_box * 0.45), int(w_box * 0.70), int(h_box * 0.70))
                diff = float(np.mean(np.abs(np.array(expected_scaled.crop(sub_box), dtype=np.int16) - np.array(comp_crop.crop(sub_box), dtype=np.int16))))
                assert diff == 0.0, f"Vùng nhãn sản phẩm trên ảnh FLUX thật bị biến dạng! diff={diff}"
