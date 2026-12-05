"""
build_desktop.py — Script đóng gói tự động AuraAI Marketing Studio thành phần mềm Windows (`dist/AuraAI/AuraAI.exe`).

Quy trình tự động 4 bước:
1. Build giao diện React (`npm run build` trong `frontend/`) tạo thư mục tĩnh `frontend/dist`.
2. Tạo biểu tượng ứng dụng `packaging/auraai.ico` (bằng Pillow nếu chưa có).
3. Tìm binary `ffmpeg.exe` thật từ `imageio_ffmpeg` để nhúng thẳng vào phần mềm (người dùng cuối không cần cài FFmpeg).
4. Chạy `PyInstaller` đóng gói thành bộ phần mềm độc lập `dist/AuraAI/AuraAI.exe` (chạy 1-click trên Windows 10/11).

Cách dùng:
    py -3.11 build_desktop.py
    py -3.11 build_desktop.py --skip-frontend   # nếu frontend/dist đã build sẵn
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = REPO_ROOT / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist"
PACKAGING_DIR = REPO_ROOT / "packaging"
ICON_PATH = PACKAGING_DIR / "auraai.ico"


def _sample_quad_bezier(p0, p1, p2, steps: int = 24):
    pts = []
    for i in range(steps + 1):
        t = i / float(steps)
        u = 1.0 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def _build_sparkle_polygon(cx: float, cy: float, r_outer: float, r_inner: float):
    """Tạo ngôi sao 4 cánh cong mềm (khớp biểu tượng Sparkles trong AuraAI)."""
    top = (cx, cy - r_outer)
    right = (cx + r_outer, cy)
    bottom = (cx, cy + r_outer)
    left = (cx - r_outer, cy)
    c_tr = (cx + r_inner, cy - r_inner)
    c_br = (cx + r_inner, cy + r_inner)
    c_bl = (cx - r_inner, cy + r_inner)
    c_tl = (cx - r_inner, cy - r_inner)
    pts = []
    pts.extend(_sample_quad_bezier(top, c_tr, right))
    pts.extend(_sample_quad_bezier(right, c_br, bottom)[1:])
    pts.extend(_sample_quad_bezier(bottom, c_bl, left)[1:])
    pts.extend(_sample_quad_bezier(left, c_tl, top)[1:])
    return pts


def generate_app_icon(out_ico: Path, force: bool = True) -> Path:
    """Tạo biểu tượng .ico sắc nét khớp 100% logo Sparkles bên trong AuraAI (4x supersampled)."""
    out_ico.parent.mkdir(parents=True, exist_ok=True)
    if out_ico.is_file() and not force:
        return out_ico
    try:
        from PIL import Image, ImageDraw

        # Vẽ ở độ phân giải 1024x1024 (4x supersampling) rồi hạ mẫu LANCZOS để nét mượt sắc như vector
        s = 1024
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # Nền bo góc Indigo (#4F46E5 — đồng nhất bg-indigo-600 của logo trong app)
        pad = 44
        radius = 224
        draw.rounded_rectangle((pad, pad, s - pad, s - pad), radius=radius, fill=(79, 70, 229, 255))

        # Ngôi sao 4 cánh chính ở trung tâm hơi lệch trái dưới (giống Lucide Sparkles)
        main_star = _build_sparkle_polygon(cx=s * 0.455, cy=s * 0.535, r_outer=s * 0.255, r_inner=s * 0.048)
        draw.polygon(main_star, fill=(255, 255, 255, 255))

        # Ngôi sao 4 cánh nhỏ ở góc trên phải
        small_star = _build_sparkle_polygon(cx=s * 0.745, cy=s * 0.285, r_outer=s * 0.115, r_inner=s * 0.028)
        draw.polygon(small_star, fill=(255, 255, 255, 255))

        # Chấm tròn sáng ở góc dưới trái
        dot_cx, dot_cy, dot_r = s * 0.255, s * 0.745, s * 0.052
        draw.ellipse((dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r), fill=(255, 255, 255, 255))

        img_256 = img.resize((256, 256), Image.Resampling.LANCZOS)
        img_256.save(out_ico, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
        print(f"[OK] Đã tạo biểu tượng Sparkles chuẩn logo app: {out_ico}")
    except Exception as exc:
        print(f"[WARN] Không tạo được icon tùy chỉnh ({exc}), dùng icon mặc định.")
    return out_ico


def build_frontend() -> None:
    """Chạy `npm run build` để tạo `frontend/dist` mới nhất."""
    npm_exe = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm_exe:
        raise RuntimeError("Không tìm thấy `npm` trong PATH. Vui lòng cài Node.js hoặc chạy với --skip-frontend.")
    print("[1/3] Đang build giao diện React (frontend/dist)...")
    res = subprocess.run([npm_exe, "run", "build"], cwd=str(FRONTEND_DIR))
    if res.returncode != 0:
        raise RuntimeError(f"`npm run build` thất bại với mã thoát {res.returncode}.")
    if not (FRONTEND_DIST / "index.html").is_file():
        raise RuntimeError("Build frontend xong nhưng không thấy frontend/dist/index.html.")
    print("[OK] Đã tạo frontend/dist thành công.")


def resolve_ffmpeg_binary() -> Path | None:
    """Tìm binary FFmpeg thật từ imageio_ffmpeg để đóng gói cùng AuraAI.exe."""
    try:
        import imageio_ffmpeg
        exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
        if exe.is_file():
            return exe
    except Exception:
        pass
    which_ff = shutil.which("ffmpeg.exe") or shutil.which("ffmpeg")
    return Path(which_ff) if which_ff else None


def run_pyinstaller(console: bool = False, clean: bool = True) -> Path:
    """Chạy PyInstaller đóng gói toàn bộ ứng dụng thành `dist/AuraAI/AuraAI.exe`."""
    print("[2/3] Chuẩn bị tài nguyên nhúng & danh sách module PyInstaller...")
    icon_file = generate_app_icon(ICON_PATH)
    ffmpeg_bin = resolve_ffmpeg_binary()
    sep = ";" if os.name == "nt" else ":"

    add_data = [
        f"{FRONTEND_DIST}{sep}frontend/dist",
        f"{REPO_ROOT / 'media' / 'bgm'}{sep}media/bgm",
        f"{REPO_ROOT / 'database' / 'migrations'}{sep}database/migrations",
        f"{REPO_ROOT / '.env.example'}{sep}.",
    ]
    if (REPO_ROOT / "config.yaml").is_file():
        add_data.append(f"{REPO_ROOT / 'config.yaml'}{sep}.")
    if icon_file.is_file():
        add_data.append(f"{icon_file}{sep}packaging")
    sample_video = REPO_ROOT / "media" / "generated_videos" / "999.mp4"
    if sample_video.is_file():
        add_data.append(f"{sample_video}{sep}media/generated_videos")

    add_binary = []
    if ffmpeg_bin and ffmpeg_bin.is_file():
        # Copy tạm ra tên chuẩn ffmpeg.exe để desktop_launcher tìm chính xác tại bin/ffmpeg.exe
        tmp_bin_dir = REPO_ROOT / "build" / "_bundled_bin"
        tmp_bin_dir.mkdir(parents=True, exist_ok=True)
        norm_ff = tmp_bin_dir / "ffmpeg.exe"
        shutil.copy2(ffmpeg_bin, norm_ff)
        add_binary.append(f"{norm_ff}{sep}bin")
        print(f"[OK] Sẽ nhúng FFmpeg thật: {ffmpeg_bin.name} -> bin/ffmpeg.exe")

    hidden_imports = [
        "api_server",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "fastapi",
        "starlette",
        "pydantic",
        "multipart",
        "python_multipart",
        "apscheduler.schedulers.background",
        "apscheduler.triggers.interval",
        "apscheduler.triggers.cron",
        "apscheduler.executors.pool",
        "apscheduler.jobstores.memory",
        "psycopg",
        "psycopg_binary",
        "edge_tts",
        "PIL",
        "numpy",
        "httpx",
        "requests",
        "yaml",
        "dotenv",
        "webview",
        "openpyxl",
        "docx",
        "pypdf",
        "googleapiclient.discovery",
        "googleapiclient.http",
        "google.oauth2.credentials",
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
    ]
    if clean:
        cmd.append("--clean")
    cmd.extend([
        "--onedir",
        "--name", "AuraAI",
        "--windowed" if not console else "--console",
        "--collect-submodules", "agents",
        "--collect-submodules", "database",
        "--collect-submodules", "services",
        "--collect-submodules", "utils",
        "--collect-all", "webview",
        "--exclude-module", "pytest",
        "--exclude-module", "playwright",
        "--exclude-module", "streamlit",
        "--exclude-module", "tkinter",
        "--exclude-module", "matplotlib",
    ])
    if icon_file.is_file():
        cmd.extend(["--icon", str(icon_file)])
    for item in add_data:
        cmd.extend(["--add-data", item])
    for item in add_binary:
        cmd.extend(["--add-binary", item])
    for hi in hidden_imports:
        cmd.extend(["--hidden-import", hi])
    cmd.append(str(REPO_ROOT / "desktop_launcher.py"))

    print("[3/3] Đang chạy PyInstaller để đóng gói dist/AuraAI/AuraAI.exe ...")
    res = subprocess.run(cmd, cwd=str(REPO_ROOT))
    if res.returncode != 0:
        raise RuntimeError(f"PyInstaller thất bại với mã thoát {res.returncode}.")

    exe_path = REPO_ROOT / "dist" / "AuraAI" / "AuraAI.exe"
    if not exe_path.is_file():
        raise RuntimeError(f"Không tìm thấy tệp thực thi đầu ra tại {exe_path}.")
    print(f"[SUCCESS] Đã đóng gói phần mềm thành công: {exe_path}")
    return exe_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Đóng gói AuraAI Desktop App (.exe)")
    parser.add_argument("--skip-frontend", action="store_true", help="Bỏ qua bước npm run build nếu đã build sẵn.")
    parser.add_argument("--console", action="store_true", help="Giữ cửa sổ console để debug (mặc định tắt console).")
    parser.add_argument("--fast", action="store_true", help="Tái sử dụng cache PyInstaller để build lại nhanh.")
    args = parser.parse_args()

    if not args.skip_frontend:
        build_frontend()
    elif not (FRONTEND_DIST / "index.html").is_file():
        raise RuntimeError("Đã chọn --skip-frontend nhưng chưa có frontend/dist/index.html.")

    exe_path = run_pyinstaller(console=args.console, clean=not args.fast)
    print(f"\nHướng dẫn chạy thử:")
    print(f"  1) Mở phần mềm trực tiếp:  {exe_path}")
    print(f"  2) Kiểm tra smoke headless: {exe_path} --headless-smoke --force-sqlite --smoke-report build/smoke.json")
    print(f"  3) Tạo bộ cài AuraAI_Setup.exe: mở packaging/AuraAI_Installer.iss bằng Inno Setup 6.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
