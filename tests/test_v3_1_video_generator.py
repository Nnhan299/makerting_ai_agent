"""
Test suite for Phase 2: AI Video Generator (Phase 2A & 2B) + Real KOC STT (AuraAI v3.1).

Kiểm chứng toàn bộ tiêu chí nghiệm thu đo được của Phase 2:
1. Từ >= 3 ảnh thật, dựng được video 30 giây, 6 cảnh; probe xác nhận: 1080x1920, H.264, AAC, 30 ± 1s, có chuyển động thật (Ken Burns).
2. File SRT khớp chính xác thời lượng từng cảnh; phụ đề nằm chặt trong vùng an toàn TikTok/Reels (lề phải >=15%, lề dưới >=18%).
3. Render lại riêng 1 cảnh KHÔNG làm hỏng hoặc render lại 5 cảnh còn lại (đối chiếu file hash).
4. Từ chối dựng video chữ trên nền màu khi cảnh thiếu hình thật (`MISSING_SCENE_MEDIA`).
5. Hỗ trợ đủ 3 tỷ lệ `9:16` (1080x1920), `1:1` (1080x1080), `4:5` (1080x1350).
6. TTS đa adapter fallback + cảnh báo rõ "Video không có giọng đọc" nếu tất cả thất bại.
7. Brand Auditor chặn từ cấm trong lời thoại / phụ đề / CTA cuối.
8. KOC Auditor STT thật: thiếu key trả `stt_status="unavailable"` và `transcript_segments=[]` (không còn 5 đoạn gán cứng).
9. Phase 2B Video AI Provider (Runway/Veo/Kling): kiểm tra trạng thái, ước tính chi phí, thiếu key trả HTTP 503 rõ ràng, hủy job, schema SQLite + PG.
10. Live test (`RUN_LIVE_PROVIDER_TESTS=1`): sinh 2 video nói tiếng Việt khác nhau bằng Gemini TTS thật -> KOC Auditor bóc băng bằng Gemini STT thật ra 2 bản transcript khác nhau và bắt đúng lỗi vi phạm!
"""

import os
import io
import wave
import hashlib
import sqlite3
import tempfile
import subprocess
import pytest
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient

from api_server import app
from services.video.short_video_producer import (
    MEDIA_ROOT,
    TEMP_DIR,
    probe_video_metadata,
    compute_video_motion_score,
    get_subtitle_safe_zone,
    get_ffmpeg_binary,
)
from services.video.tts_provider import BaseTTSProvider, TTSManager, GeminiTTSProvider
from services.video.koc_video_auditor import audit_koc_video
from services.video.video_ai_provider import video_ai_manager


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    """Cô lập DB test Phase 2 sang SQLite tạm để không làm tràn hạn mức ngày PG16 cục bộ."""
    import api_server
    import database.connection as db_conn_mod
    import database.models as db_models

    db_file = tmp_path_factory.mktemp("phase2_vid_db") / "video_test.db"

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


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _create_patterned_real_image_bytes(seed: int = 0, w: int = 1080, h: int = 1920) -> bytes:
    """Tạo ảnh PNG nhiều họa tiết độ tương phản cao (để kiểm tra chuyển động Ken Burns zoompan rõ rệt)."""
    palettes = [
        ((28, 45, 78), (240, 180, 90), (255, 255, 255)),
        ((42, 74, 62), (220, 120, 140), (245, 240, 220)),
        ((72, 32, 68), (95, 200, 230), (250, 230, 170)),
        ((25, 58, 92), (235, 110, 80), (230, 245, 255)),
    ]
    c1, c2, c3 = palettes[seed % len(palettes)]
    img = Image.new("RGB", (w, h), color=c1)
    draw = ImageDraw.Draw(img)
    # Vẽ nhiều khối hình học tương phản khắp khung hình để chuyển động zoom/pan thay đổi pixel rõ rệt
    step = 120
    for y in range(0, h, step):
        for x in range(0, w, step):
            if ((x // step) + (y // step) + seed) % 2 == 0:
                draw.ellipse([x + 15, y + 15, x + step - 15, y + step - 15], fill=c2, outline=c3, width=4)
            else:
                draw.rectangle([x + 25, y + 25, x + step - 25, y + step - 25], outline=c3, width=5)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


class TestPhase2AVideoAssembly30s6Scenes:
    """Kiểm chứng tiêu chí cốt lõi Phase 2A: 30s, 6 cảnh từ >=3 ảnh thật, H.264+AAC, Ken Burns, SRT, Safe Zone, Re-render 1 cảnh."""

    def test_30s_6_scenes_assembly_probe_motion_srt_and_single_scene_rerender(self, client):
        # 1. Upload 3 ảnh thật khác nhau vào Video Studio
        uploaded_urls = []
        for i in range(3):
            img_bytes = _create_patterned_real_image_bytes(seed=i)
            res = client.post(
                "/api/videos/upload-media",
                files={"file": (f"scene_photo_{i}.png", img_bytes, "image/png")},
                data={"media_kind": "scene_media"},
            )
            assert res.status_code == 200, res.text
            uploaded_urls.append(res.json()["file_url"])

        # 2. Tạo kịch bản 6 cảnh, mỗi cảnh 5.0s = tổng 30.0s
        motions = ["zoom_in", "pan_right", "zoom_out", "pan_left", "zoom_pan", "zoom_in"]
        scenes = []
        for idx in range(6):
            scenes.append({
                "scene_id": f"s{idx + 1}",
                "scene_index": idx + 1,
                "stage_label": f"Cảnh #{idx + 1}",
                "visual_text": f"Điểm nhấn sản phẩm phần #{idx + 1}",
                "subtitle_text": f"Phụ đề an toàn cho phân cảnh thứ {idx + 1} của chiến dịch",
                "voiceover_text": f"Lời thoại giới thiệu tự nhiên cho phân cảnh thứ {idx + 1}.",
                "camera_motion": motions[idx],
                "duration_sec": 5.0,
                "transition": "fade",
                "media_url": uploaded_urls[idx % 3],
                "media_type": "image",
            })

        proj_key = "test_phase2_30s_6scenes"
        assemble_res = client.post("/api/videos/assemble", json={
            "project_key": proj_key,
            "aspect_ratio": "9:16",
            "enable_tts": False,  # Test offline không gọi mạng
            "burn_subtitles": True,
            "cta_end_text": "Khám phá ngay hôm nay",
            "require_real_media": True,
            "scenes": scenes,
        })
        assert assemble_res.status_code == 200, f"Assemble failed: {assemble_res.text}"
        data = assemble_res.json()
        assert data["success"] is True
        assert data["job_id"] is not None
        assert data["scenes_count"] == 6
        assert data["audio_warning"] is not None  # Minh bạch khi không có giọng đọc

        # 3. Kiểm tra bằng probe: 1080x1920, H.264, có luồng audio AAC, thời lượng 30 ± 1 giây
        video_path = data["video_path"]
        assert os.path.exists(video_path)
        probe = probe_video_metadata(video_path)
        assert probe["width"] == 1080, f"Width sai: {probe}"
        assert probe["height"] == 1920, f"Height sai: {probe}"
        assert probe["video_codec"] == "h264", f"Codec video sai: {probe}"
        assert probe["has_audio_stream"] is True and probe["audio_codec"] == "aac", f"Audio AAC sai: {probe}"
        assert 29.0 <= probe["duration_sec"] <= 31.0, f"Thời lượng không nằm trong 30±1s: {probe}"

        # 4. Kiểm tra chuyển động thật (Ken Burns không phải khung hình tĩnh)
        motion_score = compute_video_motion_score(video_path, t1=0.4, t2=2.8)
        assert motion_score > 1.0, f"Video không có chuyển động thật! motion_score={motion_score}"

        # 5. Kiểm tra file SRT khớp chính xác thời lượng 6 cảnh
        srt_path = data["srt_path"]
        assert os.path.exists(srt_path)
        with open(srt_path, "r", encoding="utf-8") as f:
            srt_content = f.read()
        assert "00:00:00,000 --> 00:00:05,000" in srt_content
        assert "00:00:25,000 --> 00:00:30,000" in srt_content
        assert "Phụ đề an toàn cho phân cảnh thứ 6" in srt_content

        # 6. Kiểm tra vùng an toàn phụ đề TikTok/Reels (lề phải >=15%, lề dưới >=18%)
        sz = data["safe_zone"]
        assert sz["margin_right_px"] >= int(1080 * 0.15)
        assert sz["margin_bottom_px"] >= int(1920 * 0.18)
        for sc_meta in data["scene_clips"]:
            sb = sc_meta["subtitle_box"]
            assert sb is not None
            assert sb[2] <= sz["right"] and sb[3] <= sz["bottom"]

        # 7. Kiểm tra RENDER LẠI RIÊNG 1 CẢNH (Cảnh #3, index=2) không làm hỏng / không render lại 5 cảnh khác
        hashes_before = {i: _file_sha256(m["clip_path"]) for i, m in enumerate(data["scene_clips"])}
        scenes[2]["subtitle_text"] = "Nội dung phụ đề CẢNH 3 đã được chỉnh sửa độc lập"

        rerender_res = client.post("/api/videos/assemble", json={
            "project_key": proj_key,
            "aspect_ratio": "9:16",
            "enable_tts": False,
            "burn_subtitles": True,
            "require_real_media": True,
            "rerender_only_scene_index": 2,
            "scenes": scenes,
        })
        assert rerender_res.status_code == 200, rerender_res.text
        rdata = rerender_res.json()
        for i, m in enumerate(rdata["scene_clips"]):
            h_after = _file_sha256(m["clip_path"])
            if i == 2:
                assert not m.get("reused_cache"), "Cảnh 3 phải được render mới"
                assert h_after != hashes_before[2], "File cảnh 3 phải thay đổi sau khi sửa phụ đề"
            else:
                assert m.get("reused_cache") is True, f"Cảnh {i+1} phải dùng lại cache"
                assert h_after == hashes_before[i], f"Cảnh {i+1} bị thay đổi ngoài ý muốn!"

        probe_after = probe_video_metadata(rdata["video_path"])
        assert 29.0 <= probe_after["duration_sec"] <= 31.0


class TestPhase2AGuardsTemplatesAndRatios:
    """Kiểm chứng từ chối dựng chữ-trên-nền-màu, hỗ trợ 1:1 & 4:5, Brand Auditor, script 3-10 cảnh."""

    def test_refuses_missing_scene_media_when_require_real_media_true(self, client):
        res = client.post("/api/videos/assemble", json={
            "aspect_ratio": "9:16",
            "enable_tts": False,
            "require_real_media": True,
            "scenes": [
                {"scene_id": "s1", "visual_text": "Hook", "duration_sec": 3.0},
                {"scene_id": "s2", "visual_text": "Body", "duration_sec": 3.0},
            ],
        })
        assert res.status_code == 400
        detail = res.json()["detail"]
        assert detail["error_code"] == "MISSING_SCENE_MEDIA"
        assert detail["missing_scene_indices"] == [1, 2]

    def test_brand_auditor_blocks_forbidden_words_in_video_script(self, client):
        res = client.post("/api/videos/assemble", json={
            "aspect_ratio": "9:16",
            "enable_tts": False,
            "require_real_media": False,
            "scenes": [
                {"scene_id": "s1", "voiceover_text": "Cam kết 100% trị dứt điểm nám da", "duration_sec": 3.0}
            ],
        })
        assert res.status_code == 400
        assert res.json()["detail"]["code"] == "BRAND_COMPLIANCE_BLOCKED"

    def test_aspect_ratios_1_1_and_4_5(self, client):
        img_bytes = _create_patterned_real_image_bytes(seed=1, w=1080, h=1080)
        up = client.post(
            "/api/videos/upload-media",
            files={"file": ("square.png", img_bytes, "image/png")},
            data={"media_kind": "scene_media"},
        )
        assert up.status_code == 200
        url = up.json()["file_url"]

        for ratio, exp_w, exp_h in [("1:1", 1080, 1080), ("4:5", 1080, 1350)]:
            res = client.post("/api/videos/assemble", json={
                "project_key": f"test_ratio_{ratio.replace(':', '_')}",
                "aspect_ratio": ratio,
                "enable_tts": False,
                "require_real_media": True,
                "scenes": [
                    {"scene_id": "a1", "subtitle_text": f"Tỷ lệ {ratio}", "duration_sec": 2.0, "media_url": url, "transition": "none"}
                ],
            })
            assert res.status_code == 200, res.text
            probe = probe_video_metadata(res.json()["video_path"])
            assert (probe["width"], probe["height"]) == (exp_w, exp_h)

    def test_templates_and_script_generator_3_to_10_scenes(self, client):
        t_res = client.get("/api/videos/templates")
        assert t_res.status_code == 200
        tdata = t_res.json()
        assert len(tdata["templates"]) >= 5
        assert tdata["durations"] == [15, 30, 45, 60, 90]
        assert "video_ai" in tdata and "tts" in tdata

        sc_res = client.post("/api/videos/script", json={
            "product_name": "PureGlow Serum B5",
            "industry": "cosmetics",
            "template_id": "skincare_routine",
            "target_duration_sec": 30,
        })
        assert sc_res.status_code == 200
        scenes = sc_res.json()["script_scenes"]
        assert 3 <= len(scenes) <= 10
        assert len(scenes) == 6
        for sc in scenes:
            assert sc.get("visual_prompt") and len(sc["visual_prompt"]) > 15
            assert sc.get("camera_motion") in ("zoom_in", "zoom_out", "pan_left", "pan_right", "zoom_pan")


class TestTTSManagerAndKOCRealSTT:
    """Kiểm chứng TTS đa adapter + cảnh báo thiếu giọng đọc, và KOC STT trung thực không gán cứng."""

    def test_tts_manager_fallback_and_honest_no_audio_warning(self, tmp_path):
        class BrokenTTS(BaseTTSProvider):
            provider_id = "broken_tts"
            def synthesize(self, text, output_mp3_path, **kw):
                raise RuntimeError("Network blocked")

        class StubOkTTS(BaseTTSProvider):
            provider_id = "stub_ok_tts"
            def synthesize(self, text, output_mp3_path, **kw):
                with open(output_mp3_path, "wb") as f:
                    f.write(b"ID3" + b"\x00" * 500)
                return {"success": True, "has_audio": True, "audio_path": output_mp3_path, "provider": self.provider_id}

        # 1. Fallback từ BrokenTTS -> StubOkTTS thành công
        mgr_ok = TTSManager(providers=[BrokenTTS(), StubOkTTS()])
        out1 = str(tmp_path / "ok.mp3")
        r1 = mgr_ok.synthesize("Xin chào", out1)
        assert r1["has_audio"] is True and r1["provider"] == "stub_ok_tts"

        # 2. Tất cả TTS thất bại -> báo rõ "Video không có giọng đọc"
        mgr_fail = TTSManager(providers=[BrokenTTS()])
        out2 = str(tmp_path / "fail.mp3")
        r2 = mgr_fail.synthesize("Xin chào", out2)
        assert r2["has_audio"] is False
        assert "không có giọng đọc" in r2["audio_warning"].lower()

    def test_koc_auditor_no_hardcoded_segments_when_stt_unavailable(self, monkeypatch, tmp_path):
        # Tạo 1 file WAV có tín hiệu âm thanh thật (440Hz tone) nhưng KHÔNG có GEMINI_API_KEY
        monkeypatch.setenv("GEMINI_API_KEY", "")
        import math, struct
        wav_p = str(tmp_path / "sample_speech.wav")
        with wave.open(wav_p, "wb") as wf:
            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000)
            samples = [int(6000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(16000)]
            wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))

        report = audit_koc_video(wav_p, campaign_id=1)
        assert report["stt_status"] == "unavailable"
        assert report["transcript_segments"] == [], "KHÔNG được trả về 5 đoạn mẫu gán cứng khi thiếu STT provider!"
        assert "chưa thể bóc băng" in report["summary"].lower() or "gemini_api_key" in report["summary"].lower()


class TestPhase2BVideoAIAndSQLiteMigration:
    """Kiểm chứng Phase 2B (Runway/Veo/Kling), ước tính chi phí, thiếu key báo 503, hủy job, SQLite CRUD."""

    def test_phase2b_missing_keys_honest_503_cost_and_cancel(self, client, monkeypatch):
        monkeypatch.setenv("RUNWAY_API_KEY", "")
        monkeypatch.setenv("KLING_API_KEY", "")
        monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "")

        est = video_ai_manager.estimate_cost("runway", 5.0)
        assert est["cost_estimate_usd"] == 0.25 and est["configured"] is False

        res = client.post("/api/videos/ai-clip", json={
            "provider": "runway",
            "prompt": "Luxury serum bottle rotating on crystal water",
            "duration_sec": 5.0,
            "aspect_ratio": "9:16",
        })
        assert res.status_code == 503
        detail = res.json()["detail"]
        assert detail["code"] == "NOT_CONFIGURED"
        assert detail["missing_env_var"] == "RUNWAY_API_KEY"
        assert detail["recommended_mode"] == "assembly_2a"

        # Kiểm tra job failed đã được lưu và có thể query qua GET /api/videos/jobs/{id}
        job_id = detail["job_id"]
        j_res = client.get(f"/api/videos/jobs/{job_id}")
        assert j_res.status_code == 200
        assert j_res.json()["status"] == "failed"

        # Test hủy 1 job đang running
        from database.connection import get_connection
        from database import crud
        conn = get_connection()
        try:
            running_id = crud.create_video_generation_job(conn, provider="runway", mode="ai_video_2b", status="running")
        finally:
            conn.close()
        c_res = client.post(f"/api/videos/jobs/{running_id}/cancel")
        assert c_res.status_code == 200
        assert c_res.json()["status"] == "cancelled"

    def test_sqlite_video_jobs_migration_and_crud(self):
        from database.models import SQLITE_CAMPAIGNS_TABLE, SQLITE_CAMPAIGN_POSTS_TABLE, SQLITE_VIDEO_JOBS_TABLE
        from database import crud

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            db_path = tf.name
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            conn.executescript(SQLITE_CAMPAIGNS_TABLE + SQLITE_CAMPAIGN_POSTS_TABLE + SQLITE_VIDEO_JOBS_TABLE)
            jid = crud.create_video_generation_job(
                conn, provider="ffmpeg_2a", mode="assembly_2a", owner_id="u1",
                aspect_ratio="9:16", duration_target_sec=30.0, status="running",
            )
            assert jid >= 1
            assert crud.count_today_video_jobs(conn, owner_id="u1") == 1
            crud.update_video_generation_job(
                conn, jid, "succeeded",
                output_video_url="/media/generated_videos/x.mp4",
                output_srt_url="/media/generated_videos/x.srt",
                audio_status="voiceover+gemini_tts",
                duration_ms=3200,
            )
            job = crud.get_video_generation_job(conn, jid)
            assert job["status"] == "succeeded" and job["output_srt_url"].endswith(".srt")
            conn.close()
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_PROVIDER_TESTS") != "1",
    reason="Live provider tests chi chay khi bat RUN_LIVE_PROVIDER_TESTS=1 (Quy tac A3.18)",
)
class TestLivePhase2TTSAndKOCRealSTT:
    """
    Kiểm chứng LIVE thật với GEMINI_API_KEY:
    1. Tạo 2 video có 2 lời thoại tiếng Việt KHÁC NHAU bằng Gemini TTS thật.
    2. Chạy KOC Video Auditor (Gemini STT thật) lên cả 2 video ->
       xác nhận 2 bản bóc băng KHÁC NHAU hoàn toàn và video có câu vi phạm bị bắt đúng lỗi!
    """

    def test_live_two_different_spoken_videos_produce_different_real_transcripts(self, tmp_path):
        from dotenv import load_dotenv
        load_dotenv(".env", override=True)

        tts = GeminiTTSProvider()
        assert tts.is_configured()
        ff = get_ffmpeg_binary()

        # Tạo 2 clip video thật kèm giọng nói tiếng Việt khác nhau
        a1_mp3 = str(tmp_path / "speech_clean.mp3")
        a2_mp3 = str(tmp_path / "speech_violation.mp3")
        tts.synthesize("Xin chào mọi người, hôm nay mình chia sẻ trải nghiệm dịu nhẹ cùng tinh chất dưỡng ẩm hàng ngày.", a1_mp3, voice_id="female_warm")
        tts.synthesize("Sản phẩm này cam kết 100 phần trăm trị dứt điểm mọi vết thâm nám và là sản phẩm tốt nhất số một Việt Nam.", a2_mp3, voice_id="male_confident")

        vid1 = str(tmp_path / "koc_clean.mp4")
        vid2 = str(tmp_path / "koc_violation.mp4")
        for mp3_p, vid_p in [(a1_mp3, vid1), (a2_mp3, vid2)]:
            subprocess.run(
                [ff, "-y", "-f", "lavfi", "-i", "color=c=0x1e293b:s=360x640:d=6", "-i", mp3_p,
                 "-c:v", "libx264", "-c:a", "aac", "-shortest", vid_p],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
            )

        rep1 = audit_koc_video(vid1, campaign_id=1)
        rep2 = audit_koc_video(vid2, campaign_id=1)

        assert rep1["stt_status"] == "ok" and len(rep1["transcript_segments"]) >= 1
        assert rep2["stt_status"] == "ok" and len(rep2["transcript_segments"]) >= 1

        txt1 = " ".join(s["text"] for s in rep1["transcript_segments"]).lower()
        txt2 = " ".join(s["text"] for s in rep2["transcript_segments"]).lower()
        assert txt1 != txt2, f"Hai video nói khác nhau nhưng STT giống nhau! txt1={txt1}"
        assert any(kw in txt2 for kw in ("100", "dứt điểm", "tốt nhất", "số một", "số 1")), f"STT không nghe đúng lời vi phạm: {txt2}"
        assert rep2["total_violations"] >= 1, f"KOC Auditor phải bắt được vi phạm trên video 2: {rep2}"
        assert rep1["compliance_score"] > rep2["compliance_score"]
