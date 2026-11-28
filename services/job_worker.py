"""
services/job_worker.py — Bộ điều phối tác vụ nền bất đồng bộ cho Windows (AuraAI v3.2 — P1.1).

Giải quyết triệt để vấn đề chặn (blocking) HTTP request cho tác vụ nặng:
- Sinh ảnh AI đa biến thể (image_generation_jobs)
- Dựng video FFmpeg 5 bước & Video AI 2B (video_generation_jobs)
- Kiểm duyệt Video KOC bóc băng STT thật (koc_audit)

Đặc điểm kỹ thuật:
1. Chạy mượt 100% trên Windows (ThreadPoolExecutor + threading.Semaphore, không cần Redis/fork).
2. Hỗ trợ cập nhật tiến độ thực 0-100% + thông điệp bước (`progress_pct`, `stage_message`).
3. Hỗ trợ hủy tác vụ hợp tác (`cancel_job`) kết nối với cancel_event của provider/FFmpeg.
4. Tự động dọn dẹp các job bị treo `status='running'` khi máy chủ khởi động lại (`recover_orphaned_jobs`).
"""

import logging
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("BackgroundJobWorker")


@dataclass
class JobRuntimeState:
    job_key: str
    job_type: str  # "image" | "video" | "video_ai" | "koc_audit"
    db_job_id: Optional[int] = None
    status: str = "queued"  # queued | running | succeeded | failed | cancelled
    progress_pct: int = 0
    stage_message: str = "Đang chờ trong hàng đợi..."
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    cancel_hook: Optional[Callable[[], None]] = field(default=None, repr=False)

    def to_dict(self) -> Dict[str, Any]:
        dur_ms = 0
        if self.started_at:
            end_t = self.finished_at or time.time()
            dur_ms = int((end_t - self.started_at) * 1000)
        return {
            "job_key": self.job_key,
            "job_type": self.job_type,
            "db_job_id": self.db_job_id,
            "status": self.status,
            "progress_pct": self.progress_pct,
            "stage_message": self.stage_message,
            "result": self.result,
            "error": self.error,
            "duration_ms": dur_ms,
        }


class BackgroundJobWorker:
    """Bộ quản lý hàng đợi tác vụ nền đa luồng an toàn trên Windows."""

    def __init__(self, max_workers: int = 6):
        self._max_workers = max(1, int(max_workers))
        self._executor: Optional[ThreadPoolExecutor] = ThreadPoolExecutor(
            max_workers=self._max_workers, thread_name_prefix="aura_worker"
        )
        self._is_shutdown = False
        self._lock = threading.Lock()
        self._jobs: Dict[str, JobRuntimeState] = {}
        self._semaphores: Dict[str, threading.Semaphore] = {
            "image": threading.Semaphore(max(1, int(os.getenv("MAX_CONCURRENT_IMAGE_JOBS", "2")))),
            "video": threading.Semaphore(max(1, int(os.getenv("MAX_CONCURRENT_VIDEO_JOBS", "2")))),
            "video_ai": threading.Semaphore(max(1, int(os.getenv("MAX_CONCURRENT_VIDEO_JOBS", "2")))),
            "koc_audit": threading.Semaphore(max(1, int(os.getenv("MAX_CONCURRENT_KOC_JOBS", "2")))),
        }

    def _ensure_executor_locked(self) -> ThreadPoolExecutor:
        if self._executor is None or self._is_shutdown:
            self._executor = ThreadPoolExecutor(
                max_workers=self._max_workers, thread_name_prefix="aura_worker"
            )
            self._is_shutdown = False
        return self._executor

    def start(self) -> None:
        """Đảm bảo ThreadPool sẵn sàng sau khi ứng dụng khởi động lại (lifespan reload / TestClient)."""
        with self._lock:
            self._ensure_executor_locked()

    def _prune_old_jobs(self, max_keep: int = 200) -> None:
        if len(self._jobs) <= max_keep:
            return
        finished = [
            (k, st.finished_at or st.created_at)
            for k, st in self._jobs.items()
            if st.status in ("succeeded", "failed", "cancelled")
        ]
        finished.sort(key=lambda x: x[1])
        for k, _ in finished[: max(0, len(self._jobs) - max_keep)]:
            self._jobs.pop(k, None)

    def submit_job(
        self,
        job_type: str,
        worker_fn: Callable[[Callable[[int, str], None], threading.Event], Dict[str, Any]],
        job_key: Optional[str] = None,
        db_job_id: Optional[int] = None,
        cancel_hook: Optional[Callable[[], None]] = None,
    ) -> JobRuntimeState:
        """Đẩy tác vụ nặng vào ThreadPool nền và trả về ngay state queued."""
        jkey = job_key or f"{job_type}_{db_job_id or uuid.uuid4().hex[:10]}"
        state = JobRuntimeState(
            job_key=jkey,
            job_type=job_type,
            db_job_id=db_job_id,
            status="queued",
            progress_pct=5,
            stage_message="Đã xếp hàng chờ xử lý nền...",
            cancel_hook=cancel_hook,
        )
        with self._lock:
            self._prune_old_jobs()
            self._jobs[jkey] = state

        def _update_progress(pct: int, msg: str) -> None:
            with self._lock:
                if state.status in ("cancelled", "failed", "succeeded"):
                    return
                state.progress_pct = max(0, min(99, int(pct)))
                if msg:
                    state.stage_message = msg

        def _runner() -> None:
            sem = self._semaphores.get(job_type)
            acquired = False
            try:
                if sem is not None:
                    sem.acquire()
                    acquired = True

                with self._lock:
                    if state.cancel_event.is_set() or state.status == "cancelled":
                        state.status = "cancelled"
                        state.stage_message = "Tác vụ đã bị hủy trước khi chạy."
                        state.finished_at = time.time()
                        return
                    state.status = "running"
                    state.started_at = time.time()
                    state.progress_pct = max(state.progress_pct, 10)
                    state.stage_message = "Đang thực thi tác vụ..."

                res = worker_fn(_update_progress, state.cancel_event)

                with self._lock:
                    if state.cancel_event.is_set() or state.status == "cancelled":
                        state.status = "cancelled"
                        state.stage_message = "Tác vụ đã được hủy theo yêu cầu."
                    else:
                        state.status = "succeeded"
                        state.progress_pct = 100
                        state.stage_message = "Hoàn thành."
                        state.result = res
                    state.finished_at = time.time()
            except Exception as exc:
                logger.warning(f"[JobWorker] Tác vụ {jkey} kết thúc với lỗi: {exc}")
                with self._lock:
                    if state.cancel_event.is_set():
                        state.status = "cancelled"
                        state.stage_message = "Tác vụ đã được hủy."
                    else:
                        state.status = "failed"
                        state.error = str(exc)
                        state.stage_message = f"Thất bại: {str(exc)[:160]}"
                    state.finished_at = time.time()
            finally:
                if acquired and sem is not None:
                    sem.release()

        with self._lock:
            executor = self._ensure_executor_locked()
            executor.submit(_runner)
        return state

    def get_job(self, job_key: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            st = self._jobs.get(job_key)
            return st.to_dict() if st else None

    def get_by_db_id(self, job_type: str, db_job_id: int) -> Optional[Dict[str, Any]]:
        return self.get_job(f"{job_type}_{db_job_id}")

    def list_jobs(self, job_type: Optional[str] = None, limit: int = 30) -> list:
        with self._lock:
            items = [
                st.to_dict()
                for st in self._jobs.values()
                if not job_type or st.job_type == job_type
            ]
        items.sort(key=lambda x: x.get("db_job_id") or 0, reverse=True)
        return items[:limit]

    def cancel_job(self, job_key: str) -> bool:
        hook = None
        with self._lock:
            st = self._jobs.get(job_key)
            if not st:
                return False
            st.cancel_event.set()
            if st.status in ("queued", "running"):
                st.status = "cancelled"
                st.stage_message = "Đang hủy tác vụ theo yêu cầu..."
                st.finished_at = time.time()
            hook = st.cancel_hook
        if hook:
            try:
                hook()
            except Exception as exc:
                logger.debug(f"Cancel hook error for {job_key}: {exc}")
        return True

    def shutdown(self) -> None:
        with self._lock:
            ex = self._executor
            self._is_shutdown = True
            self._executor = None
        if ex is not None:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass


def recover_orphaned_jobs(conn) -> Dict[str, int]:
    """
    Chạy khi khởi động backend: chuyển mọi job bị kẹt trạng thái 'running' / 'queued'
    từ lần chạy trước (do crash/restart) sang 'failed' để không treo giao diện người dùng.
    """
    recovered = {"image_jobs": 0, "video_jobs": 0}
    cur = conn.cursor()
    msg = "Tác vụ bị gián đoạn do máy chủ khởi động lại. Vui lòng thử chạy lại."
    try:
        for key, tbl in (("image_jobs", "image_generation_jobs"), ("video_jobs", "video_generation_jobs")):
            try:
                # Hỗ trợ cả PG (%s) và SQLite (?)
                ph = "%s" if "psycopg" in type(conn).__module__.lower() else "?"
                cur.execute(
                    f"UPDATE {tbl} SET status = 'failed', error_message = {ph} WHERE status IN ('running', 'queued')",
                    (msg,),
                )
                recovered[key] = max(0, cur.rowcount or 0)
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
    finally:
        cur.close()
    if recovered["image_jobs"] or recovered["video_jobs"]:
        logger.info(f"[JobWorker] Đã khôi phục các job bị treo sau restart: {recovered}")
    return recovered


job_worker = BackgroundJobWorker()
