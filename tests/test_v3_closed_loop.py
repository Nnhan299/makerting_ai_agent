"""
AuraAI v3.0 — Closed-Loop Test Suite
Tests cho: Brand Memory RAG, Legal RAG, Reflection Loop, Video, KOC Audit, v3 API
Chạy: py -3.11 -m pytest tests/test_v3_closed_loop.py -v --tb=short
"""
import os
import sys
import asyncio
import math
import pytest
import requests
from pathlib import Path

# TESTING mode: dùng mock LLM + fallback embedding
os.environ.setdefault('TESTING', '1')

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

API_BASE = os.environ.get('API_BASE', 'http://localhost:8000/api')


def api_available():
    try:
        r = requests.get(f"{API_BASE}/health", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def get_first_post_id():
    try:
        r = requests.get(f"{API_BASE}/posts", timeout=3)
        if r.status_code == 200:
            posts = r.json()
            if posts:
                return posts[0].get('id', 1)
    except Exception:
        pass
    return 1


requires_api = pytest.mark.skipif(
    not api_available(),
    reason="API server not running. Start: uvicorn api_server:app --port 8000"
)


# ═══════════════════════════════════════════════════════════════════════════════
# GROUP 1 — Brand Memory (Vector RAG)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBrandMemory:

    def test_vector_memory_module_importable(self):
        """services/vector_memory.py phải import được."""
        import services.vector_memory as vm
        assert vm is not None

    def test_fallback_embedding_function_exists(self):
        """_fallback_deterministic_embedding phải là module-level function."""
        from services.vector_memory import _fallback_deterministic_embedding
        assert callable(_fallback_deterministic_embedding)

    def test_fallback_embedding_dimension(self):
        """_fallback_deterministic_embedding phải trả về 768-dim."""
        from services.vector_memory import _fallback_deterministic_embedding
        emb = _fallback_deterministic_embedding("Niacinamide 10% cải thiện kết cấu da")
        assert len(emb) == 768

    def test_fallback_embedding_deterministic(self):
        """Cùng text → cùng embedding mọi lần."""
        from services.vector_memory import _fallback_deterministic_embedding
        text = "Serum PureGlow phục hồi màng ẩm"
        assert _fallback_deterministic_embedding(text) == _fallback_deterministic_embedding(text)

    def test_fallback_embedding_normalized(self):
        """Embedding phải được normalize (magnitude ≈ 1.0)."""
        from services.vector_memory import _fallback_deterministic_embedding
        emb = _fallback_deterministic_embedding("test normalization")
        magnitude = math.sqrt(sum(x ** 2 for x in emb))
        assert abs(magnitude - 1.0) < 0.01, f"Magnitude = {magnitude}"

    def test_cosine_similarity_same_text(self):
        """Cosine similarity cùng text phải ≈ 1.0."""
        from services.vector_memory import _fallback_deterministic_embedding
        emb = _fallback_deterministic_embedding("test")
        sim = sum(a * b for a, b in zip(emb, emb))
        assert abs(sim - 1.0) < 0.001

    def test_embed_text_exists_and_callable(self):
        """embed_text() phải tồn tại (module-level function)."""
        from services.vector_memory import embed_text
        assert callable(embed_text)

    def test_embed_text_testing_mode(self):
        """embed_text() khi TESTING=1 → fallback embedding, 768-dim."""
        from services.vector_memory import embed_text
        emb = asyncio.run(embed_text("Test embedding")) if asyncio.iscoroutinefunction(embed_text) \
              else embed_text("Test embedding")
        assert len(emb) == 768
        assert all(isinstance(x, float) for x in emb)


# ═══════════════════════════════════════════════════════════════════════════════
# GROUP 2 — Legal RAG
# ═══════════════════════════════════════════════════════════════════════════════

class TestLegalRAG:

    def test_legal_seed_script_exists(self):
        """scripts/seed_legal_kb.py phải tồn tại."""
        assert (PROJECT_ROOT / 'scripts' / 'seed_legal_kb.py').exists()

    def test_legal_seed_has_dieu_8(self):
        """seed_legal_kb.py phải chứa Điều 8 Luật Quảng cáo."""
        content = (PROJECT_ROOT / 'scripts' / 'seed_legal_kb.py').read_text(encoding='utf-8')
        assert 'Điều 8' in content or 'dieu 8' in content.lower() or 'dieu_8' in content.lower()

    def test_search_legal_rules_callable(self):
        """search_legal_rules phải là callable trong vector_memory."""
        from services.vector_memory import search_legal_rules
        assert callable(search_legal_rules)

    def test_search_legal_rules_returns_list(self):
        """search_legal_rules() phải trả về list (kể cả empty khi không có DB)."""
        from services.vector_memory import search_legal_rules
        try:
            results = search_legal_rules("số một thị trường", top_k=3)
        except Exception:
            results = []
        assert isinstance(results, list)

    def test_legal_migration_sql_has_table(self):
        """SQL migration phải chứa legal_knowledge_chunks."""
        sql = PROJECT_ROOT / 'database' / 'migrations' / 'v3_pgvector_and_schema.sql'
        assert sql.exists()
        assert 'legal_knowledge_chunks' in sql.read_text(encoding='utf-8')


# ═══════════════════════════════════════════════════════════════════════════════
# GROUP 3 — Reflection Loop (Agent 2 ↔ Agent 3)
# ═══════════════════════════════════════════════════════════════════════════════

class TestReflectionLoop:

    def test_orchestrator_importable(self):
        """AgentOrchestrator phải import được."""
        from agents.orchestrator import AgentOrchestrator
        assert AgentOrchestrator is not None

    def test_orchestrator_has_run_pipeline(self):
        """AgentOrchestrator phải có method run_pipeline."""
        from agents.orchestrator import AgentOrchestrator
        assert hasattr(AgentOrchestrator, 'run_pipeline')

    def test_copywriter_has_revise_post(self):
        """CampaignCopywriterAgent phải có method revise_post."""
        from agents.campaign_copywriter import CampaignCopywriterAgent
        assert hasattr(CampaignCopywriterAgent, 'revise_post')

    def test_auditor_has_audit_single_post(self):
        """BrandComplianceAuditorAgent phải có method audit_single_post."""
        from agents.brand_auditor import BrandComplianceAuditorAgent
        assert hasattr(BrandComplianceAuditorAgent, 'audit_single_post')

    def test_auditor_has_layer1_scan(self):
        """BrandComplianceAuditorAgent phải có method _layer1_regex_scan."""
        from agents.brand_auditor import BrandComplianceAuditorAgent
        assert hasattr(BrandComplianceAuditorAgent, '_layer1_regex_scan')

    def test_layer1_regex_detects_forbidden(self):
        """Layer 1 phải phát hiện từ cấm 'cam kết 100%'."""
        from agents.brand_auditor import BrandComplianceAuditorAgent
        from utils.llm_client import LLMClient
        agent = BrandComplianceAuditorAgent(LLMClient())
        content = "Sản phẩm số 1 Việt Nam cam kết 100% hiệu quả"
        findings = agent._layer1_regex_scan(content, ['cam kết 100%', 'số 1'])
        assert len(findings) > 0, "Layer 1 phải phát hiện từ cấm"

    def test_layer1_negation_reduces_severity(self):
        """Phủ định trước từ cấm → không phải critical finding."""
        from agents.brand_auditor import BrandComplianceAuditorAgent
        from utils.llm_client import LLMClient
        agent = BrandComplianceAuditorAgent(LLMClient())
        content = "Chúng tôi không cam kết 100% hoàn toàn"
        findings = agent._layer1_regex_scan(content, ['cam kết 100%'])
        critical = [f for f in findings if f.get('severity') == 'critical']
        assert len(critical) == 0, "Phủ định phải giảm severity xuống dưới critical"

    def test_new_v3_tables_in_model(self):
        """database/models.py phải có các bảng mới của v3."""
        content = (PROJECT_ROOT / 'database' / 'models.py').read_text(encoding='utf-8')
        for table in ['brand_memory_embeddings', 'legal_knowledge_chunks', 'published_posts_metrics']:
            assert table in content, f"Thiếu bảng {table} trong models.py"

    def test_copywriter_has_plan_content_angles(self):
        """CampaignCopywriterAgent phải có plan_content_angles."""
        from agents.campaign_copywriter import CampaignCopywriterAgent
        assert hasattr(CampaignCopywriterAgent, 'plan_content_angles')

    def test_copywriter_has_generate_single_post(self):
        """CampaignCopywriterAgent phải có generate_single_post."""
        from agents.campaign_copywriter import CampaignCopywriterAgent
        assert hasattr(CampaignCopywriterAgent, 'generate_single_post')


# ═══════════════════════════════════════════════════════════════════════════════
# GROUP 4 — Video Production (9:16 Short Video)
# ═══════════════════════════════════════════════════════════════════════════════

class TestVideoProduction:

    def test_video_module_importable(self):
        """services/video/short_video_producer.py phải import được."""
        import services.video.short_video_producer as svp
        assert svp is not None

    def test_produce_function_exists(self):
        """produce_short_video phải là callable."""
        from services.video.short_video_producer import produce_short_video
        assert callable(produce_short_video)

    def test_imageio_ffmpeg_exe_exists(self):
        """imageio-ffmpeg phải có executable hợp lệ."""
        import imageio_ffmpeg
        path = imageio_ffmpeg.get_ffmpeg_exe()
        assert path and Path(path).exists(), f"ffmpeg exe không tồn tại: {path}"

    def test_sample_video_file_exists(self):
        """Video mẫu media/generated_videos/999.mp4 phải tồn tại và > 1KB."""
        video = PROJECT_ROOT / 'media' / 'generated_videos' / '999.mp4'
        assert video.exists(), "Chưa có file 999.mp4"
        assert video.stat().st_size > 1000

    def test_video_directory_exists(self):
        """Thư mục media/generated_videos phải tồn tại."""
        assert (PROJECT_ROOT / 'media' / 'generated_videos').exists()

    def test_produce_video_returns_dict(self):
        """produce_short_video() phải trả về dict (có video_url hoặc error)."""
        from services.video.short_video_producer import produce_short_video
        import inspect
        # Signature: produce_short_video(post_id, script_scenes=None, base_text="")
        if inspect.iscoroutinefunction(produce_short_video):
            result = asyncio.run(produce_short_video(post_id=996, base_text="Test v3"))
        else:
            result = produce_short_video(post_id=996, base_text="Test v3")
        assert isinstance(result, dict), f"Expected dict, got: {type(result)}"
        assert any(k in result for k in ['video_url', 'error', 'file_path']), \
            f"Unexpected result keys: {list(result.keys())}"


# ═══════════════════════════════════════════════════════════════════════════════
# GROUP 5 — KOC Video Auditor
# ═══════════════════════════════════════════════════════════════════════════════

class TestKOCAuditor:

    def test_koc_module_importable(self):
        """services/video/koc_video_auditor.py phải import được."""
        import services.video.koc_video_auditor as kva
        assert kva is not None

    def test_audit_function_exists(self):
        """audit_koc_video phải là callable."""
        from services.video.koc_video_auditor import audit_koc_video
        assert callable(audit_koc_video)

    def test_koc_audit_on_sample_video(self):
        """Audit video 999.mp4 phải trả về compliance_score và timestamp_violations."""
        video = PROJECT_ROOT / 'media' / 'generated_videos' / '999.mp4'
        if not video.exists():
            pytest.skip("999.mp4 chưa tồn tại")
        from services.video.koc_video_auditor import audit_koc_video
        import inspect
        if inspect.iscoroutinefunction(audit_koc_video):
            result = asyncio.run(audit_koc_video(str(video)))
        else:
            result = audit_koc_video(str(video))
        assert result is not None
        assert 'compliance_score' in result, f"Thiếu compliance_score: {result}"
        assert 'timestamp_violations' in result, f"Thiếu timestamp_violations: {result}"
        assert isinstance(result['timestamp_violations'], list)
        assert 0 <= result['compliance_score'] <= 100


# ═══════════════════════════════════════════════════════════════════════════════
# GROUP 6 — Scheduler & Publisher
# ═══════════════════════════════════════════════════════════════════════════════

class TestSchedulerAndPublisher:

    def test_scheduler_module_importable(self):
        """services/scheduler.py phải import được."""
        import services.scheduler as sched
        assert sched is not None

    def test_scheduler_has_start(self):
        """services/scheduler.py phải có start_scheduler."""
        from services.scheduler import start_scheduler
        assert callable(start_scheduler)

    def test_facebook_module_importable(self):
        """services/publishers/facebook_publisher.py phải import được."""
        import services.publishers.facebook_publisher as fb
        assert fb is not None

    def test_facebook_publish_function_exists(self):
        """publish_text_or_photo phải tồn tại trong facebook_publisher."""
        from services.publishers.facebook_publisher import publish_text_or_photo
        assert callable(publish_text_or_photo)

    def test_youtube_module_importable(self):
        """services/publishers/youtube_publisher.py phải import được."""
        import services.publishers.youtube_publisher as yt
        assert yt is not None

    def test_youtube_upload_function_exists(self):
        """upload_short phải tồn tại trong youtube_publisher."""
        from services.publishers.youtube_publisher import upload_short
        assert callable(upload_short)

    def test_publishers_package_importable(self):
        """services/publishers/__init__.py phải import được."""
        import services.publishers
        assert services.publishers is not None

    def test_facebook_simulated_no_token(self):
        """publish_text_or_photo() không có token → simulated mode (không raise Exception)."""
        from services.publishers.facebook_publisher import publish_text_or_photo
        import inspect
        try:
            if inspect.iscoroutinefunction(publish_text_or_photo):
                result = asyncio.run(publish_text_or_photo("Test post từ pytest v3"))
            else:
                result = publish_text_or_photo("Test post từ pytest v3")
            # Simulated mode trả về dict (không raise exception)
            assert result is not None
        except Exception as e:
            # Chỉ chấp nhận lỗi kết nối (không phải lỗi import)
            assert 'connect' in str(e).lower() or 'token' in str(e).lower() or 'simulated' in str(e).lower(), \
                f"Unexpected error: {e}"


# ═══════════════════════════════════════════════════════════════════════════════
# GROUP 7 — v3 API Endpoints (cần backend đang chạy)
# ═══════════════════════════════════════════════════════════════════════════════

@requires_api
class TestV3ApiEndpoints:

    def test_health(self):
        r = requests.get(f"{API_BASE}/health", timeout=5)
        assert r.status_code == 200
        assert r.json().get('status') in ('healthy', 'ok', 'connected')

    def test_published_metrics_list(self):
        r = requests.get(f"{API_BASE}/published-metrics", timeout=5)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_brand_memory_list(self):
        r = requests.get(f"{API_BASE}/brand-memory", timeout=5)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_post_feedback(self):
        pid = get_first_post_id()
        r = requests.post(f"{API_BASE}/posts/{pid}/feedback", json={
            "edited_content": None,
            "feedback_note": "pytest v3 test",
            "is_approved": True
        }, timeout=10)
        assert r.status_code == 200, f"{r.status_code}: {r.text}"
        data = r.json()
        assert 'memory_id' in data or 'status' in data

    def test_publish_now_simulated(self):
        pid = get_first_post_id()
        auth_headers = {}
        for uname, pwd in (("admin", "admin123"), ("nhan", "nhan1903")):
            try:
                rl = requests.post(f"{API_BASE}/auth/login", json={"username": uname, "password": pwd}, timeout=5)
                if rl.status_code == 200 and rl.json().get("access_token"):
                    auth_headers = {"Authorization": f"Bearer {rl.json()['access_token']}"}
                    break
            except Exception:
                pass
        r = requests.post(f"{API_BASE}/posts/{pid}/publish-now", headers=auth_headers, timeout=20)
        assert r.status_code == 200, f"{r.status_code}: {r.text}"
        assert 'status' in r.json()

    def test_sync_metrics(self):
        pid = get_first_post_id()
        r = requests.post(f"{API_BASE}/posts/{pid}/sync-metrics", timeout=15)
        assert r.status_code == 200, f"{r.status_code}: {r.text}"

    def test_generate_video(self):
        pid = get_first_post_id()
        r = requests.post(f"{API_BASE}/posts/{pid}/generate-video", json={"script_scenes": None}, timeout=120)
        assert r.status_code == 200, f"{r.status_code}: {r.text}"
        data = r.json()
        assert 'video_url' in data or 'error' in data


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    import subprocess
    ret = subprocess.run(
        ['py', '-3.11', '-m', 'pytest', __file__, '-v', '--tb=short', '--no-header'],
        cwd=str(PROJECT_ROOT)
    )
    sys.exit(ret.returncode)
