"""
desktop_launcher.py — Trình khởi chạy ứng dụng Desktop gốc cho Windows (AuraAI Marketing Studio).

Kiến trúc v3.3.1:
- Gói toàn bộ FastAPI Backend + React SPA (`frontend/dist`) + SQLite/PostgreSQL Dual-DB + FFmpeg
  vào một ứng dụng Desktop độc lập chạy trên 1 cổng localhost duy nhất (không cần cài Node.js).
- Chống đụng cổng tuyệt đối (Zero Port Race): giữ cứng socket độc quyền (`bind_exclusive_socket`)
  truyền trực tiếp cho `uvicorn.Server.run(sockets=[sock])` kèm `AURAAI_INSTANCE_ID` riêng cho từng phiên.
- Chống bật cửa sổ CMD đen trên Windows: tự động gắn `CREATE_NO_WINDOW` cho mọi tiến trình con `subprocess.Popen`.
- Cửa sổ không viền hiện đại (`frameless=True`) khớp thanh tiêu đề tùy biến (Custom Titlebar) kèm
  cầu nối JS API (`minimize`, `toggle_maximize`, `close`, `reload`, `open_data_dir`, `open_public_blog`)
  và màn hình khởi động tức thì (Splash Screen) trong lúc nạp FastAPI/CSDL.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import webbrowser
from typing import Any, Dict, Optional, Tuple


APP_TITLE = "AuraAI Marketing Studio"
APP_VERSION = "3.3.1"

_ORIG_POPEN = subprocess.Popen
_POPEN_HOOK_INSTALLED = False


def install_no_console_subprocess_hook() -> None:
    """
    Trên Windows (bản --windowed GUI), mọi subprocess (ffmpeg, ffprobe, v.v.) không có cờ
    CREATE_NO_WINDOW sẽ tự bật cửa sổ CMD đen. Hook nhẹ này đảm bảo ẩn 100% console con.
    """
    global _POPEN_HOOK_INSTALLED
    if os.name != "nt" or _POPEN_HOOK_INSTALLED:
        return
    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    create_new_console = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)

    class _NoWindowPopen(_ORIG_POPEN):  # type: ignore[misc,valid-type]
        def __init__(self, *args, **kwargs):
            flags = int(kwargs.get("creationflags", 0) or 0)
            if not (flags & create_new_console):
                kwargs["creationflags"] = flags | create_no_window
            if kwargs.get("startupinfo") is None and hasattr(subprocess, "STARTUPINFO"):
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0
                kwargs["startupinfo"] = si
            super().__init__(*args, **kwargs)

    subprocess.Popen = _NoWindowPopen  # type: ignore[assignment]
    _POPEN_HOOK_INSTALLED = True


def get_bundle_root() -> str:
    """Thư mục chứa tài nguyên đóng gói (sys._MEIPASS khi frozen, hoặc thư mục gốc repo khi dev)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and os.path.isdir(meipass):
        return os.path.abspath(meipass)
    return os.path.dirname(os.path.abspath(__file__))


def resolve_data_dir() -> str:
    """
    Xác định thư mục dữ liệu ghi được (writable) cho Desktop App:
    1. Biến môi trường AURAAI_DATA_DIR (nếu người dùng/test chỉ định).
    2. `%LOCALAPPDATA%\\AuraAI` khi chạy bản đóng gói `.exe` (`sys.frozen`).
    3. Thư mục gốc dự án khi chạy trực tiếp từ mã nguồn Python.
    """
    env_dir = (os.getenv("AURAAI_DATA_DIR") or "").strip()
    if env_dir:
        return os.path.abspath(env_dir)
    if getattr(sys, "frozen", False):
        local_app_data = os.getenv("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.abspath(os.path.join(local_app_data, "AuraAI"))
    return os.path.dirname(os.path.abspath(__file__))


def _copy_if_missing(src: str, dst: str) -> None:
    if os.path.isfile(src) and not os.path.exists(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            shutil.copy2(src, dst)
        except OSError:
            pass


def _is_placeholder_env_file(env_path: str) -> bool:
    """Kiểm tra xem tệp .env chỉ là bản sao mẫu chưa điền thông số thật hay không."""
    if not os.path.isfile(env_path):
        return True
    try:
        raw = open(env_path, "r", encoding="utf-8", errors="ignore").read()
        has_fake_gem = "GEMINI_API_KEY=your_gemini_api_key_here" in raw
        has_fake_pg = "POSTGRES_PASSWORD=postgres" in raw and "postgresql://postgres:postgres@" in raw
        return has_fake_gem and has_fake_pg
    except OSError:
        return False


def _find_real_env_source(bundle_root: str) -> Optional[str]:
    """
    Tìm tệp .env thật có sẵn bên cạnh AuraAI.exe hoặc ở thư mục dự án cha (khi chạy dist/AuraAI/AuraAI.exe).
    Tránh sao chép nhầm .env.example làm hỏng mật khẩu PostgreSQL thật và GEMINI_API_KEY của người dùng.
    """
    candidates = []
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidates.append(os.path.join(exe_dir, ".env"))
        candidates.append(os.path.abspath(os.path.join(exe_dir, "..", "..", ".env")))
    else:
        candidates.append(os.path.join(bundle_root, ".env"))
    for cand in candidates:
        if os.path.isfile(cand) and not _is_placeholder_env_file(cand):
            return cand
    return None


def _write_clean_desktop_env(env_path: str) -> None:
    """Tạo .env sạch cho máy cài mới chưa có PostgreSQL (không điền sẵn DATABASE_URL sai mật khẩu)."""
    os.makedirs(os.path.dirname(env_path), exist_ok=True)
    starter = (
        "# AuraAI Marketing Studio — Desktop Configuration\n"
        "GEMINI_API_KEY=\n"
        "GEMINI_MODEL=gemini-3-flash-preview\n"
        "GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite\n"
        "GEMINI_EMBEDDING_MODEL=models/gemini-embedding-001\n"
        "GEMINI_STT_MODEL=gemini-3-flash-preview\n"
        "\n"
        "# Để dùng PostgreSQL cục bộ, cấu hình ngay trong Quan tri -> Tab 3 (Co so du lieu)\n"
        "POSTGRES_HOST=localhost\n"
        "POSTGRES_PORT=5432\n"
        "POSTGRES_DB=marketing_ai\n"
        "POSTGRES_USER=postgres\n"
        "POSTGRES_PASSWORD=\n"
        "DATABASE_URL=\n"
    )
    with open(env_path, "w", encoding="utf-8") as f:
        f.write(starter)


def bootstrap_desktop_environment(data_dir: Optional[str] = None) -> Dict[str, str]:
    """
    Chuẩn bị đầy đủ thư mục dữ liệu, biến môi trường, FFmpeg nhúng và nhạc nền mặc định
    TRƯỚC KHI import `api_server` hoặc `database.connection`.
    """
    bundle_root = get_bundle_root()
    resolved_data = os.path.abspath(data_dir or resolve_data_dir())

    data_sub = os.path.join(resolved_data, "data")
    media_sub = os.path.join(resolved_data, "media")
    creds_sub = os.path.join(resolved_data, "credentials")

    for d in (
        resolved_data,
        data_sub,
        creds_sub,
        media_sub,
        os.path.join(media_sub, "bgm"),
        os.path.join(media_sub, "generated_images"),
        os.path.join(media_sub, "generated_videos"),
        os.path.join(media_sub, "products"),
        os.path.join(media_sub, "uploaded_koc"),
        os.path.join(media_sub, "research_docs"),
        os.path.join(media_sub, "temp"),
    ):
        os.makedirs(d, exist_ok=True)

    # Sao chép tài nguyên media sẵn có (nhạc nền BGM & video mẫu) sang thư mục dữ liệu người dùng nếu chưa có
    bundled_bgm = os.path.join(bundle_root, "media", "bgm")
    if os.path.isdir(bundled_bgm):
        for fn in os.listdir(bundled_bgm):
            _copy_if_missing(os.path.join(bundled_bgm, fn), os.path.join(media_sub, "bgm", fn))

    _copy_if_missing(
        os.path.join(bundle_root, "media", "generated_videos", "999.mp4"),
        os.path.join(media_sub, "generated_videos", "999.mp4"),
    )

    # Khởi tạo hoặc đồng bộ .env người dùng (ưu tiên .env thật bên cạnh exe / thư mục dự án)
    user_env = os.path.join(resolved_data, ".env")
    force_sqlite_flag = os.getenv("AURAAI_FORCE_SQLITE", "").strip() == "1"
    if not force_sqlite_flag and _is_placeholder_env_file(user_env):
        real_src = _find_real_env_source(bundle_root)
        if real_src and os.path.abspath(real_src) != os.path.abspath(user_env):
            try:
                shutil.copy2(real_src, user_env)
            except OSError:
                pass
        elif not os.path.exists(user_env):
            _write_clean_desktop_env(user_env)
    elif not os.path.exists(user_env):
        _write_clean_desktop_env(user_env)

    # Trỏ FFmpeg tới binary đóng gói sẵn bên trong gói Desktop (nếu có)
    bundled_ffmpeg = os.path.join(bundle_root, "bin", "ffmpeg.exe")
    if os.path.isfile(bundled_ffmpeg) and not os.getenv("IMAGEIO_FFMPEG_EXE"):
        os.environ["IMAGEIO_FFMPEG_EXE"] = bundled_ffmpeg

    # Nạp biến môi trường từ .env của người dùng (bỏ qua nếu chạy --force-sqlite test)
    try:
        from dotenv import load_dotenv
        if os.path.isfile(user_env):
            load_dotenv(user_env, override=not force_sqlite_flag)
    except Exception:
        pass

    if force_sqlite_flag:
        os.environ["AURAAI_FORCE_SQLITE"] = "1"
    os.environ["AURAAI_DATA_DIR"] = resolved_data
    os.environ["AURAAI_SERVE_FRONTEND"] = "1"
    os.environ["MEDIA_DIR"] = media_sub
    os.environ.setdefault("DATABASE_PATH", os.path.join(data_sub, "marketing.db"))
    os.environ.setdefault("YT_CLIENT_SECRETS_FILE", os.path.join(creds_sub, "youtube_client_secrets.json"))
    os.environ.setdefault("YT_TOKEN_FILE", os.path.join(creds_sub, "youtube_token.json"))

    # Trỏ trực tiếp tới frontend/dist nếu nằm trong gói bundle
    bundled_dist = os.path.join(bundle_root, "frontend", "dist")
    if os.path.isfile(os.path.join(bundled_dist, "index.html")):
        os.environ["AURAAI_FRONTEND_DIST"] = bundled_dist

    return {
        "bundle_root": bundle_root,
        "data_dir": resolved_data,
        "media_dir": os.environ["MEDIA_DIR"],
        "database_path": os.environ["DATABASE_PATH"],
        "env_file": user_env,
        "frontend_dist": os.environ.get("AURAAI_FRONTEND_DIST", ""),
    }


def bind_exclusive_socket(host: str = "127.0.0.1", preferred: int = 8765) -> Tuple[socket.socket, int]:
    """
    Bind và GIỮ CỨNG một TCP listening socket độc quyền trước khi nạp FastAPI.
    Ngăn chặn 100% lỗi `[Errno 10048]` khi người dùng mở 2 cửa sổ AuraAI.exe cùng lúc!
    """
    for candidate in (preferred, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        elif os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, candidate))
            sock.listen(128)
            return sock, int(sock.getsockname()[1])
        except OSError:
            sock.close()
            continue
    raise RuntimeError(f"Không thể mở cổng TCP cục bộ trên {host}.")


def find_free_port(host: str = "127.0.0.1", preferred: int = 8765) -> int:
    """Chọn cổng TCP trống trên localhost (tương thích ngược cho kiểm thử đơn vị)."""
    sock, port = bind_exclusive_socket(host=host, preferred=preferred)
    sock.close()
    return port


def wait_for_server_health(
    base_url: str,
    timeout_sec: float = 35.0,
    expected_instance_id: Optional[str] = None,
    server_thread: Optional[threading.Thread] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """Chờ đúng máy chủ FastAPI của tiến trình hiện tại phản hồi 200 OK tại /api/health."""
    deadline = time.time() + timeout_sec
    last_err = ""
    while time.time() < deadline:
        if server_thread is not None and not server_thread.is_alive():
            return False, {"error": last_err or "Luồng máy chủ nội bộ đã dừng bất ngờ."}
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=2.0) as resp:
                if resp.status == 200:
                    payload = json.loads(resp.read().decode("utf-8", errors="replace"))
                    if expected_instance_id and payload.get("instance_id") not in (None, expected_instance_id):
                        last_err = f"Cổng đang thuộc phiên khác ({payload.get('instance_id')})"
                    else:
                        return True, payload
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.2)
    return False, {"error": last_err or "timeout"}


def _initialize_local_database_safely() -> None:
    """Đảm bảo toàn bộ bảng CSDL tồn tại trước khi Uvicorn mở cổng (hỗ trợ cả SQLite mới tạo 100%)."""
    from database.models import init_database
    init_database()


def _ensure_safe_stdio(log_path: str) -> None:
    """
    Trong bản PyInstaller --windowed (không cửa sổ console), sys.stdout và sys.stderr là None.
    Chuyển hướng về tệp log để mọi lệnh print() và uvicorn/logging hoạt động ổn định 100%.
    """
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    if sys.stdout is None:
        sys.stdout = open(log_path, "a", encoding="utf-8", buffering=1)  # type: ignore[assignment]
    if sys.stderr is None:
        sys.stderr = open(log_path, "a", encoding="utf-8", buffering=1)  # type: ignore[assignment]


def start_embedded_server(host: str, port: int, bound_socket: Optional[socket.socket] = None):
    """Khởi động Uvicorn phục vụ đồng thời FastAPI API + React SPA trong luồng nền (dùng pre-bound socket nếu có)."""
    import uvicorn

    logging.info("Đang khởi tạo schema CSDL...")
    _initialize_local_database_safely()
    logging.info("Đang nạp module api_server...")
    import api_server  # Import sau khi bootstrap_desktop_environment đã thiết lập env

    # Cho phép CORS chính cổng động của Desktop App
    origin = f"http://{host}:{port}"
    if origin not in api_server.CORS_ALLOWED_ORIGINS:
        api_server.CORS_ALLOWED_ORIGINS.append(origin)

    config = uvicorn.Config(
        app=api_server.app,
        host=host,
        port=port,
        log_level="warning",
        log_config=None,  # Tránh lỗi sys.stderr.isatty() trong PyInstaller --windowed
        access_log=False,
    )
    server = uvicorn.Server(config=config)
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

    def _run_safely():
        try:
            logging.info(f"Uvicorn bắt đầu lắng nghe tại http://{host}:{port} (instance={os.getenv('AURAAI_INSTANCE_ID')})")
            if bound_socket is not None:
                server.run(sockets=[bound_socket])
            else:
                server.run()
        except Exception:
            logging.exception("Lỗi nghiêm trọng trong luồng máy chủ Uvicorn nhúng.")
        finally:
            if bound_socket is not None:
                try:
                    bound_socket.close()
                except OSError:
                    pass

    thread = threading.Thread(target=_run_safely, name="AuraAIEmbeddedServer", daemon=True)
    thread.start()
    return server, thread


def stop_embedded_server(server, thread: Optional[threading.Thread], timeout_sec: float = 6.0) -> None:
    """Yêu cầu Uvicorn dừng gọn và giải phóng tài nguyên APScheduler / JobWorker."""
    if server is not None:
        try:
            server.should_exit = True
        except Exception:
            pass
    if thread is not None and thread.is_alive():
        thread.join(timeout=timeout_sec)


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _get_native_hwnd(window) -> Optional[int]:
    """Lấy Win32 HWND thật từ pywebview WinForms BrowserForm."""
    if os.name != "nt" or window is None:
        return None
    try:
        uid = getattr(window, "uid", None)
        if not uid:
            return None
        import webview.platforms.winforms as wf
        inst = wf.BrowserView.instances.get(uid)
        if inst is not None and hasattr(inst, "Handle"):
            return int(inst.Handle.ToInt64())
    except Exception:
        return None
    return None


def _apply_win32_window_icon(hwnd: Optional[int], ico_path: str) -> None:
    """Gắn trực tiếp biểu tượng Sparkles .ico lên HWND cửa sổ (Taskbar + Alt+Tab)."""
    if os.name != "nt" or not hwnd or not ico_path or not os.path.isfile(ico_path):
        return
    try:
        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        WM_SETICON = 0x0080
        hicon_big = user32.LoadImageW(None, ico_path, IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        hicon_small = user32.LoadImageW(None, ico_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if hicon_big:
            user32.SendMessageW(wintypes.HWND(hwnd), WM_SETICON, 1, hicon_big)
        if hicon_small:
            user32.SendMessageW(wintypes.HWND(hwnd), WM_SETICON, 0, hicon_small)
    except Exception:
        pass


def _set_win11_corner_preference(hwnd: Optional[int], rounded: bool = True) -> None:
    """Bật bo góc tròn gốc của Windows 11 khi không phóng to, vuông sắc khi phóng to (an toàn trên Win 10)."""
    if os.name != "nt" or not hwnd:
        return
    try:
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        pref = ctypes.c_int(2 if rounded else 1)  # 2=DWMWCP_ROUND, 1=DWMWCP_DONOTROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            wintypes.DWORD(DWMWA_WINDOW_CORNER_PREFERENCE),
            ctypes.byref(pref),
            ctypes.sizeof(pref),
        )
    except Exception:
        pass


def get_monitor_work_area_for_hwnd(hwnd: Optional[int] = None) -> Tuple[int, int, int, int]:
    """
    Trả về (x, y, width, height) theo pixel vật lý của vùng làm việc (rcWork — TỰ ĐỘNG CHỪA THANH TASKBAR WINDOWS)
    trên đúng màn hình mà cửa sổ đang hiển thị.
    """
    if os.name != "nt":
        return (0, 0, 1440, 860)
    user32 = ctypes.windll.user32
    if hwnd:
        try:
            MONITOR_DEFAULTTONEAREST = 2
            hmon = user32.MonitorFromWindow(wintypes.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
            if hmon:
                mi = _MONITORINFO()
                mi.cbSize = ctypes.sizeof(_MONITORINFO)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    rc = mi.rcWork
                    return (rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)
        except Exception:
            pass
    # Fallback SPI_GETWORKAREA cho màn hình chính
    rc = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rc), 0)
    return (rc.left, rc.top, max(800, rc.right - rc.left), max(600, rc.bottom - rc.top))


class DesktopWindowAPI:
    """Cầu nối JS ↔ Native Window cho thanh tiêu đề tùy biến (chừa đúng Windows Taskbar khi phóng to)."""

    def __init__(self, data_dir: str, base_url: str, port: int):
        self._window = None
        self._maximized = False
        self._saved_rect: Optional[Tuple[int, int, int, int]] = None
        self._data_dir = data_dir
        self._base_url = base_url
        self._port = port

    def attach_window(self, window) -> None:
        self._window = window

    def apply_initial_window_polish(self) -> None:
        """Bật bo góc Windows 11 và gắn icon Sparkles lên thanh Taskbar/Alt+Tab khi cửa sổ vừa hiện."""
        hwnd = _get_native_hwnd(self._window)
        if hwnd:
            _set_win11_corner_preference(hwnd, rounded=True)
            ico_cand = os.path.join(get_bundle_root(), "packaging", "auraai.ico")
            if os.path.isfile(ico_cand):
                _apply_win32_window_icon(hwnd, ico_cand)

    def minimize(self) -> Dict[str, Any]:
        if self._window is not None:
            self._window.minimize()
        return {"ok": True}

    def toggle_maximize(self) -> Dict[str, Any]:
        """
        Phóng to vừa khít vùng làm việc (rcWork — KHÔNG BAO GIỜ che thanh Taskbar Windows)
        và thu gọn trả về đúng vị trí/kích thước trước đó.
        """
        if self._window is None:
            return {"ok": True, "maximized": self._maximized}

        hwnd = _get_native_hwnd(self._window)
        if os.name == "nt" and hwnd:
            user32 = ctypes.windll.user32
            SWP_NOZORDER = 0x0004
            SWP_SHOWWINDOW = 0x0040
            if not self._maximized:
                cur_rc = wintypes.RECT()
                if user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(cur_rc)):
                    self._saved_rect = (
                        cur_rc.left,
                        cur_rc.top,
                        max(900, cur_rc.right - cur_rc.left),
                        max(620, cur_rc.bottom - cur_rc.top),
                    )
                wx, wy, ww, wh = get_monitor_work_area_for_hwnd(hwnd)
                _set_win11_corner_preference(hwnd, rounded=False)
                user32.SetWindowPos(
                    wintypes.HWND(hwnd), 0, wx, wy, ww, wh, SWP_NOZORDER | SWP_SHOWWINDOW
                )
                self._maximized = True
            else:
                _set_win11_corner_preference(hwnd, rounded=True)
                if self._saved_rect:
                    sx, sy, sw, sh = self._saved_rect
                else:
                    wx, wy, ww, wh = get_monitor_work_area_for_hwnd(hwnd)
                    sw = min(1420, int(ww * 0.88))
                    sh = min(890, int(wh * 0.88))
                    sx = wx + (ww - sw) // 2
                    sy = wy + (wh - sh) // 2
                user32.SetWindowPos(
                    wintypes.HWND(hwnd), 0, sx, sy, sw, sh, SWP_NOZORDER | SWP_SHOWWINDOW
                )
                self._maximized = False
            return {"ok": True, "maximized": self._maximized}

        # Fallback cho non-Windows hoặc mock window trong unit tests
        if self._maximized:
            self._window.restore()
            self._maximized = False
        else:
            self._window.maximize()
            self._maximized = True
        return {"ok": True, "maximized": self._maximized}

    def is_maximized(self) -> bool:
        return self._maximized

    def close(self) -> Dict[str, Any]:
        if self._window is not None:
            self._window.destroy()
        return {"ok": True}

    def reload_app(self) -> Dict[str, Any]:
        if self._window is not None:
            self._window.load_url(f"{self._base_url}/?desktop=1")
        return {"ok": True}

    def open_data_dir(self) -> Dict[str, Any]:
        try:
            if os.name == "nt" and hasattr(os, "startfile"):
                os.startfile(self._data_dir)
            else:
                webbrowser.open(f"file://{self._data_dir}")
            return {"ok": True, "path": self._data_dir}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def open_public_blog(self) -> Dict[str, Any]:
        url = f"{self._base_url}/public/blog"
        webbrowser.open(url)
        return {"ok": True, "url": url}

    def get_info(self) -> Dict[str, Any]:
        return {
            "app": APP_TITLE,
            "version": APP_VERSION,
            "port": self._port,
            "base_url": self._base_url,
            "data_dir": self._data_dir,
            "maximized": self._maximized,
        }


def _build_splash_html() -> str:
    """Màn hình khởi động tràn viền đồng bộ 1 khối (nút điều khiển nổi góc trên phải, không thanh đen thừa)."""
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<title>{APP_TITLE}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', system-ui, sans-serif; }}
  html, body {{ height: 100%; background: #f4f6fb; color: #0f172a; overflow: hidden; user-select: none; }}
  .drag-top {{ position: fixed; top: 0; left: 0; right: 160px; height: 48px; z-index: 10; }}
  .win-pill {{
    position: fixed; top: 10px; right: 12px; z-index: 20;
    display: flex; align-items: center; background: rgba(255,255,255,0.88);
    border: 1px solid #e2e8f0; border-radius: 999px; padding: 3px 4px; gap: 2px;
    box-shadow: 0 2px 10px rgba(15,23,42,0.06);
  }}
  .tb-btn {{
    width: 28px; height: 28px; border: none; background: transparent; color: #475569;
    border-radius: 999px; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; font-size: 12px;
  }}
  .tb-btn:hover {{ background: #e2e8f0; color: #0f172a; }}
  .tb-btn.close:hover {{ background: #e81123; color: #fff; }}
  .center {{
    height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center;
    background: radial-gradient(circle at 50% 35%, rgba(79,70,229,0.10), transparent 55%), #f4f6fb;
    gap: 14px; text-align: center; padding: 24px;
    animation: splashIn 0.28s cubic-bezier(0.16, 1, 0.3, 1) forwards;
    transition: opacity 0.16s ease, transform 0.16s ease;
  }}
  body.fade-out .center {{ opacity: 0; transform: scale(0.975); }}
  @keyframes splashIn {{
    from {{ opacity: 0; transform: scale(0.95) translateY(8px); }}
    to {{ opacity: 1; transform: scale(1) translateY(0); }}
  }}
  .logo {{
    width: 56px; height: 56px; border-radius: 16px; background: linear-gradient(135deg, #3525cd, #4f46e5);
    display: flex; align-items: center; justify-content: center; font-size: 26px; font-weight: 800; color: #fff;
    box-shadow: 0 12px 28px rgba(79,70,229,0.28);
  }}
  h1 {{ font-size: 18px; font-weight: 700; letter-spacing: -0.02em; color: #0f172a; }}
  p {{ font-size: 12px; color: #64748b; max-width: 380px; line-height: 1.5; }}
  .spinner {{
    width: 24px; height: 24px; border: 2.5px solid #e0e7ff; border-top-color: #4f46e5;
    border-radius: 50%; animation: spin 0.75s linear infinite;
  }}
  @keyframes spin {{ to {{ transform: rotate(360deg); }} }}
  #err-box {{ display: none; margin-top: 8px; padding: 12px 16px; border-radius: 10px; background: #fff1f2; border: 1px solid #fecdd3; color: #be123c; font-size: 12px; max-width: 480px; }}
</style>
</head>
<body>
  <div class="drag-top pywebview-drag-region" ondblclick="window.pywebview?.api?.toggle_maximize()"></div>
  <div class="win-pill">
    <button class="tb-btn" title="Thu nhỏ" onclick="window.pywebview?.api?.minimize()">—</button>
    <button class="tb-btn" title="Phóng to" onclick="window.pywebview?.api?.toggle_maximize()">□</button>
    <button class="tb-btn close" title="Đóng" onclick="window.pywebview?.api?.close()">✕</button>
  </div>
  <div class="center">
    <div class="logo">
      <svg width="28" height="28" viewBox="0 0 24 24" fill="#ffffff" stroke="#ffffff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
        <path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>
        <path d="M20 3v4"/><path d="M22 5h-4"/>
        <circle cx="4" cy="19" r="1.4"/>
      </svg>
    </div>
    <h1>{APP_TITLE}</h1>
    <div class="spinner" id="spin"></div>
    <p id="status-txt">Đang khởi động động cơ AI cục bộ &amp; kết nối cơ sở dữ liệu...</p>
    <div id="err-box"></div>
  </div>
</body>
</html>"""


def run_headless_smoke(host: str, bound_sock: socket.socket, port: int, instance_id: str, report_path: Optional[str] = None) -> int:
    """
    Chế độ kiểm thử không cửa sổ (CI / Desktop Verification):
    Khởi động server thật trên socket độc quyền -> gọi /api/health, / (SPA), /public/blog -> tắt sạch -> xuất JSON.
    """
    base_url = f"http://{host}:{port}"
    server, thread = start_embedded_server(host, port, bound_socket=bound_sock)
    report: Dict[str, Any] = {"base_url": base_url, "instance_id": instance_id, "ok": False, "checks": {}}
    try:
        healthy, health_data = wait_for_server_health(
            base_url,
            timeout_sec=35.0,
            expected_instance_id=instance_id,
            server_thread=thread,
        )
        report["checks"]["health"] = {"ok": healthy, "data": health_data}

        spa_ok = False
        spa_len = 0
        try:
            with urllib.request.urlopen(f"{base_url}/", timeout=5.0) as r:
                body = r.read().decode("utf-8", errors="replace")
                spa_len = len(body)
                spa_ok = (r.status == 200) and ('id="root"' in body or "id='root'" in body)
        except Exception as exc:
            report["checks"]["spa_error"] = str(exc)
        report["checks"]["spa_root"] = {"ok": spa_ok, "bytes": spa_len}

        blog_ok = False
        try:
            with urllib.request.urlopen(f"{base_url}/public/blog", timeout=5.0) as r:
                bbody = r.read().decode("utf-8", errors="replace")
                blog_ok = (r.status == 200) and ("AuraAI Web Portal" in bbody)
        except Exception as exc:
            report["checks"]["blog_error"] = str(exc)
        report["checks"]["public_blog"] = {"ok": blog_ok}

        report["ok"] = bool(healthy and spa_ok and blog_ok)
    finally:
        stop_embedded_server(server, thread)

    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if report_path:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(encoded)
    try:
        print(encoded)
    except Exception:
        pass
    return 0 if report["ok"] else 1


def main(argv: Optional[list] = None) -> int:
    install_no_console_subprocess_hook()

    parser = argparse.ArgumentParser(description=f"{APP_TITLE} v{APP_VERSION} Desktop Launcher")
    parser.add_argument("--port", type=int, default=8765, help="Cổng localhost ưu tiên (mặc định 8765).")
    parser.add_argument("--data-dir", type=str, default="", help="Thư mục lưu dữ liệu riêng (AURAAI_DATA_DIR).")
    parser.add_argument("--force-sqlite", action="store_true", help="Ép dùng SQLite cục bộ (bỏ qua PostgreSQL).")
    parser.add_argument("--headless-smoke", action="store_true", help="Chạy kiểm tra tự động không mở cửa sổ GUI.")
    parser.add_argument("--smoke-report", type=str, default="", help="Đường dẫn file JSON xuất kết quả smoke test.")
    parser.add_argument("--browser-fallback", action="store_true", help="Mở bằng trình duyệt mặc định thay vì pywebview.")
    args = parser.parse_args(argv)

    if args.force_sqlite:
        os.environ["AURAAI_FORCE_SQLITE"] = "1"

    instance_id = uuid.uuid4().hex[:12]
    os.environ["AURAAI_INSTANCE_ID"] = instance_id

    env_info = bootstrap_desktop_environment(args.data_dir or None)
    log_path = os.path.join(env_info["data_dir"], "auraai_desktop.log")
    _ensure_safe_stdio(log_path)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8")],
    )
    logging.info(f"Khởi động {APP_TITLE} v{APP_VERSION} | instance={instance_id} | data_dir={env_info['data_dir']}")

    host = "127.0.0.1"
    bound_sock, port = bind_exclusive_socket(host=host, preferred=args.port)
    base_url = f"http://{host}:{port}"

    if args.headless_smoke:
        try:
            return run_headless_smoke(
                host=host,
                bound_sock=bound_sock,
                port=port,
                instance_id=instance_id,
                report_path=args.smoke_report or None,
            )
        except Exception:
            logging.exception("Lỗi khi chạy headless smoke test.")
            return 1

    if args.browser_fallback:
        server, thread = start_embedded_server(host, port, bound_socket=bound_sock)
        healthy, health_info = wait_for_server_health(base_url, timeout_sec=35.0, expected_instance_id=instance_id, server_thread=thread)
        if not healthy:
            logging.error(f"Không thể khởi động máy chủ nội bộ: {health_info}")
            stop_embedded_server(server, thread)
            return 1
        try:
            webbrowser.open(base_url)
            print(f"{APP_TITLE} đang chạy tại {base_url}. Nhấn Ctrl+C để thoát.")
            while thread.is_alive():
                time.sleep(0.5)
            return 0
        except KeyboardInterrupt:
            return 0
        finally:
            stop_embedded_server(server, thread)

    # Chế độ Desktop Native Frameless với Splash Screen tức thì + khởi động server nền
    server_holder: Dict[str, Any] = {"server": None, "thread": None}
    window_api = DesktopWindowAPI(data_dir=env_info["data_dir"], base_url=base_url, port=port)

    try:
        import webview

        window = webview.create_window(
            title=f"{APP_TITLE} v{APP_VERSION}",
            html=_build_splash_html(),
            js_api=window_api,
            width=1420,
            height=890,
            min_size=(1040, 680),
            frameless=True,
            easy_drag=False,
            shadow=True,
            background_color="#F4F6FB",
            text_select=True,
        )
        window_api.attach_window(window)

        def _boot_server_and_open_app():
            try:
                window_api.apply_initial_window_polish()
                srv, thr = start_embedded_server(host, port, bound_socket=bound_sock)
                server_holder["server"] = srv
                server_holder["thread"] = thr
                healthy, info = wait_for_server_health(
                    base_url,
                    timeout_sec=35.0,
                    expected_instance_id=instance_id,
                    server_thread=thr,
                )
                if healthy:
                    try:
                        window.evaluate_js("document.body.classList.add('fade-out');")
                        time.sleep(0.15)
                    except Exception:
                        pass
                    window.load_url(f"{base_url}/?desktop=1")
                else:
                    msg = json.dumps(f"Không khởi động được máy chủ nội bộ: {info.get('error', 'unknown')}")
                    window.evaluate_js(
                        f"document.getElementById('spin').style.display='none';"
                        f"var eb=document.getElementById('err-box');eb.style.display='block';eb.textContent={msg};"
                    )
            except Exception as exc:
                logging.exception(f"Lỗi khởi động server nền: {exc}")
                msg = json.dumps(f"Lỗi khởi động: {exc}")
                try:
                    window.evaluate_js(
                        f"document.getElementById('spin').style.display='none';"
                        f"var eb=document.getElementById('err-box');eb.style.display='block';eb.textContent={msg};"
                    )
                except Exception:
                    pass

        webview.start(func=_boot_server_and_open_app)
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        logging.exception(f"Lỗi mở cửa sổ Desktop WebView2 ({exc}), chuyển sang trình duyệt mặc định.")
        if server_holder["server"] is None:
            srv, thr = start_embedded_server(host, port, bound_socket=bound_sock)
            server_holder["server"] = srv
            server_holder["thread"] = thr
            wait_for_server_health(base_url, timeout_sec=30.0, expected_instance_id=instance_id, server_thread=thr)
        webbrowser.open(base_url)
        time.sleep(2.0)
        return 0
    finally:
        stop_embedded_server(server_holder["server"], server_holder["thread"])


if __name__ == "__main__":
    raise SystemExit(main())
