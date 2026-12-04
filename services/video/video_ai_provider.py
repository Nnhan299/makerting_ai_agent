"""
services/video/video_ai_provider.py — Kiến trúc Video AI Provider đa adapter (AuraAI v3.1 Phase 2B).

Thiết kế theo tài liệu API chính thức đã tra cứu ở Phase 0 (`docs/V3_1_AUDIT.md`):
- BaseVideoProvider (Lớp trừu tượng)
- VeoVideoProvider: Google Vertex AI Veo (`veo-2.0-generate-001` / `veo-3.1-generate-001`), Async LRO polling,
  thời lượng 4/6/8s, tỷ lệ 16:9 / 9:16 / 1:1, ước tính ~$0.40/s (Standard) / ~$0.05/s (Fast).
- RunwayVideoProvider: Runway Developer API (`https://api.dev.runwayml.com/v1/tasks`, `gen3a_turbo`),
  thời lượng 5/10s, tỷ lệ 16:9 / 9:16, hỗ trợ hủy task `DELETE /v1/tasks/{id}`, ước tính ~$0.05/s.
- KlingVideoProvider: Kling Open Platform (`/v1/videos/text2video` & `/v1/videos/image2video`),
  thời lượng 5/10s, tỷ lệ 9:16 / 16:9 / 1:1, ước tính ~$0.07/s.
- VideoProviderManager: ước tính chi phí trước khi chạy, quản lý cấu hình thật, giới hạn đồng thời, hủy job.

Quy tắc trung thực A3.6–A3.8: KHÔNG có mock ở production path; thiếu key báo rõ tên biến môi trường và
khuyên chuyển sang chế độ dựng Phase 2A (FFmpeg + ảnh thật Cloudflare FLUX).
"""

import os
import time
import json
import hmac
import hashlib
import base64
import logging
import threading
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
import requests

logger = logging.getLogger("VideoAIProvider")


def _detect_image_mime(image_path: str) -> str:
    """Nhận diện đúng MIME type thực tế (magic-bytes) cho ảnh đầu vào image-to-video."""
    try:
        with open(image_path, "rb") as f:
            head = f.read(16)
        if head.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            return "image/webp"
    except OSError:
        pass
    ext = os.path.splitext(image_path or "")[1].lower()
    if ext in (".jpg", ".jpeg"):
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    return "image/png"


def _build_kling_hs256_jwt(access_key: str, secret_key: str, ttl_sec: int = 1800) -> str:
    """Tạo JWT chuẩn HMAC-SHA256 theo tài liệu chính thức Kling Open Platform (AccessKey + SecretKey)."""
    def _b64u(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    now = int(time.time())
    hdr = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    pld = _b64u(json.dumps({"iss": access_key, "exp": now + ttl_sec, "nbf": now - 5}, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret_key.encode("utf-8"), f"{hdr}.{pld}".encode("ascii"), hashlib.sha256).digest()
    return f"{hdr}.{pld}.{_b64u(sig)}"

MEDIA_ROOT = os.getenv("MEDIA_DIR", "media")
AI_CLIPS_DIR = os.path.join(MEDIA_ROOT, "generated_videos", "ai_clips")
os.makedirs(AI_CLIPS_DIR, exist_ok=True)


class VideoProviderError(Exception):
    def __init__(self, message: str, code: str = "VIDEO_PROVIDER_ERROR", provider: str = "unknown", http_status: int = 502):
        super().__init__(message)
        self.message = message
        self.code = code
        self.provider = provider
        self.http_status = http_status


class VideoProviderNotConfiguredError(VideoProviderError):
    def __init__(self, provider: str, env_var: str, message: Optional[str] = None):
        msg = message or f"Chưa cấu hình biến môi trường {env_var} cho {provider}. Hãy dùng chế độ dựng Phase 2A (ảnh thật + FFmpeg) hoặc thêm API key."
        super().__init__(msg, code="NOT_CONFIGURED", provider=provider, http_status=503)
        self.env_var = env_var


class BaseVideoProvider(ABC):
    provider_id: str = "base_video"
    display_name: str = "Base Video AI"
    supported_durations: List[int] = [5]
    supported_aspect_ratios: List[str] = ["9:16", "16:9"]
    cost_per_sec_usd: float = 0.05
    supports_cancel: bool = False

    def is_configured(self) -> bool:
        return False

    def normalize_duration(self, requested_sec: float) -> int:
        return min(self.supported_durations, key=lambda d: abs(d - float(requested_sec or 5)))

    def estimate_cost(self, duration_sec: float) -> float:
        norm = self.normalize_duration(duration_sec)
        return round(norm * self.cost_per_sec_usd, 3)

    def get_status(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_id,
            "name": self.display_name,
            "configured": self.is_configured(),
            "supported_durations": self.supported_durations,
            "supported_aspect_ratios": self.supported_aspect_ratios,
            "cost_per_sec_usd": self.cost_per_sec_usd,
            "supports_cancel": self.supports_cancel,
        }

    @abstractmethod
    def submit_and_poll(
        self,
        prompt: str,
        duration_sec: float = 5.0,
        aspect_ratio: str = "9:16",
        image_path: Optional[str] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        pass

    def cancel_remote_task(self, remote_task_id: str) -> bool:
        return False


class RunwayVideoProvider(BaseVideoProvider):
    """Runway Developer API (Gen-4 Turbo / Gen-3 Alpha Turbo) — POST /v1/tasks + Polling + DELETE cancel."""

    provider_id = "runway"
    display_name = "Runway Gen-4 Turbo"
    supported_durations = [5, 10]
    supported_aspect_ratios = ["9:16", "16:9"]
    cost_per_sec_usd = 0.05
    supports_cancel = True

    def _get_api_key(self) -> str:
        return (os.getenv("RUNWAY_API_KEY") or os.getenv("RUNWAYML_API_SECRET") or "").strip()

    def is_configured(self) -> bool:
        return bool(self._get_api_key())

    def get_status(self) -> Dict[str, Any]:
        st = super().get_status()
        st["env_var"] = "RUNWAY_API_KEY"
        st["model"] = os.getenv("RUNWAY_MODEL", "gen4_turbo")
        st["note"] = "Sẵn sàng tạo clip image-to-video / text-to-video (~$0.05/giây)." if st["configured"] else "Chưa cấu hình RUNWAY_API_KEY trong .env."
        return st

    def cancel_remote_task(self, remote_task_id: str) -> bool:
        key = self._get_api_key()
        if not key or not remote_task_id:
            return False
        try:
            r = requests.delete(
                f"https://api.dev.runwayml.com/v1/tasks/{remote_task_id}",
                headers={"Authorization": f"Bearer {key}", "X-Runway-Version": "2024-09-13"},
                timeout=15,
            )
            return r.status_code in (200, 204)
        except Exception:
            return False

    def submit_and_poll(
        self,
        prompt: str,
        duration_sec: float = 5.0,
        aspect_ratio: str = "9:16",
        image_path: Optional[str] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        key = self._get_api_key()
        if not key:
            raise VideoProviderNotConfiguredError(self.provider_id, "RUNWAY_API_KEY")

        norm_dur = self.normalize_duration(duration_sec)
        ratio_map = {"9:16": "768:1280", "16:9": "1280:768"}
        if aspect_ratio not in ratio_map:
            ratio_str = "768:1280"
        else:
            ratio_str = ratio_map[aspect_ratio]

        model = os.getenv("RUNWAY_MODEL", "gen4_turbo")
        headers = {
            "Authorization": f"Bearer {key}",
            "X-Runway-Version": "2024-09-13",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": model,
            "promptText": (prompt or "")[:950],
            "duration": norm_dur,
            "ratio": ratio_str,
        }
        endpoint = "https://api.dev.runwayml.com/v1/image_to_video"
        if image_path and os.path.exists(image_path):
            mime = _detect_image_mime(image_path)
            with open(image_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            payload["promptImage"] = f"data:{mime};base64,{b64}"
        else:
            endpoint = "https://api.dev.runwayml.com/v1/text_to_video"

        t0 = time.time()
        resp = requests.post(endpoint, headers=headers, json=payload, timeout=30)
        if resp.status_code == 429:
            raise VideoProviderError("Runway API chạm giới hạn 429 / hết credit.", code="QUOTA_429", provider=self.provider_id, http_status=429)
        if resp.status_code not in (200, 201):
            raise VideoProviderError(f"Runway trả về HTTP {resp.status_code}: {resp.text[:250]}", provider=self.provider_id, http_status=resp.status_code)

        task_id = resp.json().get("id")
        if not task_id:
            raise VideoProviderError("Runway không trả về task_id.", provider=self.provider_id)

        # Polling tối đa 4 phút
        deadline = time.time() + int(os.getenv("VIDEO_AI_POLL_TIMEOUT_SEC", "240"))
        while time.time() < deadline:
            if cancel_event and cancel_event.is_set():
                self.cancel_remote_task(task_id)
                raise VideoProviderError("Đã hủy Runway task theo yêu cầu.", code="JOB_CANCELLED", provider=self.provider_id, http_status=499)
            time.sleep(5)
            st_r = requests.get(f"https://api.dev.runwayml.com/v1/tasks/{task_id}", headers=headers, timeout=20)
            if st_r.status_code != 200:
                continue
            st_data = st_r.json()
            status = (st_data.get("status") or "").upper()
            if status == "SUCCEEDED":
                outputs = st_data.get("output") or []
                if not outputs:
                    raise VideoProviderError("Runway hoàn tất nhưng không có URL video.", provider=self.provider_id)
                clip_url = outputs[0]
                out_name = f"runway_{task_id}_{int(time.time())}.mp4"
                out_path = os.path.join(AI_CLIPS_DIR, out_name)
                vid_bytes = requests.get(clip_url, timeout=60).content
                with open(out_path, "wb") as f:
                    f.write(vid_bytes)
                return {
                    "success": True,
                    "provider": self.provider_id,
                    "model": model,
                    "remote_task_id": task_id,
                    "clip_path": out_path,
                    "clip_url": f"/media/generated_videos/ai_clips/{out_name}",
                    "duration_sec": norm_dur,
                    "aspect_ratio": aspect_ratio,
                    "ai_generated": True,
                    "cost_estimate": self.estimate_cost(norm_dur),
                    "duration_ms": int((time.time() - t0) * 1000),
                }
            if status in ("FAILED", "CANCELLED"):
                raise VideoProviderError(f"Runway task {status}: {st_data.get('failure')}", provider=self.provider_id)

        raise VideoProviderError("Runway polling timeout.", code="TIMEOUT", provider=self.provider_id, http_status=504)


class VeoVideoProvider(BaseVideoProvider):
    """Google Veo 3.1 (Vertex AI hoặc trực tiếp qua Gemini API khi bật VEO_VIA_GEMINI_API=1) — Async LRO polling."""

    provider_id = "veo"
    display_name = "Google Veo 3.1"
    supported_durations = [4, 6, 8]
    supported_aspect_ratios = ["9:16", "16:9"]
    cost_per_sec_usd = 0.40
    supports_cancel = False

    def _use_gemini_direct_api(self) -> bool:
        return os.getenv("VEO_VIA_GEMINI_API", "").strip() == "1" and bool(os.getenv("GEMINI_API_KEY", "").strip())

    def _resolve_gcp_access_token(self) -> str:
        """Lấy access token GCP: ưu tiên tự làm mới qua Service Account/ADC, fallback GOOGLE_CLOUD_ACCESS_TOKEN."""
        gac = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        if gac and os.path.isfile(gac):
            try:
                import google.auth
                from google.auth.transport.requests import Request as GoogleAuthRequest
                creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
                creds.refresh(GoogleAuthRequest())
                if creds.token:
                    return str(creds.token)
            except Exception as exc:
                logger.warning(f"Không thể làm mới GCP ADC token: {exc}")
        return os.getenv("GOOGLE_CLOUD_ACCESS_TOKEN", "").strip()

    def is_configured(self) -> bool:
        if self._use_gemini_direct_api():
            return True
        proj = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
        gac = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        static_tok = os.getenv("GOOGLE_CLOUD_ACCESS_TOKEN", "").strip()
        return bool(proj and (static_tok or (gac and os.path.isfile(gac))))

    def get_status(self) -> Dict[str, Any]:
        st = super().get_status()
        if self._use_gemini_direct_api():
            st["env_var"] = "VEO_VIA_GEMINI_API=1 + GEMINI_API_KEY"
            st["model"] = os.getenv("VEO_MODEL", "veo-3.1-lite")
            st["cost_per_sec_usd"] = 0.05
            st["note"] = "Sẵn sàng chạy Veo 3.1 Lite trực tiếp qua Gemini API (không cần Vertex GCP)."
            return st
        st["env_var"] = "GOOGLE_CLOUD_PROJECT + GOOGLE_APPLICATION_CREDENTIALS (hoặc VEO_VIA_GEMINI_API=1)"
        st["model"] = os.getenv("VEO_MODEL", "veo-3.1-generate-001")
        st["note"] = "Sẵn sàng chạy Vertex AI Veo (hỗ trợ tự làm mới ADC token)." if st["configured"] else "Chưa cấu hình GOOGLE_CLOUD_PROJECT / GOOGLE_APPLICATION_CREDENTIALS (hoặc bật VEO_VIA_GEMINI_API=1)."
        return st

    def submit_and_poll(
        self,
        prompt: str,
        duration_sec: float = 6.0,
        aspect_ratio: str = "9:16",
        image_path: Optional[str] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        safe_ratio = aspect_ratio if aspect_ratio in self.supported_aspect_ratios else "9:16"
        norm_dur = self.normalize_duration(duration_sec)
        instance: Dict[str, Any] = {"prompt": (prompt or "")[:1500]}
        if image_path and os.path.exists(image_path):
            mime = _detect_image_mime(image_path)
            with open(image_path, "rb") as f:
                instance["image"] = {"bytesBase64Encoded": base64.b64encode(f.read()).decode("ascii"), "mimeType": mime}

        payload = {
            "instances": [instance],
            "parameters": {"aspectRatio": safe_ratio, "durationSeconds": norm_dur, "sampleCount": 1},
        }

        if self._use_gemini_direct_api():
            gem_key = os.getenv("GEMINI_API_KEY", "").strip()
            model = os.getenv("VEO_MODEL", "veo-3.1-lite").strip()
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:predictLongRunning"
            headers = {"x-goog-api-key": gem_key, "Content-Type": "application/json"}
            poll_base = "https://generativelanguage.googleapis.com/v1beta"
        else:
            project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
            token = self._resolve_gcp_access_token()
            if not project or not token:
                raise VideoProviderNotConfiguredError(self.provider_id, "GOOGLE_CLOUD_PROJECT + GOOGLE_APPLICATION_CREDENTIALS")
            location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1").strip()
            model = os.getenv("VEO_MODEL", "veo-3.1-generate-001").strip()
            url = f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model}:predictLongRunning"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            poll_base = f"https://{location}-aiplatform.googleapis.com/v1"

        t0 = time.time()
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        if resp.status_code not in (200, 201):
            raise VideoProviderError(f"Veo trả về HTTP {resp.status_code}: {resp.text[:250]}", provider=self.provider_id, http_status=resp.status_code)

        op_name = resp.json().get("name")
        if not op_name:
            raise VideoProviderError("Veo không trả về operation name.", provider=self.provider_id)

        poll_url = f"{poll_base}/{op_name}"
        deadline = time.time() + int(os.getenv("VIDEO_AI_POLL_TIMEOUT_SEC", "240"))
        while time.time() < deadline:
            if cancel_event and cancel_event.is_set():
                raise VideoProviderError("Đã hủy chờ Veo job.", code="JOB_CANCELLED", provider=self.provider_id, http_status=499)
            time.sleep(6)
            pr = requests.get(poll_url, headers=headers, timeout=20)
            if pr.status_code != 200:
                continue
            pdata = pr.json()
            if pdata.get("done"):
                if pdata.get("error"):
                    raise VideoProviderError(f"Veo LRO lỗi: {pdata['error']}", provider=self.provider_id)
                resp_obj = pdata.get("response") or {}
                videos = resp_obj.get("videos") or []
                gen_samples = ((resp_obj.get("generateVideoResponse") or {}).get("generatedSamples") or [])
                out_name = f"veo_{int(time.time())}.mp4"
                out_path = os.path.join(AI_CLIPS_DIR, out_name)
                if videos and videos[0].get("bytesBase64Encoded"):
                    with open(out_path, "wb") as f:
                        f.write(base64.b64decode(videos[0]["bytesBase64Encoded"]))
                elif gen_samples and ((gen_samples[0].get("video") or {}).get("uri")):
                    dl_uri = gen_samples[0]["video"]["uri"]
                    dl_r = requests.get(dl_uri, headers=headers, timeout=60)
                    if dl_r.status_code != 200:
                        raise VideoProviderError(f"Không tải được clip Veo từ URI (HTTP {dl_r.status_code}).", provider=self.provider_id)
                    with open(out_path, "wb") as f:
                        f.write(dl_r.content)
                else:
                    raise VideoProviderError("Veo hoàn tất nhưng không có dữ liệu video.", provider=self.provider_id)
                return {
                    "success": True,
                    "provider": self.provider_id,
                    "model": model,
                    "remote_task_id": op_name,
                    "clip_path": out_path,
                    "clip_url": f"/media/generated_videos/ai_clips/{out_name}",
                    "duration_sec": norm_dur,
                    "aspect_ratio": safe_ratio,
                    "ai_generated": True,
                    "cost_estimate": self.estimate_cost(norm_dur),
                    "duration_ms": int((time.time() - t0) * 1000),
                }
        raise VideoProviderError("Veo polling timeout.", code="TIMEOUT", provider=self.provider_id, http_status=504)


class KlingVideoProvider(BaseVideoProvider):
    """Kling AI API (`/v1/videos/text2video` & `/v1/videos/image2video`)."""

    provider_id = "kling"
    display_name = "Kling AI Video"
    supported_durations = [5, 10]
    supported_aspect_ratios = ["9:16", "16:9", "1:1"]
    cost_per_sec_usd = 0.07
    supports_cancel = False

    def _get_bearer_token(self) -> str:
        """Hỗ trợ chuẩn chính thức Kling Open Platform (JWT HS256 từ KLING_ACCESS_KEY + KLING_SECRET_KEY) hoặc proxy KLING_API_KEY."""
        ak = os.getenv("KLING_ACCESS_KEY", "").strip()
        sk = os.getenv("KLING_SECRET_KEY", "").strip()
        if ak and sk:
            return _build_kling_hs256_jwt(ak, sk)
        return os.getenv("KLING_API_KEY", "").strip()

    def is_configured(self) -> bool:
        ak = os.getenv("KLING_ACCESS_KEY", "").strip()
        sk = os.getenv("KLING_SECRET_KEY", "").strip()
        return bool((ak and sk) or os.getenv("KLING_API_KEY", "").strip())

    def get_status(self) -> Dict[str, Any]:
        st = super().get_status()
        st["env_var"] = "KLING_ACCESS_KEY + KLING_SECRET_KEY (hoặc KLING_API_KEY)"
        st["model"] = os.getenv("KLING_MODEL", "kling-v1-6")
        st["note"] = "Sẵn sàng chạy Kling AI Video (JWT HS256)." if st["configured"] else "Chưa cấu hình KLING_ACCESS_KEY/KLING_SECRET_KEY trong .env."
        return st

    def submit_and_poll(
        self,
        prompt: str,
        duration_sec: float = 5.0,
        aspect_ratio: str = "9:16",
        image_path: Optional[str] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        key = self._get_bearer_token()
        if not key:
            raise VideoProviderNotConfiguredError(self.provider_id, "KLING_ACCESS_KEY + KLING_SECRET_KEY")

        base_url = os.getenv("KLING_API_BASE", "https://api.klingai.com").rstrip("/")
        model = os.getenv("KLING_MODEL", "kling-v1-6")
        norm_dur = self.normalize_duration(duration_sec)
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

        is_i2v = bool(image_path and os.path.exists(image_path))
        endpoint = f"{base_url}/v1/videos/{'image2video' if is_i2v else 'text2video'}"
        payload: Dict[str, Any] = {
            "model_name": model,
            "prompt": (prompt or "")[:1500],
            "duration": str(norm_dur),
            "aspect_ratio": aspect_ratio,
        }
        if is_i2v:
            with open(image_path, "rb") as f:
                payload["image"] = base64.b64encode(f.read()).decode("ascii")

        t0 = time.time()
        resp = requests.post(endpoint, headers=headers, json=payload, timeout=30)
        if resp.status_code not in (200, 201):
            raise VideoProviderError(f"Kling trả về HTTP {resp.status_code}: {resp.text[:250]}", provider=self.provider_id, http_status=resp.status_code)

        task_id = ((resp.json().get("data") or {}).get("task_id"))
        if not task_id:
            raise VideoProviderError("Kling không trả về task_id.", provider=self.provider_id)

        poll_url = f"{endpoint}/{task_id}"
        deadline = time.time() + int(os.getenv("VIDEO_AI_POLL_TIMEOUT_SEC", "240"))
        while time.time() < deadline:
            if cancel_event and cancel_event.is_set():
                raise VideoProviderError("Đã hủy chờ Kling job.", code="JOB_CANCELLED", provider=self.provider_id, http_status=499)
            time.sleep(6)
            pr = requests.get(poll_url, headers=headers, timeout=20)
            if pr.status_code != 200:
                continue
            d = (pr.json().get("data") or {})
            status = (d.get("task_status") or "").lower()
            if status == "succeed":
                vids = ((d.get("task_result") or {}).get("videos") or [])
                if not vids or not vids[0].get("url"):
                    raise VideoProviderError("Kling hoàn tất nhưng không có URL video.", provider=self.provider_id)
                out_name = f"kling_{task_id}_{int(time.time())}.mp4"
                out_path = os.path.join(AI_CLIPS_DIR, out_name)
                with open(out_path, "wb") as f:
                    f.write(requests.get(vids[0]["url"], timeout=60).content)
                return {
                    "success": True,
                    "provider": self.provider_id,
                    "model": model,
                    "remote_task_id": task_id,
                    "clip_path": out_path,
                    "clip_url": f"/media/generated_videos/ai_clips/{out_name}",
                    "duration_sec": norm_dur,
                    "aspect_ratio": aspect_ratio,
                    "ai_generated": True,
                    "cost_estimate": self.estimate_cost(norm_dur),
                    "duration_ms": int((time.time() - t0) * 1000),
                }
            if status == "failed":
                raise VideoProviderError(f"Kling task failed: {d.get('task_status_msg')}", provider=self.provider_id)

        raise VideoProviderError("Kling polling timeout.", code="TIMEOUT", provider=self.provider_id, http_status=504)


class VideoProviderManager:
    """Quản lý các Video AI Provider 2B + giới hạn đồng thời + ước tính chi phí + hủy job."""

    def __init__(self):
        self.max_concurrent = max(1, int(os.getenv("MAX_CONCURRENT_VIDEO_JOBS", "2")))
        self._semaphore = threading.Semaphore(self.max_concurrent)
        self._lock = threading.Lock()
        self._cancel_events: Dict[int, threading.Event] = {}
        self.providers: Dict[str, BaseVideoProvider] = {
            "runway": RunwayVideoProvider(),
            "veo": VeoVideoProvider(),
            "kling": KlingVideoProvider(),
        }

    def register_cancel_token(self, job_id: int) -> threading.Event:
        with self._lock:
            ev = threading.Event()
            self._cancel_events[job_id] = ev
            return ev

    def cancel_job(self, job_id: int) -> bool:
        with self._lock:
            ev = self._cancel_events.get(job_id)
            if ev:
                ev.set()
                return True
            return False

    def release_cancel_token(self, job_id: int) -> None:
        with self._lock:
            self._cancel_events.pop(job_id, None)

    def get_status(self) -> Dict[str, Any]:
        provs = [p.get_status() for p in self.providers.values()]
        any_configured = any(p["configured"] for p in provs)
        return {
            "any_video_ai_configured": any_configured,
            "recommended_mode": "ai_video_2b" if any_configured else "assembly_2a",
            "max_concurrent_jobs": self.max_concurrent,
            "max_daily_jobs": int(os.getenv("MAX_DAILY_VIDEO_JOBS", "50")),
            "providers": provs,
            "assembly_2a_note": "Chế độ 2A dựng video nhiều cảnh bằng ảnh thật (Cloudflare FLUX / upload / Media Library) + Ken Burns FFmpeg + Gemini TTS hoạt động miễn phí 100%.",
        }

    def estimate_cost(self, provider_id: str, duration_sec: float) -> Dict[str, Any]:
        prov = self.providers.get(provider_id)
        if not prov:
            return {"provider": "ffmpeg_2a", "duration_sec": duration_sec, "cost_estimate_usd": 0.0, "configured": True}
        norm_dur = prov.normalize_duration(duration_sec)
        return {
            "provider": provider_id,
            "normalized_duration_sec": norm_dur,
            "cost_per_sec_usd": prov.cost_per_sec_usd,
            "cost_estimate_usd": prov.estimate_cost(duration_sec),
            "configured": prov.is_configured(),
        }

    def generate_ai_clip(
        self,
        provider_id: str,
        prompt: str,
        duration_sec: float = 5.0,
        aspect_ratio: str = "9:16",
        image_path: Optional[str] = None,
        job_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        prov = self.providers.get(provider_id)
        if not prov:
            raise VideoProviderError(f"Không hỗ trợ Video AI provider '{provider_id}'.", code="UNKNOWN_PROVIDER", http_status=400)
        if not prov.is_configured():
            st = prov.get_status()
            raise VideoProviderNotConfiguredError(provider_id, st.get("env_var", "API_KEY"))

        if not self._semaphore.acquire(timeout=15):
            raise VideoProviderError("Đang đạt giới hạn số video job đồng thời.", code="CONCURRENCY_LIMIT", http_status=429)

        ev = self.register_cancel_token(job_id) if job_id is not None else None
        try:
            return prov.submit_and_poll(
                prompt=prompt,
                duration_sec=duration_sec,
                aspect_ratio=aspect_ratio,
                image_path=image_path,
                cancel_event=ev,
            )
        finally:
            if job_id is not None:
                self.release_cancel_token(job_id)
            self._semaphore.release()


video_ai_manager = VideoProviderManager()
