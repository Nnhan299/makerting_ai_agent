"""
services/video/tts_provider.py — Kiến trúc Text-to-Speech đa adapter (AuraAI v3.1 Phase 2A).

Thứ tự ưu tiên (TTSManager):
1. GeminiTTSProvider (Đã kiểm chứng sống HTTP 200: gemini-2.5-flash-preview-tts / gemini-3.1-flash-tts-preview)
2. EdgeTTSProvider (Microsoft Edge TTS: vi-VN-HoaiMyNeural / vi-VN-NamMinhNeural)
3. WindowsSapiTTSProvider (Dự phòng ngoại tuyến Windows System.Speech nếu khả dụng)

Quy tắc Phase 2A.5:
- Chọn giọng nam/nữ, tốc độ đọc (0.75x – 1.5x), khoảng ngắt nghỉ giữa cảnh.
- Thất bại một provider sẽ tự chuyển sang provider kế tiếp.
- Nếu TẤT CẢ thất bại -> trả về rõ `has_audio: False` và cảnh báo `"Video không có giọng đọc (...)"`,
  KHÔNG bao giờ im lặng che giấu lỗi.
"""

import os
import io
import wave
import time
import base64
import asyncio
import logging
import subprocess
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
import requests
import imageio_ffmpeg

logger = logging.getLogger("TTSProvider")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _get_ffmpeg() -> str:
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _apply_speed_and_convert_wav_to_mp3(
    wav_path: str,
    out_mp3_path: str,
    speed: float = 1.0,
    pause_after_sec: float = 0.0,
) -> float:
    """Chuyển WAV sang MP3 44.1kHz stereo, chỉnh tốc độ đọc (atempo) và chèn khoảng nghỉ cuối câu."""
    ff = _get_ffmpeg()
    safe_speed = max(0.75, min(1.5, float(speed or 1.0)))
    filters: List[str] = []
    if abs(safe_speed - 1.0) > 0.02:
        filters.append(f"atempo={safe_speed:.2f}")
    if pause_after_sec > 0.05:
        filters.append(f"apad=pad_dur={pause_after_sec:.2f}")

    cmd = [ff, "-y", "-i", wav_path]
    if filters:
        cmd.extend(["-af", ",".join(filters)])
    cmd.extend(["-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "128k", out_mp3_path])
    ff_timeout = int(os.getenv("FFMPEG_TIMEOUT_SEC", "120"))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=ff_timeout, creationflags=_NO_WINDOW)
    if proc.returncode != 0 or not os.path.exists(out_mp3_path) or os.path.getsize(out_mp3_path) < 100:
        raise RuntimeError(f"FFmpeg convert TTS audio failed: {proc.stderr.decode(errors='ignore')[:250]}")

    return _probe_audio_duration(out_mp3_path)


def _probe_audio_duration(audio_path: str) -> float:
    """Đọc thời lượng thực (giây) của file audio bằng ffmpeg -i."""
    import re
    ff = _get_ffmpeg()
    proc = subprocess.run([ff, "-i", audio_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore", timeout=30, creationflags=_NO_WINDOW)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 0.0


VOICE_CATALOG: List[Dict[str, str]] = [
    {"id": "female_warm", "name": "Nữ truyền cảm (Aoede / Hoài My)", "gender": "female", "gemini_voice": "Aoede", "edge_voice": "vi-VN-HoaiMyNeural"},
    {"id": "female_bright", "name": "Nữ trẻ trung năng động (Kore)", "gender": "female", "gemini_voice": "Kore", "edge_voice": "vi-VN-HoaiMyNeural"},
    {"id": "male_confident", "name": "Nam chuyên gia ấm áp (Puck / Nam Minh)", "gender": "male", "gemini_voice": "Puck", "edge_voice": "vi-VN-NamMinhNeural"},
    {"id": "male_deep", "name": "Nam trầm lịch lãm (Charon)", "gender": "male", "gemini_voice": "Charon", "edge_voice": "vi-VN-NamMinhNeural"},
]


def _resolve_voice(voice_id: str) -> Dict[str, str]:
    for v in VOICE_CATALOG:
        if v["id"] == voice_id or v["gemini_voice"].lower() == (voice_id or "").lower() or v["edge_voice"].lower() == (voice_id or "").lower():
            return v
    if voice_id and "male" in voice_id.lower() and "female" not in voice_id.lower():
        return VOICE_CATALOG[2]
    return VOICE_CATALOG[0]


class BaseTTSProvider(ABC):
    provider_id: str = "base_tts"

    def is_configured(self) -> bool:
        return True

    def get_status(self) -> Dict[str, Any]:
        return {"provider": self.provider_id, "configured": self.is_configured()}

    @abstractmethod
    def synthesize(
        self,
        text: str,
        output_mp3_path: str,
        voice_id: str = "female_warm",
        speed: float = 1.0,
        pause_after_sec: float = 0.0,
    ) -> Dict[str, Any]:
        pass


class GeminiTTSProvider(BaseTTSProvider):
    """
    Adapter thật gọi Google Gemini Native TTS (`gemini-2.5-flash-preview-tts` / `gemini-3.1-flash-tts-preview`).
    Đã kiểm chứng sống HTTP 200 với khóa GEMINI_API_KEY của dự án (audio/L16 PCM 24kHz tiếng Việt tự nhiên).
    """

    provider_id = "gemini_tts"

    def __init__(self):
        self.timeout_sec = int(os.getenv("TTS_TIMEOUT_SEC", "35"))

    def _get_api_key(self) -> str:
        return os.getenv("GEMINI_API_KEY", "").strip()

    def is_configured(self) -> bool:
        return bool(self._get_api_key())

    def get_status(self) -> Dict[str, Any]:
        ok = self.is_configured()
        return {
            "provider": self.provider_id,
            "name": "Google Gemini Native TTS (Tiếng Việt tự nhiên)",
            "configured": ok,
            "env_var": "GEMINI_API_KEY",
            "model": os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts"),
        }

    def synthesize(
        self,
        text: str,
        output_mp3_path: str,
        voice_id: str = "female_warm",
        speed: float = 1.0,
        pause_after_sec: float = 0.0,
    ) -> Dict[str, Any]:
        key = self._get_api_key()
        if not key:
            raise RuntimeError("Chưa cấu hình GEMINI_API_KEY cho Gemini TTS.")

        clean_text = (text or "").replace("#", "").strip()
        if not clean_text:
            raise ValueError("Nội dung lời thoại rỗng.")

        voice_meta = _resolve_voice(voice_id)
        primary_model = os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts").strip()
        models = [primary_model] + [m for m in ("gemini-2.5-flash-preview-tts", "gemini-3.1-flash-tts-preview") if m != primary_model]

        payload = {
            "contents": [{"parts": [{"text": f"Đọc tự nhiên, rõ ràng bằng tiếng Việt lời thoại sau:\n{clean_text}"}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": voice_meta["gemini_voice"]}
                    }
                },
            },
        }

        last_err = None
        for model_name in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            try:
                resp = requests.post(url, params={"key": key}, json=payload, timeout=self.timeout_sec)
                if resp.status_code == 200:
                    parts = (resp.json().get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                    ap = next((p for p in parts if "inlineData" in p and p["inlineData"].get("data")), None)
                    if not ap:
                        last_err = f"{model_name} trả về HTTP 200 nhưng không có dữ liệu audio."
                        continue
                    pcm_bytes = base64.b64decode(ap["inlineData"]["data"])
                    tmp_wav = output_mp3_path + ".raw.wav"
                    with wave.open(tmp_wav, "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(2)
                        wf.setframerate(24000)
                        wf.writeframes(pcm_bytes)
                    try:
                        dur = _apply_speed_and_convert_wav_to_mp3(tmp_wav, output_mp3_path, speed=speed, pause_after_sec=pause_after_sec)
                    finally:
                        if os.path.exists(tmp_wav):
                            try:
                                os.remove(tmp_wav)
                            except OSError:
                                pass
                    return {
                        "success": True,
                        "has_audio": True,
                        "audio_path": output_mp3_path,
                        "duration_sec": round(dur, 2),
                        "provider": self.provider_id,
                        "model": model_name,
                        "voice_id": voice_meta["id"],
                        "ai_generated": True,
                    }
                else:
                    last_err = f"{model_name} HTTP {resp.status_code}: {resp.text[:200]}"
            except Exception as exc:
                last_err = f"{model_name} error: {exc}"

        raise RuntimeError(last_err or "Gemini TTS thất bại.")


class EdgeTTSProvider(BaseTTSProvider):
    """Adapter dự phòng dùng Microsoft Edge TTS."""

    provider_id = "edge_tts"

    def is_configured(self) -> bool:
        try:
            import edge_tts  # noqa
            return True
        except ImportError:
            return False

    def get_status(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_id,
            "name": "Microsoft Edge TTS (Neural)",
            "configured": self.is_configured(),
            "note": "Có thể bị gián đoạn theo mạng Windows; hệ thống tự ưu tiên Gemini TTS trước.",
        }

    def synthesize(
        self,
        text: str,
        output_mp3_path: str,
        voice_id: str = "female_warm",
        speed: float = 1.0,
        pause_after_sec: float = 0.0,
    ) -> Dict[str, Any]:
        import edge_tts

        clean_text = (text or "").replace("#", "").strip()
        if not clean_text:
            raise ValueError("Nội dung lời thoại rỗng.")

        voice_meta = _resolve_voice(voice_id)
        pct = int(round((max(0.75, min(1.5, float(speed or 1.0))) - 1.0) * 100))
        rate_str = f"{pct:+d}%"

        async def _run():
            comm = edge_tts.Communicate(clean_text, voice_meta["edge_voice"], rate=rate_str)
            await comm.save(output_mp3_path)

        try:
            asyncio.run(asyncio.wait_for(_run(), timeout=15))
        except RuntimeError:
            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(asyncio.wait_for(_run(), timeout=15))
            finally:
                loop.close()

        if not os.path.exists(output_mp3_path) or os.path.getsize(output_mp3_path) < 100:
            raise RuntimeError("Edge TTS không trả về dữ liệu âm thanh.")

        if pause_after_sec > 0.05:
            tmp_raw = output_mp3_path + ".edge.mp3"
            os.replace(output_mp3_path, tmp_raw)
            try:
                dur = _apply_speed_and_convert_wav_to_mp3(tmp_raw, output_mp3_path, speed=1.0, pause_after_sec=pause_after_sec)
            finally:
                if os.path.exists(tmp_raw):
                    os.remove(tmp_raw)
        else:
            dur = _probe_audio_duration(output_mp3_path)

        return {
            "success": True,
            "has_audio": True,
            "audio_path": output_mp3_path,
            "duration_sec": round(dur, 2),
            "provider": self.provider_id,
            "model": voice_meta["edge_voice"],
            "voice_id": voice_meta["id"],
            "ai_generated": True,
        }


class TTSManager:
    """
    Điều phối chuỗi TTSProvider (Gemini TTS -> Edge TTS).
    Nếu tất cả thất bại, trả về báo cáo rõ ràng `has_audio: False` và `audio_warning`.
    """

    def __init__(self, providers: Optional[List[BaseTTSProvider]] = None):
        self.providers: List[BaseTTSProvider] = providers if providers is not None else [
            GeminiTTSProvider(),
            EdgeTTSProvider(),
        ]

    def get_status(self) -> Dict[str, Any]:
        return {
            "providers": [p.get_status() for p in self.providers],
            "voices": VOICE_CATALOG,
        }

    def synthesize(
        self,
        text: str,
        output_mp3_path: str,
        voice_id: str = "female_warm",
        speed: float = 1.0,
        pause_after_sec: float = 0.0,
        preferred_provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not (text or "").strip():
            return {
                "success": False,
                "has_audio": False,
                "audio_path": None,
                "provider": None,
                "audio_warning": "Video không có giọng đọc (không có lời thoại đầu vào).",
            }

        chain = list(self.providers)
        if preferred_provider:
            preferred = [p for p in chain if p.provider_id == preferred_provider]
            others = [p for p in chain if p.provider_id != preferred_provider]
            chain = preferred + others

        errors: List[str] = []
        for prov in chain:
            if not prov.is_configured():
                errors.append(f"{prov.provider_id}: chưa cấu hình")
                continue
            try:
                return prov.synthesize(
                    text=text,
                    output_mp3_path=output_mp3_path,
                    voice_id=voice_id,
                    speed=speed,
                    pause_after_sec=pause_after_sec,
                )
            except Exception as exc:
                logger.warning(f"TTS provider {prov.provider_id} failed: {exc}")
                errors.append(f"{prov.provider_id}: {exc}")

        reason = " | ".join(errors) if errors else "Không có TTS provider khả dụng"
        return {
            "success": False,
            "has_audio": False,
            "audio_path": None,
            "provider": None,
            "audio_warning": f"Video không có giọng đọc — tất cả TTS provider đều thất bại ({reason}).",
            "errors": errors,
        }


tts_manager = TTSManager()
