"""
services/video/stt_provider.py — Speech-to-Text THẬT cho KOC Video Auditor (AuraAI v3.1 Phase 2A.7).

Thay thế hoàn toàn 5 đoạn văn bản gán cứng trong `koc_video_auditor.py` bằng:
- GeminiSTTProvider: trích xuất WAV mono 16kHz bằng FFmpeg, gọi Google Gemini Multimodal
  (`gemini-3.6-flash` cho bóc băng chính xác kèm mốc thời gian JSON + fallback `gemini-3.5-transcribe`).
- Khi thiếu `GEMINI_API_KEY` hoặc audio im lặng/lỗi provider:
  trả về trạng thái trung thực `status: "unavailable"` / `"no_speech"` — KHÔNG BAO GIỜ trả đoạn mẫu giả!
"""

import os
import re
import json
import wave
import base64
import logging
import subprocess
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
import numpy as np
import requests
import imageio_ffmpeg

logger = logging.getLogger("STTProvider")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _get_ffmpeg() -> str:
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def format_seconds_to_timestamp(sec: float) -> str:
    m = int(max(0.0, sec) // 60)
    s = int(max(0.0, sec) % 60)
    return f"{m:02d}:{s:02d}"


def extract_wav_16k_mono(input_media_path: str, output_wav_path: str) -> Dict[str, Any]:
    """Tách luồng âm thanh thành WAV mono 16kHz và đo năng lượng âm thanh (tránh bịa lời thoại trên video câm)."""
    ff = _get_ffmpeg()
    cmd = [
        ff, "-y",
        "-i", input_media_path,
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        output_wav_path,
    ]
    ff_timeout = int(os.getenv("FFMPEG_TIMEOUT_SEC", "120"))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=ff_timeout, creationflags=_NO_WINDOW)
    if proc.returncode != 0 or not os.path.exists(output_wav_path) or os.path.getsize(output_wav_path) <= 44:
        return {"has_audio": False, "duration_sec": 0.0, "rms": 0.0}

    try:
        with wave.open(output_wav_path, "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or 16000
            duration_sec = frames / float(rate)
            raw = wf.readframes(min(frames, rate * 180))  # tối đa 3 phút mẫu
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        rms = float(np.sqrt(np.mean(samples ** 2))) if len(samples) else 0.0
        return {"has_audio": duration_sec > 0.1, "duration_sec": round(duration_sec, 2), "rms": round(rms, 2)}
    except Exception as exc:
        logger.warning(f"Lỗi đọc WAV metadata: {exc}")
        return {"has_audio": False, "duration_sec": 0.0, "rms": 0.0}


def _parse_stt_json_segments(raw_text: str, total_duration: float) -> List[Dict[str, Any]]:
    """Parse JSON array các phân đoạn từ Gemini response, có fallback text thuần thành 1 segment."""
    clean = (raw_text or "").strip()
    if not clean or clean.upper() == "NO_SPEECH":
        return []

    # Tìm khối JSON array [...]
    match_block = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", clean)
    candidate = match_block.group(1).strip() if match_block else clean
    first_b = candidate.find("[")
    last_b = candidate.rfind("]")
    if first_b != -1 and last_b != -1 and last_b > first_b:
        try:
            parsed = json.loads(candidate[first_b:last_b + 1])
            if isinstance(parsed, list):
                segments = []
                for seg in parsed:
                    if not isinstance(seg, dict):
                        continue
                    txt = str(seg.get("text") or "").strip()
                    if not txt or txt.upper() == "NO_SPEECH":
                        continue
                    st = max(0.0, float(seg.get("start_sec", 0.0)))
                    en = max(st + 0.5, float(seg.get("end_sec", min(total_duration or (st + 5.0), st + 5.0))))
                    segments.append({
                        "start_sec": round(st, 2),
                        "end_sec": round(en, 2),
                        "timestamp_str": f"{format_seconds_to_timestamp(st)} - {format_seconds_to_timestamp(en)}",
                        "text": txt,
                    })
                return segments
        except Exception:
            pass

    # Fallback khi model trả text thuần (như gemini-3.5-transcribe)
    plain = re.sub(r"^```.*|```$", "", clean, flags=re.MULTILINE).strip()
    if plain and plain.upper() != "NO_SPEECH":
        dur = round(max(1.0, total_duration or 5.0), 2)
        return [{
            "start_sec": 0.0,
            "end_sec": dur,
            "timestamp_str": f"00:00 - {format_seconds_to_timestamp(dur)}",
            "text": plain,
        }]
    return []


class BaseSTTProvider(ABC):
    provider_id: str = "base_stt"

    def is_configured(self) -> bool:
        return True

    @abstractmethod
    def transcribe(self, wav_path: str, duration_sec: float = 0.0) -> Dict[str, Any]:
        pass


class GeminiSTTProvider(BaseSTTProvider):
    """
    Adapter Speech-to-Text thật dùng Google Gemini Multimodal (`gemini-3.6-flash` / `gemini-3.5-transcribe`).
    Đã kiểm chứng sống HTTP 200 nhận diện chính xác tiếng Việt có mốc giây.
    """

    provider_id = "gemini_stt"

    def __init__(self):
        self.timeout_sec = int(os.getenv("STT_TIMEOUT_SEC", "45"))

    def _get_api_key(self) -> str:
        return os.getenv("GEMINI_API_KEY", "").strip()

    def is_configured(self) -> bool:
        return bool(self._get_api_key())

    def transcribe(self, wav_path: str, duration_sec: float = 0.0) -> Dict[str, Any]:
        key = self._get_api_key()
        if not key:
            return {
                "success": False,
                "status": "unavailable",
                "provider": self.provider_id,
                "reason": "Chưa thể bóc băng giọng nói: thiếu biến môi trường GEMINI_API_KEY.",
                "segments": [],
            }

        if not os.path.exists(wav_path) or os.path.getsize(wav_path) <= 44:
            return {
                "success": False,
                "status": "no_audio",
                "provider": self.provider_id,
                "reason": "Video không có luồng âm thanh để bóc băng.",
                "segments": [],
            }

        with open(wav_path, "rb") as f:
            wav_bytes = f.read()

        # Giới hạn kích thước inlineData (~15MB)
        if len(wav_bytes) > 15 * 1024 * 1024:
            wav_bytes = wav_bytes[:15 * 1024 * 1024]

        wav_b64 = base64.b64encode(wav_bytes).decode("ascii")
        prompt_text = (
            "Hãy chép lại CHÍNH XÁC từng câu lời thoại (ưu tiên tiếng Việt, giữ nguyên từ ngữ gốc không tự sửa) "
            f"trong đoạn âm thanh dài khoảng {duration_sec:.1f} giây này. "
            "Nếu đoạn âm thanh không có tiếng người nói (chỉ có nhạc hoặc im lặng), trả về mảng JSON rỗng [].\n"
            'BẮT BUỘC trả về JSON array đúng định dạng: [{"start_sec": 0.0, "end_sec": 4.5, "text": "..."}]'
        )

        primary = os.getenv("GEMINI_STT_MODEL", "gemini-3-flash-preview").strip()
        models = [primary] + [
            m for m in ("gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3.5-transcribe")
            if m != primary
        ]

        last_err = None
        for model_name in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            payload = {
                "contents": [{
                    "parts": [
                        {"inlineData": {"mimeType": "audio/wav", "data": wav_b64}},
                        {"text": prompt_text},
                    ]
                }]
            }
            try:
                resp = requests.post(url, params={"key": key}, json=payload, timeout=self.timeout_sec)
                if resp.status_code == 200:
                    parts = (resp.json().get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                    raw_txt = " ".join(p.get("text", "") for p in parts).strip()
                    segments = _parse_stt_json_segments(raw_txt, total_duration=duration_sec)
                    return {
                        "success": True,
                        "status": "ok" if segments else "no_speech",
                        "provider": self.provider_id,
                        "model": model_name,
                        "segments": segments,
                        "reason": None if segments else "Không phát hiện lời thoại trong video.",
                    }
                last_err = f"{model_name} HTTP {resp.status_code}: {resp.text[:200]}"
            except Exception as exc:
                last_err = f"{model_name} error: {exc}"

        return {
            "success": False,
            "status": "unavailable",
            "provider": self.provider_id,
            "reason": f"Chưa thể bóc băng giọng nói ({last_err}).",
            "segments": [],
        }


class STTManager:
    """Quản lý STT thật; không bao giờ trả về bản bóc băng giả gán cứng."""

    def __init__(self, providers: Optional[List[BaseSTTProvider]] = None):
        self.providers = providers if providers is not None else [GeminiSTTProvider()]

    def transcribe_media(self, media_path: str, temp_wav_path: str) -> Dict[str, Any]:
        info = extract_wav_16k_mono(media_path, temp_wav_path)
        if not info.get("has_audio"):
            return {
                "success": True,
                "status": "no_audio",
                "provider": None,
                "duration_sec": 0.0,
                "reason": "Video không có luồng âm thanh (silent video).",
                "segments": [],
            }

        # Nếu năng lượng âm thanh gần bằng 0 (nhạc/tiếng câm hoàn toàn) -> không gọi AI tránh hallucinate
        if info.get("rms", 0.0) < 25.0:
            return {
                "success": True,
                "status": "no_speech",
                "provider": "energy_gate",
                "duration_sec": info["duration_sec"],
                "reason": "Âm thanh trong video quá nhỏ hoặc im lặng, không có lời thoại để kiểm duyệt.",
                "segments": [],
            }

        errors: List[str] = []
        for prov in self.providers:
            if not prov.is_configured():
                errors.append(f"{prov.provider_id}: chưa cấu hình API key")
                continue
            res = prov.transcribe(temp_wav_path, duration_sec=info["duration_sec"])
            if res.get("success"):
                res["duration_sec"] = info["duration_sec"]
                return res
            errors.append(res.get("reason") or f"{prov.provider_id} lỗi")

        return {
            "success": False,
            "status": "unavailable",
            "provider": None,
            "duration_sec": info["duration_sec"],
            "reason": "Chưa thể bóc băng giọng nói: " + (" | ".join(errors) if errors else "thiếu nhà cung cấp STT."),
            "segments": [],
        }


stt_manager = STTManager()
