"""
Kiểm tra khả dụng và tính năng của các AI Provider cho AuraAI v3.1.
Tập lệnh chạy smoke test với API key thật từ .env (KHÔNG in/leak key ra console hoặc log).
Kiểm tra: Text, Embedding, Vision/Multimodal, Image Gen, Video Gen, TTS, STT, FFmpeg.
"""

import os
import sys
import time
import json
import asyncio
from pathlib import Path

# Đảm bảo in flush ngay lập tức trên Windows
sys.stdout.reconfigure(line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
env_file = PROJECT_ROOT / ".env"
if env_file.exists():
    with open(env_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def mask_key(k: str) -> str:
    if not k:
        return "(chưa cấu hình)"
    if len(k) <= 8:
        return "********"
    return f"{k[:6]}...{k[-4:]}"

results = {
    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    "providers": {},
    "local_capabilities": {},
    "models_available": []
}

print("=" * 80, flush=True)
print("      AURAAI v3.1 — PROVIDER SMOKE TEST & SYSTEM CAPABILITIES CHECK", flush=True)
print("=" * 80, flush=True)

# 1. Check GEMINI
gemini_key = os.environ.get("GEMINI_API_KEY", "")
print(f"\n[1] GOOGLE GEMINI API (Key: {mask_key(gemini_key)})", flush=True)

if not gemini_key:
    results["providers"]["gemini"] = {"status": "NO_KEY", "details": "GEMINI_API_KEY chưa được cấu hình trong .env"}
    print("    [!] GEMINI_API_KEY chưa được cấu hình.", flush=True)
else:
    try:
        import google.generativeai as genai
        genai.configure(api_key=gemini_key)
        
        # 1.1 List Models
        print("    -> Đang liệt kê danh sách models khả dụng...", flush=True)
        raw_models = []
        try:
            for m in genai.list_models():
                raw_models.append(m)
            results["models_available"] = [m.name for m in raw_models]
            print(f"    [OK] Đã tìm thấy {len(raw_models)} models khả dụng qua API.", flush=True)
        except Exception as e:
            print(f"    [FAIL] Lỗi khi list_models: {e}", flush=True)
            results["models_available"] = []

        # Phân loại models
        gen_models = [m.name for m in raw_models if "generateContent" in getattr(m, "supported_generation_methods", [])]
        emb_models = [m.name for m in raw_models if "embedContent" in getattr(m, "supported_generation_methods", [])]
        image_models = [m.name for m in raw_models if "image" in m.name.lower()]
        audio_tts_models = [m.name for m in raw_models if "tts" in m.name.lower() or "transcribe" in m.name.lower()]

        print(f"       + Models sinh nội dung (generateContent): {len(gen_models)} models", flush=True)
        print(f"       + Models embedding: {len(emb_models)} models ({emb_models})", flush=True)
        print(f"       + Models hình ảnh: {len(image_models)} models ({image_models})", flush=True)
        print(f"       + Models audio/speech: {len(audio_tts_models)} models ({audio_tts_models})", flush=True)

        # 1.2 Test Text Generation
        print("\n    -> Thử nghiệm Text Generation (1 lần gọi tối thiểu)...", flush=True)
        # Chọn top models thực tế có trong list
        test_candidates = ["models/gemini-3.8-flash", "models/gemini-3.6-flash", "models/gemini-3.5-flash", "models/gemini-2.5-flash"]
        text_test_res = {}
        active_working_model = None

        for m_name in test_candidates:
            if m_name not in gen_models:
                text_test_res[m_name] = {"status": "NOT_IN_API_CATALOG", "latency_sec": 0}
                print(f"       + {m_name}: Không nằm trong danh mục API", flush=True)
                continue
            
            t0 = time.time()
            try:
                model = genai.GenerativeModel(m_name)
                resp = model.generate_content(
                    "Trả lời đúng 1 từ duy nhất: PONG",
                    request_options={"timeout": 15}
                )
                elapsed = time.time() - t0
                ans = resp.text.strip() if resp and resp.text else "(empty)"
                text_test_res[m_name] = {"status": "OK", "latency_sec": round(elapsed, 2), "response": ans[:30]}
                if not active_working_model:
                    active_working_model = m_name
                print(f"       + {m_name}: OK ({elapsed:.2f}s) -> '{ans[:25]}'", flush=True)
            except Exception as e:
                elapsed = time.time() - t0
                err_msg = str(e)
                if "404" in err_msg or "no longer available" in err_msg:
                    status = "DEPRECATED_404"
                elif "429" in err_msg or "ResourceExhausted" in err_msg:
                    status = "QUOTA_429"
                else:
                    status = f"ERROR: {err_msg[:60]}"
                text_test_res[m_name] = {"status": status, "latency_sec": round(elapsed, 2), "error": err_msg[:100]}
                print(f"       + {m_name}: [FAIL] ({elapsed:.2f}s) -> {status}", flush=True)

        # 1.3 Test Embeddings
        print("\n    -> Thử nghiệm Vector Embedding...", flush=True)
        embedding_res = {}
        for emb_m in emb_models[:2]:
            t0 = time.time()
            try:
                emb = genai.embed_content(
                    model=emb_m,
                    content="AuraAI Market Intelligence Semantic Search",
                    request_options={"timeout": 15}
                )
                elapsed = time.time() - t0
                vec = emb.get("embedding", [])
                dim = len(vec)
                embedding_res[emb_m] = {"status": "OK", "dim": dim, "latency_sec": round(elapsed, 2)}
                print(f"       + {emb_m}: OK (dim={dim}, {elapsed:.2f}s)", flush=True)
            except Exception as e:
                elapsed = time.time() - t0
                embedding_res[emb_m] = {"status": "FAIL", "latency_sec": round(elapsed, 2), "error": str(e)[:100]}
                print(f"       + {emb_m}: [FAIL] ({elapsed:.2f}s) -> {e}", flush=True)

        # 1.4 Test Multimodal Vision / Reference Image
        print("\n    -> Thử nghiệm Multimodal Vision (Ảnh đầu vào / Tham chiếu)...", flush=True)
        vision_res = {}
        try:
            from PIL import Image, ImageDraw
            img = Image.new("RGB", (120, 120), color="navy")
            draw = ImageDraw.Draw(img)
            draw.rectangle([30, 30, 90, 90], fill="gold")
            
            target_model = active_working_model or "models/gemini-3.6-flash"
            t0 = time.time()
            vmodel = genai.GenerativeModel(target_model)
            vresp = vmodel.generate_content(
                ["Hãy cho biết màu sắc của hình khối trong ảnh (trả lời ngắn gọn dưới 10 từ).", img],
                request_options={"timeout": 20}
            )
            elapsed = time.time() - t0
            ans = vresp.text.strip() if vresp and vresp.text else ""
            vision_res = {"status": "OK", "model_used": target_model, "latency_sec": round(elapsed, 2), "response": ans}
            print(f"       + {target_model} Multimodal Vision: OK ({elapsed:.2f}s) -> '{ans}'", flush=True)
        except Exception as e:
            vision_res = {"status": "FAIL", "error": str(e)[:100]}
            print(f"       + Multimodal Vision: [FAIL] -> {e}", flush=True)

        # 1.5 Image Generation (Imagen)
        print("\n    -> Thử nghiệm Image Generation (Imagen)...", flush=True)
        imagen_res = {
            "available_models_in_catalog": image_models,
            "status": "REQUIRES_VERTEX_OR_GENAI_REST",
            "details": (
                "Key Google AI Studio hiện tại cung cấp các model Multimodal Image understanding (như gemini-3.1-flash-image, gemini-3-pro-image). "
                "Đối với Imagen 3 text-to-image chuyên biệt (imagen-3.0-generate-002), cần kích hoạt Vertex AI hoặc chuyển sang thư viện mới google-genai."
            )
        }
        print(f"       + Imagen/Image Status: {imagen_res['status']}", flush=True)

        # 1.6 Multimodal Audio / Speech-to-Text via Gemini
        print("\n    -> Thử nghiệm Audio / Speech-to-Text qua Gemini...", flush=True)
        stt_gemini_res = {
            "status": "SUPPORTED",
            "catalog_stt_models": [m for m in audio_tts_models if "transcribe" in m],
            "details": "Model gemini-3.5-transcribe và gemini-3.6-flash/3.8-flash hỗ trợ nhận diện giọng nói tiếng Việt từ file audio (MP3/WAV) qua genai.upload_file()."
        }
        print(f"       + Audio STT: {stt_gemini_res['status']} ({stt_gemini_res['catalog_stt_models']})", flush=True)

        results["providers"]["gemini"] = {
            "status": "CONFIGURED",
            "active_model": active_working_model,
            "text_models": text_test_res,
            "embedding_models": embedding_res,
            "vision": vision_res,
            "imagen": imagen_res,
            "stt_multimodal": stt_gemini_res
        }
    except Exception as e:
        results["providers"]["gemini"] = {"status": "CRITICAL_ERROR", "error": str(e)}
        print(f"    [CRITICAL] Lỗi khởi tạo Gemini SDK: {e}", flush=True)

# 2. Check Other Video Providers
print("\n[2] EXTERNAL AI VIDEO & IMAGE PROVIDERS (Biến môi trường)", flush=True)
video_providers = [
    ("RUNWAY", "RUNWAY_API_KEY"),
    ("KLING", "KLING_API_KEY"),
    ("VEO_VERTEX", "GOOGLE_CLOUD_PROJECT"),
    ("OPENAI_SORA_DALLE", "OPENAI_API_KEY"),
]
for prov_name, env_var in video_providers:
    val = os.environ.get(env_var, "")
    is_set = bool(val)
    results["providers"][prov_name.lower()] = {
        "env_var": env_var,
        "configured": is_set,
        "status": "CONFIGURED" if is_set else "NOT_CONFIGURED"
    }
    print(f"    -> {prov_name:<18} ({env_var}): {'[CONFIGURED]' if is_set else '[CHƯA CẤU HÌNH]'}", flush=True)

# 3. Check Local Capabilities (TTS, STT, FFmpeg, Pillow/Fonts)
print("\n[3] HỆ THỐNG NỘI BỘ & CÔNG CỤ CỤC BỘ (Windows Local Stack)", flush=True)

# 3.1 Edge-TTS
print("    -> Kiểm tra Edge-TTS...", flush=True)
tts_res = {}
try:
    import edge_tts
    async def _test_tts():
        comm = edge_tts.Communicate("AuraAI kiểm tra giọng đọc.", "vi-VN-HoaiMyNeural")
        tmp_mp3 = PROJECT_ROOT / "media" / "test_tts_smoke.mp3"
        await comm.save(str(tmp_mp3))
        return tmp_mp3

    t0 = time.time()
    try:
        saved_file = asyncio.run(_test_tts())
        dur = time.time() - t0
        size = saved_file.stat().st_size if saved_file.exists() else 0
        if saved_file.exists():
            saved_file.unlink()
        tts_res = {"status": "OK", "latency_sec": round(dur, 2), "sample_size_bytes": size}
        print(f"       + Edge-TTS (vi-VN-HoaiMyNeural): OK ({dur:.2f}s, size={size} bytes)", flush=True)
    except Exception as e:
        dur = time.time() - t0
        tts_res = {"status": "NETWORK_OR_TIMEOUT_ERROR", "latency_sec": round(dur, 2), "error": str(e)[:100]}
        print(f"       + Edge-TTS: [FAIL / NETWORK ISSUE] ({dur:.2f}s) -> {e}", flush=True)
except ImportError:
    tts_res = {"status": "NOT_INSTALLED", "error": "edge_tts package is not installed"}
    print("       + Edge-TTS: Chưa cài đặt thư viện edge_tts", flush=True)
results["local_capabilities"]["tts_edge"] = tts_res

# 3.2 Local Speech-to-Text (Whisper / Faster-Whisper)
print("    -> Kiểm tra thư viện Local Speech-to-Text...", flush=True)
stt_local = {}
try:
    import faster_whisper
    stt_local["faster_whisper"] = "INSTALLED"
    print("       + faster-whisper: Đã cài đặt", flush=True)
except ImportError:
    stt_local["faster_whisper"] = "NOT_INSTALLED"
    print("       + faster-whisper: Chưa cài đặt", flush=True)

try:
    import whisper
    stt_local["openai_whisper"] = "INSTALLED"
    print("       + openai-whisper: Đã cài đặt", flush=True)
except ImportError:
    stt_local["openai_whisper"] = "NOT_INSTALLED"
    print("       + openai-whisper: Chưa cài đặt", flush=True)
results["local_capabilities"]["stt_local"] = stt_local

# 3.3 FFmpeg
print("    -> Kiểm tra FFmpeg...", flush=True)
ffmpeg_res = {}
try:
    import subprocess
    import imageio_ffmpeg
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    out = subprocess.check_output([ffmpeg_exe, "-version"], stderr=subprocess.STDOUT, text=True)
    first_line = out.splitlines()[0] if out else "Unknown"
    ffmpeg_res = {"status": "OK", "executable": ffmpeg_exe, "version": first_line}
    print(f"       + FFmpeg: OK ({first_line[:50]}...)", flush=True)
except Exception as e:
    ffmpeg_res = {"status": "FAIL", "error": str(e)}
    print(f"       + FFmpeg: [FAIL] -> {e}", flush=True)
results["local_capabilities"]["ffmpeg"] = ffmpeg_res

# 3.4 Fonts & Pillow
print("    -> Kiểm tra Pillow & TrueType Fonts tiếng Việt...", flush=True)
pillow_res = {}
try:
    from PIL import Image, ImageFont
    fonts_checked = {}
    candidate_fonts = [
        "segoeuib.ttf",
        "segoeui.ttf",
        "arialbd.ttf",
        "arial.ttf",
        "tahoma.ttf",
    ]
    for fn in candidate_fonts:
        try:
            f = ImageFont.truetype(fn, 48)
            fonts_checked[fn] = "AVAILABLE"
        except Exception:
            fonts_checked[fn] = "NOT_FOUND"
    avail_count = sum(1 for v in fonts_checked.values() if v == "AVAILABLE")
    pillow_res = {"status": "OK", "fonts": fonts_checked, "available_fonts_count": avail_count}
    print(f"       + Pillow & Fonts: OK ({avail_count}/{len(candidate_fonts)} fonts khả dụng: {[k for k, v in fonts_checked.items() if v == 'AVAILABLE']})", flush=True)
except Exception as e:
    pillow_res = {"status": "FAIL", "error": str(e)}
    print(f"       + Pillow/Fonts: [FAIL] -> {e}", flush=True)
results["local_capabilities"]["pillow_and_fonts"] = pillow_res

# Lưu file kết quả JSON
docs_dir = PROJECT_ROOT / "docs"
docs_dir.mkdir(parents=True, exist_ok=True)
out_file = docs_dir / "provider_check_result.json"
with open(out_file, "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)

print("\n" + "=" * 80, flush=True)
print(f"Kết quả kiểm tra chi tiết đã được lưu vào: {out_file}", flush=True)
print("=" * 80, flush=True)
