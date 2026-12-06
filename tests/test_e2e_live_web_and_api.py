"""
AuraAI v3.0 — Bộ Kiểm Thử Thực Tế End-to-End (API Live + Trình duyệt Web)
Chạy thật trên:
  - Backend FastAPI: http://127.0.0.1:8000
  - Frontend React:  http://localhost:3000

Cách chạy:
  1. Chế độ headless (mặc định):
     py -3.11 -m pytest tests/test_e2e_live_web_and_api.py -v --tb=short
  2. Chế độ mở trình duyệt nhìn trực tiếp từng thao tác:
     $env:HEADED="1"; py -3.11 -m pytest tests/test_e2e_live_web_and_api.py -v --tb=short
"""
import os
import sys
import time
import pytest
import requests
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

PROJECT_ROOT = Path(__file__).parent.parent
API_BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000/api")
WEB_BASE = os.environ.get("WEB_BASE", "http://localhost:3000")
HEADED = os.environ.get("HEADED", "0") == "1"
SLOW_MO = int(os.environ.get("SLOW_MO", "1000" if HEADED else "0"))


def _pause(page, ms: int = 1500):
    """Dừng lại một chút khi HEADED=1 để người xem kịp quan sát từng màn hình."""
    if HEADED:
        page.wait_for_timeout(ms)


def _wait_for_url(url: str, timeout: int = 10) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(url, timeout=2)
            if r.status_code < 500:
                return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


@pytest.fixture(scope="module", autouse=True)
def verify_servers_running():
    """Đảm bảo cả Backend (8000) và Frontend (3000) đang chạy thật."""
    if not _wait_for_url(f"{API_BASE}/health", timeout=8):
        pytest.skip(f"Backend chưa chạy tại {API_BASE}. Chạy: py -3.11 -m uvicorn api_server:app --port 8000")
    if not _wait_for_url(WEB_BASE, timeout=8):
        pytest.skip(f"Frontend chưa chạy tại {WEB_BASE}. Chạy: cd frontend && npm run dev")


# ═══════════════════════════════════════════════════════════════════════════════
# PHẦN 1 — KIỂM THỬ API LIVE (10 TEST CASES)
# ═══════════════════════════════════════════════════════════════════════════════

class TestLiveAPI:
    """Kiểm thử trực tiếp các API đang phục vụ PostgreSQL / SQLite thật."""

    def test_01_health_check(self):
        r = requests.get(f"{API_BASE}/health", timeout=5)
        assert r.status_code == 200
        data = r.json()
        assert data.get("status") in ("healthy", "ok", "connected")
        assert "engine" in data or "db_type" in data

    def test_02_auth_login_success_and_invalid(self):
        # Đăng nhập đúng tài khoản thật trong DB
        r_ok = requests.post(
            f"{API_BASE}/auth/login",
            json={"username": "nhan", "password": "nhan1903"},
            timeout=5,
        )
        assert r_ok.status_code == 200, f"Login failed: {r_ok.text}"
        body = r_ok.json()
        assert body.get("user", {}).get("username") == "nhan"

        # Sai mật khẩu phải trả về 401
        r_bad = requests.post(
            f"{API_BASE}/auth/login",
            json={"username": "nhan", "password": "wrong_password_123"},
            timeout=5,
        )
        assert r_bad.status_code == 401

    def test_03_campaigns_crud_lifecycle(self):
        # 1. Read list
        r_list = requests.get(f"{API_BASE}/campaigns", timeout=5)
        assert r_list.status_code == 200
        assert isinstance(r_list.json(), list)

        # 2. Create (giữ lại dữ liệu test trong DB theo yêu cầu người dùng)
        payload = {
            "name": "[E2E API] Serum Vitamin C 2026",
            "product_name": "Serum Vitamin C 15%",
            "target_audience": "Nữ 22-32 da xỉn màu",
            "budget": "$5,000 USD",
            "channels": "Facebook, TikTok",
            "start_date": "2026-11-25",
            "end_date": "2026-12-25",
        }
        r_create = requests.post(f"{API_BASE}/campaigns", json=payload, timeout=5)
        assert r_create.status_code == 200, r_create.text
        created_id = r_create.json().get("id")
        assert created_id, f"Thiếu id trong response: {r_create.json()}"

        # 3. Update
        r_upd = requests.put(
            f"{API_BASE}/campaigns/{created_id}",
            json={"name": "[E2E API] Serum Vitamin C 2026 (Verified)"},
            timeout=5,
        )
        assert r_upd.status_code == 200
        assert r_upd.json().get("success") is True

    def test_04_brand_rules_and_compliance_check(self):
        r_rules = requests.get(f"{API_BASE}/brand-rules", timeout=5)
        assert r_rules.status_code == 200
        rules = r_rules.json()
        assert isinstance(rules, list) and len(rules) > 0

        r_posts = requests.get(f"{API_BASE}/posts", timeout=5)
        assert r_posts.status_code == 200
        posts = r_posts.json()
        assert isinstance(posts, list) and len(posts) > 0
        post_id = posts[0]["id"]

        r_check = requests.post(f"{API_BASE}/posts/{post_id}/compliance-check", timeout=5)
        assert r_check.status_code == 200, r_check.text
        res = r_check.json()
        assert "score" in res or "compliance_score" in res

    def test_05_ai_jobs_dynamic_swot_analysis(self):
        payload = {
            "agent": "market_intel",
            "type": "swot",
            "data": {
                "strengths": "Màn hình 5000 nits, camera Leica 50MP, giá 29 triệu",
                "weaknesses": "Thương hiệu mới tại Việt Nam",
                "opportunities": "Nhu cầu quay vlog 4K tăng 40%",
                "threats": "Apple và Samsung thống trị phân khúc flagship",
            },
        }
        r = requests.post(f"{API_BASE}/ai-jobs", json=payload, timeout=120)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data.get("status") == "succeeded"
        assert "5000" in data.get("output", "") or "Leica" in data.get("output", "")

    def test_06_v3_brand_memory_and_feedback(self):
        posts = requests.get(f"{API_BASE}/posts", timeout=5).json()
        assert posts, "DB chưa có bài viết nào để test feedback"
        post_id = posts[0]["id"]

        r_fb = requests.post(
            f"{API_BASE}/posts/{post_id}/feedback",
            json={
                "edited_content": None,
                "feedback_note": "[E2E] Giữ nguyên phong cách chuyên gia da liễu",
                "is_approved": True,
            },
            timeout=15,
        )
        assert r_fb.status_code == 200, r_fb.text
        fb_data = r_fb.json()
        assert fb_data.get("success") is True
        assert fb_data.get("memory_id") is not None

        r_mem = requests.get(f"{API_BASE}/brand-memory", timeout=5)
        assert r_mem.status_code == 200
        assert isinstance(r_mem.json(), list)

    def test_07_v3_publish_now_and_sync_metrics(self):
        posts = requests.get(f"{API_BASE}/posts", timeout=5).json()
        post_id = posts[0]["id"]

        auth_headers = {}
        for uname, pwd in (("nhan", "nhan1903"), ("admin", "admin123")):
            r_login = requests.post(f"{API_BASE}/auth/login", json={"username": uname, "password": pwd}, timeout=5)
            if r_login.status_code == 200 and r_login.json().get("access_token"):
                auth_headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}
                break

        r_pub = requests.post(f"{API_BASE}/posts/{post_id}/publish-now", headers=auth_headers, timeout=15)
        assert r_pub.status_code == 200, r_pub.text
        pub_data = r_pub.json()
        assert pub_data.get("success") is True or pub_data.get("status") in ("published", "Published", "simulated")
        assert pub_data.get("external_post_id")

        r_sync = requests.post(f"{API_BASE}/posts/{post_id}/sync-metrics", timeout=15)
        assert r_sync.status_code == 200, r_sync.text

        r_metrics = requests.get(f"{API_BASE}/published-metrics", timeout=5)
        assert r_metrics.status_code == 200
        assert isinstance(r_metrics.json(), list)

    def test_08_v3_generate_short_video_endpoint(self):
        posts = requests.get(f"{API_BASE}/posts", timeout=5).json()
        post_id = posts[0]["id"]

        r_vid = requests.post(
            f"{API_BASE}/posts/{post_id}/generate-video",
            json={"base_text": "Serum PureGlow giúp làm dịu da nhạy cảm mỗi ngày."},
            timeout=90,
        )
        assert r_vid.status_code == 200, r_vid.text
        data = r_vid.json()
        assert data.get("video_url"), f"Không trả về video_url: {data}"
        assert data.get("file_size_bytes", 0) > 1000

    def test_09_v3_koc_video_audit_upload(self):
        sample_video = PROJECT_ROOT / "media" / "generated_videos" / "999.mp4"
        if not sample_video.exists():
            pytest.skip("Chưa có file mẫu media/generated_videos/999.mp4")

        with open(sample_video, "rb") as f:
            r_audit = requests.post(
                f"{API_BASE}/video/audit-koc",
                files={"video": ("koc_test_999.mp4", f, "video/mp4")},
                timeout=60,
            )
        assert r_audit.status_code == 200, r_audit.text
        data = r_audit.json()
        assert "compliance_score" in data
        assert 0 <= data["compliance_score"] <= 100
        assert isinstance(data.get("timestamp_violations"), list)

    def test_10_stats_and_users_endpoints(self):
        r_stats = requests.get(f"{API_BASE}/stats", timeout=5)
        assert r_stats.status_code == 200

        r_users = requests.get(f"{API_BASE}/users", timeout=5)
        assert r_users.status_code == 200
        users = r_users.json()
        assert isinstance(users, list) and len(users) > 0


# ═══════════════════════════════════════════════════════════════════════════════
# PHẦN 2 — KIỂM THỬ TRÌNH DUYỆT WEB THỰC TẾ (PLAYWRIGHT E2E)
# ═══════════════════════════════════════════════════════════════════════════════

class TestLiveWebUI:
    """Mở trình duyệt thật vào http://localhost:3000 và test từng chức năng UI."""

    @pytest.fixture(scope="class")
    def browser_page(self):
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome", headless=not HEADED, slow_mo=SLOW_MO, args=["--no-sandbox"])
            except Exception:
                browser = p.chromium.launch(headless=not HEADED, slow_mo=SLOW_MO, args=["--no-sandbox"])
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            yield page, page_errors
            context.close()
            browser.close()

    def test_01_open_web_and_login(self, browser_page):
        page, page_errors = browser_page
        page.goto(WEB_BASE, wait_until="networkidle")

        # Xác nhận màn hình đăng nhập hiển thị
        expect(page.get_by_text("Đăng nhập AuraAI")).to_be_visible(timeout=8000)

        # Điền thông tin tài khoản và bấm Đăng nhập
        page.get_by_placeholder("Nhập tên đăng nhập").fill("nhan")
        page.locator("input[type='password']").fill("nhan1903")
        page.locator("#submitBtn").click()

        # Sau đăng nhập: thanh header, nav tabs và badge DB hiện ra
        expect(page.get_by_text("Aura Marketing Engine v3.0")).to_be_visible(timeout=10000)
        expect(page.get_by_text("PostgreSQL Live")).to_be_visible()
        _pause(page, 1800)
        assert len(page_errors) == 0, f"Lỗi JS khi login: {page_errors}"

    def test_02_market_analysis_fill_swot_and_run_ai(self, browser_page):
        """Mở tab Ma trận SWOT nhanh, điền đủ 4 ô SWOT và gọi AI Phân tích SWOT thật."""
        page, _ = browser_page
        page.get_by_role("button", name="Phân tích", exact=True).click()
        expect(page.get_by_text("Phân tích Thị trường").first).to_be_visible(timeout=5000)
        page.get_by_role("button", name="Ma trận SWOT nhanh").click()

        textareas = page.locator("main textarea")
        assert textareas.count() >= 4, "Không tìm thấy đủ 4 ô SWOT"
        textareas.nth(0).fill("Serum Niacinamide 10% + Zinc 1%, thấm nhanh, giá 320.000đ, đạt chuẩn GMP.")
        textareas.nth(1).fill("Thương hiệu mới, độ nhận diện kênh offline còn thấp.")
        textareas.nth(2).fill("Gen Z ưu tiên sản phẩm minh bạch nồng độ hoạt chất và review thật.")
        textareas.nth(3).fill("Đối thủ lớn giảm giá mạnh trên sàn TMĐT.")
        _pause(page, 800)

        page.get_by_role("button", name="AI Phân tích SWOT").click()
        # Đợi AI trả về kết quả
        expect(page.locator("main")).to_contain_text("Niacinamide", timeout=90000)
        _pause(page, 2000)

    def test_03_campaigns_create_new_and_persist(self, browser_page):
        """Mở modal Tạo Chiến dịch mới (nút Tạo nhanh), điền thông tin chi tiết và lưu vào DB."""
        page, _ = browser_page
        page.get_by_role("button", name="Chiến dịch", exact=True).click()
        expect(page.locator("main")).to_be_visible(timeout=5000)

        camp_name = f"[E2E Web] Kem Chống Nắng Ultra Shield {int(time.time()) % 10000}"
        page.get_by_role("button", name="Tạo nhanh").click()
        expect(page.get_by_text("Khởi tạo Chiến dịch Mới")).to_be_visible(timeout=5000)

        page.get_by_placeholder("Ví dụ: Chiến dịch Ra mắt Kem Chống Nắng Ultra Shield").fill(camp_name)
        page.get_by_placeholder("VD: SKU-SUN-2026").fill("SKU-E2E-2026")
        page.get_by_placeholder("Độ tuổi, giới tính, vấn đề da cần giải quyết...").fill(
            "Nhân viên văn phòng 22-35, cần chống nắng phổ rộng không nâng tông"
        )
        _pause(page, 800)

        page.get_by_role("button", name="Khởi tạo ngay").click()
        expect(page.get_by_text(camp_name).first).to_be_visible(timeout=10000)
        _pause(page, 1800)

    def test_04_ai_studio_run_real_pipeline_teach_ai_and_publish(self, browser_page):
        """Chạy Pipeline Multi-Agent thật (Agent 1→2↔3 Reflection Loop), Dạy AI & Đăng bài."""
        page, _ = browser_page
        page.get_by_role("button", name="AI Studio", exact=True).click()
        expect(page.get_by_text("Closed-Loop v3")).to_be_visible(timeout=5000)

        # Chạy toàn bộ Pipeline thật trên backend (gọi Gemini thật, tối đa 180s)
        page.get_by_role("button", name="Chạy lại Agent Suite").click()
        expect(page.locator("text=/Bài #\\d+/")).to_be_visible(timeout=180000)
        expect(page.get_by_text("Reflection Loop")).to_be_visible(timeout=10000)
        _pause(page, 2000)

        # Lưu chỉnh sửa & Dạy AI (ghi vào Brand Memory trong PostgreSQL)
        page.get_by_role("button", name="Lưu chỉnh sửa & Dạy AI").click()
        expect(page.get_by_text("Đã lưu vào Brand Memory")).to_be_visible(timeout=20000)
        _pause(page, 1200)

        # Đăng ngay lên Facebook / YouTube (simulated mode nếu chưa có token)
        page.get_by_role("button", name="Đăng ngay lên Facebook / YouTube").click()
        expect(page.get_by_text("Trạng thái:")).to_be_visible(timeout=20000)
        _pause(page, 1800)

    def test_05_brand_rules_add_forbidden_word(self, browser_page):
        """Điền từ cấm và từ thay thế an toàn vào Bộ quy tắc thương hiệu."""
        page, _ = browser_page
        page.get_by_role("button", name="Quy tắc", exact=True).click()

        word_input = page.get_by_placeholder("Nhập cụm từ cấm (VD: trị dứt điểm, khỏi hoàn toàn)...")
        expect(word_input).to_be_visible(timeout=5000)
        word_input.fill("trắng cấp tốc 24h")
        page.get_by_placeholder("Từ thay thế an toàn (VD: làm dịu da)...").fill("hỗ trợ làm đều màu da")
        _pause(page, 800)
        page.get_by_role("button", name="+ Thêm từ cấm").click()
        expect(page.get_by_text("trắng cấp tốc 24h").first).to_be_visible(timeout=5000)
        _pause(page, 1500)

    def test_06_calendar_review_approve_post(self, browser_page):
        """Mở Lịch đăng và bấm Duyệt bài cho bài viết đang xem."""
        page, _ = browser_page
        page.get_by_role("button", name="Lịch đăng", exact=True).click()
        page.wait_for_timeout(500)
        approve_btn = page.get_by_role("button", name="Duyệt bài")
        if approve_btn.count() > 0 and approve_btn.first.is_visible():
            approve_btn.first.click()
        _pause(page, 1500)

    def test_07_performance_input_real_metrics_and_save(self, browser_page):
        """Mở tab Hiệu suất -> Nhập số liệu thực -> điền đủ chỉ số và Lưu vào DB."""
        page, _ = browser_page
        page.get_by_role("button", name="Hiệu suất", exact=True).click()
        page.get_by_role("button", name="Nhập số liệu thực").click()
        expect(page.get_by_text("Nhập số liệu chiến dịch")).to_be_visible(timeout=5000)

        num_inputs = page.locator("main input[type='number']")
        assert num_inputs.count() >= 7, f"Thiếu ô nhập số liệu (tìm thấy {num_inputs.count()})"
        sample_values = ["125000", "98000", "6400", "2150", "145", "46400000", "8500000"]
        for i, val in enumerate(sample_values):
            num_inputs.nth(i).fill(val)
        _pause(page, 800)

        page.get_by_role("button", name="Lưu", exact=True).click()
        expect(page.get_by_text("Đã lưu thành công!")).to_be_visible(timeout=10000)
        _pause(page, 1800)

    def test_08_video_studio_produce_real_video_and_koc_audit(self, browser_page, tmp_path):
        """Video Studio 5 bước: Tạo kịch bản AI -> Upload ảnh thật từng cảnh -> Dựng Video MP4 -> Kiểm duyệt Video KOC."""
        import io
        from PIL import Image

        page, page_errors = browser_page
        page.get_by_role("button", name="🎬 Video", exact=True).click()
        expect(page.get_by_role("heading", name="Video Studio").first).to_be_visible(timeout=5000)

        # Bước 1: Tạo kịch bản AI 3-10 cảnh
        page.locator("button", has_text="Bước 2: Tạo kịch bản AI").click()
        next_step3_btn = page.get_by_role("button", name="Tiếp tục Bước 3: Chọn hình từng cảnh →")
        expect(next_step3_btn).to_be_visible(timeout=60000)
        next_step3_btn.click()

        # Bước 3: Upload ảnh PNG thật cho từng cảnh
        img_path = tmp_path / "e2e_scene.png"
        im = Image.new("RGB", (540, 960), (45, 95, 165))
        im.save(img_path, format="PNG")

        file_inputs = page.locator("main input[type='file']")
        n_scenes = file_inputs.count()
        assert n_scenes >= 1, "Không thấy input upload ảnh từng cảnh ở Bước 3"
        for idx in range(n_scenes):
            file_inputs.nth(idx).set_input_files(str(img_path))
            page.wait_for_timeout(300)

        step4_btn = page.get_by_role("button", name="Bước 4: Dựng & Tinh chỉnh →")
        expect(step4_btn).to_be_enabled(timeout=20000)
        step4_btn.click()

        # Bước 4: Tắt TTS phụ thuộc mạng nếu chậm, dựng MP4 bằng FFmpeg
        page.locator("button", has_text="Dựng Video Hoàn Chỉnh").click()
        expect(page.locator("video").first).to_be_visible(timeout=90000)
        _pause(page, 1500)

        # Sub-tab 2: Kiểm duyệt KOC
        page.get_by_role("button", name="🔍 Kiểm duyệt KOC").click()
        sample_video = PROJECT_ROOT / "media" / "generated_videos" / "999.mp4"
        if sample_video.exists():
            page.locator("#koc-upload").set_input_files(str(sample_video))
            expect(page.get_by_text("999.mp4")).to_be_visible(timeout=3000)
            _pause(page, 800)

            page.get_by_role("button", name="🔍 Chạy kiểm duyệt tuân thủ").click()
            expect(page.get_by_text("/100").first).to_be_visible(timeout=60000)
            _pause(page, 1500)

        assert len(page_errors) == 0, f"Lỗi JS ở Video Studio: {page_errors}"

    def test_09_admin_tab_and_sign_out(self, browser_page):
        page, page_errors = browser_page
        page.get_by_role("button", name="Quản trị", exact=True).click()
        page.wait_for_timeout(400)
        assert page.locator("main").inner_text().strip() != ""
        _pause(page, 1500)

        # Mở menu user ở góc phải header và bấm Đăng xuất
        page.locator("header button[title^='Tài khoản:']").click()
        _pause(page, 800)
        page.get_by_role("button", name="Đăng xuất (Sign out)").click()

        # Xác nhận quay lại màn hình Login
        expect(page.get_by_text("Đăng nhập AuraAI")).to_be_visible(timeout=5000)
        _pause(page, 1500)
        assert len(page_errors) == 0, f"Lỗi JS toàn phiên: {page_errors}"
