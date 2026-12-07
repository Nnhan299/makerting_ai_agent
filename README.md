# AuraAI — Hệ thống AI Multi-Agent Tự động hóa Marketing Đa kênh

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-104%20Endpoints-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18.3%20%2B%20Vite%205-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Gemini](https://img.shields.io/badge/LLM-Google%20Gemini%20API-8E75B2?logo=google&logoColor=white)
![Platform](https://img.shields.io/badge/Desktop-Windows%20pywebview-0078D4?logo=windows&logoColor=white)

**AuraAI** là nền tảng tự động hóa marketing vòng khép kín (*Closed-Loop Marketing Intelligence*) kết hợp kiến trúc **AI Multi-Agent**, **Legal RAG**, **Reflection Loop**, sản xuất **hình ảnh / video ngắn**, **xuất bản đa kênh** và **đo lường hiệu suất thực tế**. Hệ thống hỗ trợ chạy dưới dạng ứng dụng Web (FastAPI + React) lẫn phần mềm Desktop Windows độc lập (`AuraAI.exe`).

---

## Tính năng chính

- **Điều phối AI Multi-Agent vòng khép kín (`agents/`):**
  - *Market Intelligence & Dynamic Analyzer:* phân tích thị trường 16 mục có tra cứu nguồn web (`services/research_collector.py`), ma trận đối thủ, SWOT, rào cản tiêu dùng và kế hoạch GTM.
  - *Quantitative Engine & Campaign Planner:* trích xuất thực thể số liệu định lượng và lập kế hoạch chiến dịch 9 bước.
  - *Omnichannel Copywriter:* sinh nội dung quảng cáo thực tế theo 5 phong cách mạng xã hội (Branding, Review thật, POV Trend, Chốt đơn, Tương tác) cho Facebook, TikTok, Instagram, Website.
  - *Brand Auditor & Legal RAG:* kiểm duyệt tuân thủ thương hiệu và quy định quảng cáo kết hợp cơ sở tri thức pháp lý (`scripts/seed_legal_kb.py`), tự động kích hoạt **Reflection Loop** khi bài viết chưa đạt chuẩn.
- **AI Studio & quy trình duyệt bài chặt chẽ:**
  - Chỉnh sửa bài viết **2 chế độ**: *Tự gõ chỉnh sửa* hoặc *Sửa nội dung bằng AI* (`POST /api/posts/{post_id}/ai-edit`).
  - Phê duyệt độc lập theo từng bài (`Pending` → `Approved` / `Rejected` → `Published`); chặn xuất bản nếu bài chưa được duyệt.
  - Vòng học ngược *Lưu chỉnh sửa & Dạy AI* lưu ngữ cảnh vào bộ nhớ vector (`pgvector` / `services/vector_memory.py`).
- **AI Image Studio & Video Studio (`services/`):**
  - Tạo ảnh & poster đồ họa đa nhà cung cấp, ghép ảnh sản phẩm và kiểm duyệt an toàn thương hiệu.
  - Dựng video ngắn 5 bước với `edge-tts`, nhận dạng giọng nói STT, `imageio-ffmpeg`, kho nhạc nền BGM (`media/bgm/`), kiểm duyệt video KOC và adapter Video AI.
  - Hàng đợi tác vụ nền (`services/job_worker.py`) kiểm soát giới hạn đồng thời.
- **Xuất bản đa kênh & Lập lịch (`services/publishers/`, `services/scheduler.py`):**
  - Tự động đăng bài qua `APScheduler` hoặc đăng ngay lên **Facebook Fanpage** (Meta Graph API), **YouTube** (Data API v3 + OAuth2) và **Website / WordPress / Webhook**.
- **Đo lường hiệu suất & Cảnh báo (`services/analytics_service.py`):**
  - Biểu đồ tương tác **Recharts**, nhập dữ liệu CSV có kiểm định schema và phát hiện bất thường theo chỉ số **Z-score**.
- **Bảo mật & Phân quyền RBAC (`utils/auth.py`):**
  - Băm mật khẩu `PBKDF2-HMAC-SHA256`, xác thực JWT `HS256` qua cookie `HttpOnly` (`aura_access_token`) / Bearer token.
  - Bảo vệ đường dẫn `/media/*` chống *Path Traversal* và kiểm tra quyền sở hữu tài nguyên.
- **Đóng gói phần mềm Windows Desktop (`build_desktop.py`, `desktop_launcher.py`):**
  - Giao diện cửa sổ gốc `pywebview` tích hợp cụm nút điều khiển đồng bộ nền (`DesktopTitlebar.jsx`).
  - Đóng gói 1-click thành `dist/AuraAI/AuraAI.exe` (PyInstaller, nhúng sẵn `ffmpeg.exe`) và trình cài đặt Inno Setup (`packaging/AuraAI_Installer.iss`).

---

## Kiến trúc & luồng xử lý tổng quan

```mermaid
flowchart LR
    U[Người dùng Web / Desktop] --> FE[React 18 + Vite + Tailwind]
    FE -->|/api, /media, /public| API[FastAPI Backend\n104 Endpoints + RBAC/JWT]
    API --> ORCH[Orchestrator]
    ORCH --> A1[Market Intel\n& Planner]
    A1 --> A2[Copywriter\n5 Ads Styles]
    A2 <-->|Reflection Loop| A3[Brand Auditor\n& Legal RAG]
    API --> MEDIA[Image & Video Studio\nJob Worker + FFmpeg + TTS/STT]
    API --> PUB[Publishers & Scheduler\nFacebook / YouTube / Website]
    API --> DB[(PostgreSQL 16\n+ pgvector)]
    A2 -.->|Feedback Learning| DB
    API --> LLM[Google Gemini API\nFallback & Retry]
```

---

## Công nghệ sử dụng

| Lớp hệ thống | Công nghệ / Thư viện chính |
|---|---|
| **Backend API** | Python 3.11, FastAPI, Uvicorn, Pydantic v2, APScheduler |
| **Frontend UI** | React 18.3, Vite 5, Tailwind CSS 3.4, Recharts 3, Lucide Icons |
| **Cơ sở dữ liệu** | PostgreSQL 16 (`psycopg` v3) + `pgvector` (hỗ trợ SQLite fallback cho test) |
| **AI & Media** | Google Gemini API (`google-generativeai`), Pillow, `imageio-ffmpeg`, `edge-tts` |
| **Xuất bản MXH** | Meta Graph API (Facebook), YouTube Data API v3 (OAuth2), WordPress REST / Webhook |
| **Desktop & Triển khai** | `pywebview`, PyInstaller, Inno Setup, Docker Compose, Vercel (`vercel.json`) |
| **Kiểm thử** | `pytest`, Playwright E2E |

---

## Cấu trúc thư mục chính

```text
makerting_ai_agent/
├── api_server.py               # FastAPI server chính (104 endpoints: 43 GET, 54 POST, 4 DELETE, 2 PUT, 1 PATCH)
├── agents/                     # Hệ thống AI Multi-Agent (Orchestrator, Market Intel, Planner, Copywriter, Auditor...)
├── services/                   # Analytics, Vector Memory, Image/Video Studio, Job Worker, Scheduler
│   ├── publishers/             # Facebook, YouTube, Website/WordPress/Webhook publisher
│   └── video/                  # Short video producer, TTS, STT, KOC auditor, Video AI provider
├── database/                   # Kết nối DB, models, CRUD và SQL migrations
│   └── migrations/             # Các script nâng cấp schema & pgvector
├── utils/                      # Auth (PBKDF2/JWT) và LLMClient wrapper (retry, model fallback)
├── frontend/                   # Ứng dụng React + Vite (Botanical Forest UI, DesktopTitlebar)
│   ├── public/                 # Tài nguyên ảnh tĩnh giao diện
│   └── src/                    # Pages, components, API client, CSS
├── media/bgm/                  # Kho nhạc nền BGM mẫu cho Video Studio
├── scripts/                    # auth_youtube.py, check_providers.py, evaluate_compliance.py, seed_legal_kb.py
├── tests/                      # Bộ kiểm thử unit, integration, hardening, RBAC và Playwright E2E
├── packaging/                  # Script Inno Setup (AuraAI_Installer.iss)
├── build_desktop.py            # Script build ứng dụng Windows (dist/AuraAI/AuraAI.exe)
├── desktop_launcher.py         # Trình khởi chạy desktop pywebview tích hợp FastAPI backend
├── docker-compose.yml          # Triển khai container PostgreSQL + Backend + Frontend
├── Dockerfile.backend          # Docker image cho FastAPI backend
├── Dockerfile.frontend         # Docker image cho React frontend
├── requirements.txt            # Thư viện Python backend
└── .env.example                # Mẫu biến môi trường (không chứa khóa thật)
```

---

## Hướng dẫn cài đặt & khởi chạy

### 1. Yêu cầu môi trường
- **Python** `3.11+`
- **Node.js** `18+` & `npm`
- **PostgreSQL** `16` (khuyến nghị cài extension `pgvector`; hệ thống có fallback embedding khi thiếu extension)
- Khóa **Google Gemini API** (`GEMINI_API_KEY`)

### 2. Cấu hình biến môi trường
Sao chép `.env.example` thành `.env` và điền thông tin tương ứng:

```powershell
Copy-Item .env.example .env
```

Một số biến môi trường quan trọng:

| Biến | Mô tả |
|---|---|
| `GEMINI_API_KEY` | Khóa API Google Gemini (bắt buộc cho tác vụ AI live) |
| `GEMINI_MODEL` / `GEMINI_FALLBACK_MODEL` | Model chính (`gemini-3-flash-preview`) và dự phòng (`gemini-3.1-flash-lite`) |
| `DATABASE_URL` | Chuỗi kết nối PostgreSQL (`postgresql://user:pass@localhost:5432/marketing_ai`) |
| `JWT_SECRET` | Chuỗi bí mật ký JWT (để trống hệ thống sẽ tự sinh vào `data/.jwt_secret`) |
| `CORS_ORIGINS` | Danh sách origin được phép gọi API (mặc định `localhost:3000`, `localhost:5173`) |
| `FB_PAGE_ID`, `FB_PAGE_ACCESS_TOKEN` | Cấu hình đăng bài Facebook Fanpage *(tùy chọn)* |
| `YT_CLIENT_SECRETS_FILE`, `YT_TOKEN_FILE` | Cấu hình YouTube OAuth2 (`python scripts/auth_youtube.py`) *(tùy chọn)* |
| `WP_SITE_URL`, `WP_USERNAME`, `WP_APP_PASSWORD` | Cấu hình đăng bài WordPress *(tùy chọn)* |
| `WEBHOOK_PUBLISH_URL`, `WEBHOOK_SECRET` | Cấu hình xuất bản qua Webhook *(tùy chọn)* |

> **Lưu ý bảo mật:** File `.env`, `data/.jwt_secret` và dữ liệu database cục bộ đã được chặn trong `.gitignore`. Không commit khóa API hoặc mật khẩu thật lên kho lưu trữ.

### 3. Chạy Backend (FastAPI — Port `8000`)

```powershell
py -3.11 -m pip install -r requirements.txt
py -3.11 database/migrations/apply_migration.py
py -3.11 scripts/seed_legal_kb.py
py -3.11 -m uvicorn api_server:app --host 0.0.0.0 --port 8000
```

Tài liệu API tự động (Swagger UI): `http://localhost:8000/docs`

### 4. Chạy Frontend (React + Vite — Port `3000`)

```powershell
cd frontend
npm install
npm run dev
```

Truy cập ứng dụng tại `http://localhost:3000` (Vite tự proxy `/api`, `/media`, `/public` sang `http://localhost:8000`).

### 5. Chạy nhanh bằng Docker Compose

```powershell
docker compose up --build
```

### 6. Đóng gói ứng dụng Windows Desktop (`AuraAI.exe`)

```powershell
# Build đầy đủ (React + icon + nhúng FFmpeg + PyInstaller)
py -3.11 build_desktop.py

# Hoặc bỏ qua bước build frontend nếu frontend/dist đã có sẵn
py -3.11 build_desktop.py --skip-frontend

# Kiểm tra khởi chạy nhanh ở chế độ headless
.\dist\AuraAI\AuraAI.exe --headless-smoke
```

Để tạo file bộ cài Windows (`.exe`), mở `packaging/AuraAI_Installer.iss` bằng **Inno Setup**.

---

## Kiểm thử & công cụ hỗ trợ

```powershell
# Chạy kiểm thử tự động offline (mock LLM)
$env:TESTING = "1"
py -3.11 -m pytest tests/test_database_crud.py tests/test_v3_closed_loop.py tests/test_v3_1_phase5_e2e_security.py tests/test_v3_2_hardening.py tests/test_v3_3_publishing_desktop_rbac.py

# Kiểm tra kết nối các nhà cung cấp AI / dịch vụ ngoài
py -3.11 scripts/check_providers.py

# Đánh giá độ chính xác bộ kiểm duyệt tuân thủ thương hiệu
py -3.11 scripts/evaluate_compliance.py
```

---

## Tác giả

- **Sinh viên thực hiện:** Ngô Đức Nhân (`2251220268` — Lớp `22CT3`)
- **Đơn vị:** Trường Đại học Kiến trúc Đà Nẵng (DAU)
- **Liên hệ:** `nhan_2251220268@dau.edu.vn`
