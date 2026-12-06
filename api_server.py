from __future__ import annotations
"""
FastAPI Backend Server kết nối trực tiếp với PostgreSQL / SQLite thông qua database/crud.py.
Đồng bộ thời gian thực giữa giao diện React (port 3000) và Streamlit (port 8501).
"""

import os
import sys
import time
import json
import asyncio
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from pydantic import BaseModel
from fastapi import FastAPI, HTTPException, Query, Body, File, UploadFile, Form, BackgroundTasks, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger("api_server")

# Đảm bảo import được module database
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database.connection import (
    get_connection,
    get_db_type,
    is_postgres_available,
    get_database_diagnostics,
    test_postgres_connection,
    reconnect_database,
)
import database.crud as crud
from agents.dynamic_market_analyzer import analyze_swot, analyze_competitors, analyze_stp
from utils.llm_client import LLMClient
from utils.auth import (
    AUTH_COOKIE_NAME,
    AuthTokenError,
    create_access_token,
    verify_access_token,
    extract_token_from_request,
    DEFAULT_TOKEN_TTL_SEC,
    REMEMBER_TOKEN_TTL_SEC,
)
from agents.orchestrator import AgentOrchestrator
from services.vector_memory import save_brand_memory, search_brand_memory, search_legal_rules
from services.scheduler import publish_post_now, sync_post_metrics_now, start_scheduler, shutdown_scheduler
from services.video.short_video_producer import produce_short_video, MEDIA_ROOT
from services.video.koc_video_auditor import audit_koc_video, UPLOAD_KOC_DIR
from services.job_worker import job_worker, recover_orphaned_jobs


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Khôi phục các tác vụ nền bị treo 'running' từ lần restart trước
    try:
        conn_rec = get_connection()
        try:
            recover_orphaned_jobs(conn_rec)
        finally:
            conn_rec.close()
    except Exception as e:
        print(f"[WARN] Job recovery startup: {e}")
    # Seed dữ liệu mẫu PureGlow nếu DB trống (thay thế @app.on_event("startup") đã deprecated)
    try:
        seed_pureglow_if_needed()
    except Exception as e:
        print(f"[WARN] Seed startup: {e}")
    # Khởi động tác vụ nền APScheduler
    try:
        start_scheduler()
    except Exception as e:
        print(f"[WARN] Scheduler startup: {e}")
    yield
    # Dọn dẹp và dừng worker nền + scheduler khi tắt server
    try:
        job_worker.shutdown()
    except Exception:
        pass
    try:
        shutdown_scheduler()
    except Exception:
        pass


app = FastAPI(
    title="Aura Marketing AI Agent API",
    description="REST API kết nối cơ sở dữ liệu PostgreSQL & SQLite cho hệ thống Marketing AI v3.0",
    version="3.0.0",
    lifespan=lifespan
)

# Cho phép CORS giới hạn theo danh sách nguồn tin cậy (cấu hình qua CORS_ORIGINS trong .env)
_DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
_ENV_CORS = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
CORS_ALLOWED_ORIGINS = _ENV_CORS if _ENV_CORS else _DEFAULT_CORS_ORIGINS

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-User-Role", "X-User-Id", "Accept"],
)

# Khởi tạo thư mục lưu media (hỗ trợ AURAAI_DATA_DIR / MEDIA_DIR khi chạy bản Desktop đóng gói)
os.makedirs(os.path.abspath(os.getenv("MEDIA_DIR", "media")), exist_ok=True)
os.makedirs(UPLOAD_KOC_DIR, exist_ok=True)


def _is_strict_jwt_auth() -> bool:
    """Bật xác thực JWT bắt buộc trong môi trường vận hành thật (tắt fallback header ẩn danh)."""
    if os.getenv("ENFORCE_JWT_AUTH", "").strip() == "1":
        return True
    if os.getenv("ENFORCE_JWT_AUTH", "").strip() == "0":
        return False
    return os.getenv("TESTING") != "1"


def _get_current_actor(request: Request, fallback_role: Optional[str] = None) -> Dict[str, Any]:
    """
    Xác định danh tính người gọi API.
    - Nếu có JWT (Authorization Bearer / Cookie / query token): BẮT BUỘC xác thực chữ ký HS256 & hạn exp.
      Token sai/hết hạn luôn trả 401; vai trò và user_id lấy hoàn toàn từ JWT (không thể giả mạo X-User-Role).
    - Nếu không có JWT: trả trạng thái authenticated=False (chỉ dùng header trong chế độ TESTING=1 tương thích ngược).
    """
    token = extract_token_from_request(request)
    if token:
        try:
            claims = verify_access_token(token)
        except AuthTokenError as exc:
            raise HTTPException(
                status_code=401,
                detail={"code": "INVALID_TOKEN", "message": str(exc)},
            )
        return {
            "authenticated": True,
            "user_id": str(claims.get("uid") or claims.get("sub") or ""),
            "username": str(claims.get("username") or ""),
            "role": str(claims.get("role") or "Content Creator"),
            "source": "jwt",
        }

    hdr_role = (request.headers.get("X-User-Role") or fallback_role or "").strip()
    hdr_uid = (request.headers.get("X-User-Id") or "").strip()
    return {
        "authenticated": False,
        "user_id": hdr_uid,
        "username": "",
        "role": hdr_role,
        "source": "header" if hdr_role else "anonymous",
    }


def _require_roles(
    request: Request,
    allowed_roles: set,
    fallback_role: Optional[str] = None,
    require_explicit_in_testing: bool = False,
) -> Dict[str, Any]:
    """Kiểm tra phân quyền RBAC nghiêm ngặt (ưu tiên JWT; chặn giả mạo header ở chế độ production)."""
    actor = _get_current_actor(request, fallback_role=fallback_role)
    role_lower = (actor.get("role") or "").strip().lower()

    if actor["authenticated"]:
        if role_lower not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "FORBIDDEN_ROLE",
                    "message": "Tài khoản hiện tại không có quyền thực hiện thao tác này.",
                    "current_role": actor.get("role") or "unknown",
                },
            )
        return actor

    # Chế độ production (TESTING != 1): BẮT BUỘC phải có JWT hợp lệ, từ chối hoàn toàn header tự khai báo
    if _is_strict_jwt_auth():
        raise HTTPException(
            status_code=401,
            detail={
                "code": "AUTH_REQUIRED",
                "message": "Yêu cầu đăng nhập (Authorization: Bearer JWT hợp lệ) để thực hiện thao tác quản trị.",
            },
        )

    # Chế độ kiểm thử tự động (TESTING=1) tương thích ngược với bộ test cũ
    if role_lower:
        if role_lower not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "FORBIDDEN_ROLE",
                    "message": "Vai trò hiện tại không có quyền thực hiện thao tác này.",
                    "current_role": actor.get("role") or "unknown",
                },
            )
    elif require_explicit_in_testing:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "FORBIDDEN_ROLE",
                "message": "Thiếu thông tin vai trò được phép thực hiện thao tác này.",
                "current_role": "unknown",
            },
        )
    return actor


@app.get("/media/{file_path:path}")
def serve_protected_media(file_path: str, request: Request):
    """
    Phục vụ tệp trong thư mục media/ có kiểm soát Path Traversal và phân quyền RBAC theo media_assets.
    - Chặn tuyệt đối ../ hoặc tệp ẩn (.env, .jwt_secret...).
    - Tài nguyên nhạy cảm (uploaded_koc/, research_docs/) yêu cầu phiên đăng nhập JWT ở chế độ production.
    - Vai trò Content Creator chỉ xem được tài nguyên thuộc owner_id của mình hoặc tài nguyên dùng chung.
    """
    clean_rel = (file_path or "").replace("\\", "/").lstrip("/")
    if not clean_rel or any(part in ("..", ".") or part.startswith(".") for part in clean_rel.split("/")):
        raise HTTPException(status_code=400, detail="Đường dẫn tài nguyên media không hợp lệ.")

    media_root = os.path.abspath(os.getenv("MEDIA_DIR", "media"))
    full_path = os.path.abspath(os.path.join(media_root, clean_rel))
    try:
        if os.path.commonpath([media_root, full_path]) != media_root:
            raise HTTPException(status_code=403, detail="Từ chối truy cập ngoài không gian media.")
    except ValueError:
        raise HTTPException(status_code=403, detail="Từ chối truy cập ngoài không gian media.")

    if not os.path.isfile(full_path):
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp media yêu cầu.")

    actor = _get_current_actor(request)
    is_private_dir = clean_rel.startswith(("uploaded_koc/", "research_docs/"))

    # Tra cứu metadata chủ sở hữu trong media_assets (nếu có)
    asset_owner = None
    try:
        conn = get_connection()
        try:
            is_pg = get_db_type(conn) == "postgres"
            ph = "%s" if is_pg else "?"
            cur = conn.cursor()
            cur.execute(
                f"SELECT owner_id FROM media_assets WHERE file_url = {ph} ORDER BY id DESC LIMIT 1",
                (f"/media/{clean_rel}",),
            )
            row = cur.fetchone()
            cur.close()
            if row:
                asset_owner = row["owner_id"] if isinstance(row, dict) else row[0]
        finally:
            conn.close()
    except Exception:
        asset_owner = None

    if _is_strict_jwt_auth() and (is_private_dir or asset_owner) and not actor["authenticated"]:
        raise HTTPException(
            status_code=401,
            detail={"code": "AUTH_REQUIRED", "message": "Cần đăng nhập để truy cập tệp media nội bộ."},
        )

    actor_role = (actor.get("role") or "").strip().lower()
    actor_uid = str(actor.get("user_id") or "").strip()
    actor_uname = str(actor.get("username") or "").strip()
    if actor_role == "content creator" and asset_owner:
        allowed_owners = {x for x in (actor_uid, actor_uname) if x}
        if str(asset_owner).strip() not in allowed_owners:
            raise HTTPException(
                status_code=403,
                detail="Content Creator không có quyền truy cập tệp media thuộc sở hữu người khác.",
            )

    return FileResponse(full_path, headers={"Cache-Control": "private, max-age=300"})


# ============================================================
# === SEEDING TỰ ĐỘNG NẾU CƠ SỞ DỮ LIỆU CHƯA CÓ PUREGLOW 2026 ===
# ============================================================

def seed_pureglow_if_needed():
    """Kiểm tra và tự động khởi tạo tài khoản mặc định, Brand Rules & dữ liệu mẫu khi DB mới trống."""
    try:
        conn = get_connection()
        try:
            # 1. Tạo tài khoản mặc định nếu bảng users hoàn toàn trống (hữu ích cho bản Desktop cài mới)
            existing_users = crud.get_all_users(conn)
            if not existing_users:
                for uname, pwd, fname, email, role in [
                    ("admin", "admin123", "Quản trị viên AuraAI", "admin@aura.ai", "Admin"),
                    ("lead", "lead123", "Trưởng nhóm Marketing", "lead@aura.ai", "Marketing Lead"),
                    ("creator", "creator123", "Chuyên viên Nội dung", "creator@aura.ai", "Content Creator"),
                ]:
                    try:
                        crud.create_user(conn, uname, pwd, fname, email=email, role=role)
                    except Exception:
                        pass

            # 2. Tạo Brand Rule trước để bảo đảm khóa ngoại rule_id hợp lệ trên SQLite mới
            rules = crud.get_all_brand_rules(conn)
            has_cosmetic_rule = any("Dược" in (r.get("rule_name") or "") for r in rules)
            default_rule_id = rules[0].get("id") if rules else None
            if not has_cosmetic_rule:
                print("[API] Seeding Cosmetic Brand Rule...")
                default_rule_id = crud.create_brand_rule(
                    conn,
                    rule_name="Quy định Dược Mỹ phẩm VN 2026",
                    forbidden_words="cam kết 100%, chữa khỏi hoàn toàn, đặc trị vĩnh viễn, số 1 Việt Nam, thần dược, trị dứt điểm",
                    mandatory_keywords="PureGlow, Serum B5, Phục hồi da, Đã kiểm nghiệm da liễu",
                    tone_of_voice="Chuyên gia & Thân thiện"
                )

            # 3. Seed chiến dịch mẫu nếu chưa có
            camps = crud.get_all_campaigns(conn)
            has_pureglow = any("PureGlow" in (c.get("name") or "") for c in camps)
            if not has_pureglow:
                print("[API] Seeding Serum PureGlow 2026 into database...")
                camp_id = crud.create_campaign(
                    conn,
                    name="Serum PureGlow 2026",
                    product_name="Serum Niacinamide 10% + Ceramide Duo",
                    target_audience="Phụ nữ 25-35 • Da nhạy cảm, mong muốn phục hồi hàng rào ẩm",
                    budget="$15,000 USD",
                    channels="Facebook, TikTok, Instagram",
                    start_date="2026-10-10",
                    end_date="2026-11-10"
                )
                crud.update_campaign_status(conn, camp_id, "In-Progress")

                sample_posts = [
                    {
                        "campaign_id": camp_id,
                        "stage": "Teaser",
                        "channel": "TikTok",
                        "title": "Đánh thức làn da căng bóng chuẩn thủy tinh chỉ sau 14 ngày",
                        "content": "✨ Đánh thức làn da căng bóng chuẩn thủy tinh chỉ sau 14 ngày cùng Siêu Tinh Chất Phục Hồi PureGlow Serum 2026! Công thức Niacinamide 10% kết hợp Ceramide tinh khiết giúp củng cố hàng rào ẩm tự nhiên.",
                        "scheduled_date": "2026-10-13",
                        "media_url": "https://images.unsplash.com/photo-1620916566398-39f1143ab7be?w=600&auto=format&fit=crop&q=80"
                    },
                    {
                        "campaign_id": camp_id,
                        "stage": "Teaser",
                        "channel": "Facebook",
                        "title": "Hé lộ thành phần Niacinamide 10% + Zinc Duo",
                        "content": "Thời tiết giao mùa khiến da bạn khô ráp, mẩn đỏ và căng rát? Đừng bỏ qua những tín hiệu cảnh báo này. Cùng PureGlow khám phá công thức cấp ẩm đa tầng.",
                        "scheduled_date": "2026-10-14",
                        "media_url": "https://images.unsplash.com/photo-1556228720-195a672e8a03?w=600&auto=format&fit=crop&q=80"
                    },
                    {
                        "campaign_id": camp_id,
                        "stage": "Teaser",
                        "channel": "TikTok",
                        "title": "Serum Glow & Kháng Viêm Dịu Nhẹ Cho Da Nhạy Cảm",
                        "content": "Da nhạy cảm cần sự chăm sóc đặc biệt. Trải nghiệm cảm giác nhẹ tênh ngay sau khi thoa với công nghệ Micro-Drop độc quyền.",
                        "scheduled_date": "2026-10-15",
                        "media_url": "https://images.unsplash.com/photo-1512290900672-1f41e57c66d8?w=600&auto=format&fit=crop&q=80"
                    },
                    {
                        "campaign_id": camp_id,
                        "stage": "Launch",
                        "channel": "Instagram",
                        "title": "Carousel: Routine 7 ngày phục hồi màng ẩm chuyên sâu",
                        "content": "Khám phá bí mật phức hợp B5 + HA Nano đa tầng. Serum PureGlow mang lại hiệu quả thẩm thấu sâu đến tầng trung bì nhờ công nghệ Nano tiên tiến.",
                        "scheduled_date": "2026-10-16",
                        "media_url": "https://images.unsplash.com/photo-1522337360788-8b13dee7a37e?w=600&auto=format&fit=crop&q=80"
                    },
                    {
                        "campaign_id": camp_id,
                        "stage": "Launch",
                        "channel": "TikTok",
                        "title": "KOC Unboxing Box Quà Hạn Giờ 100 Suất Ra Mắt",
                        "content": "Chỉ còn 48H: Nhận ngay quà tặng trải nghiệm giới hạn cho 100 đơn hàng đầu tiên trong tuần lễ ra mắt chính thức!",
                        "scheduled_date": "2026-10-17",
                        "media_url": "https://images.unsplash.com/photo-1556228720-195a672e8a03?w=600&auto=format&fit=crop&q=80"
                    }
                ]
                post_ids = crud.create_posts_bulk(conn, sample_posts)
                for pid in post_ids:
                    crud.create_audit_log(
                        conn,
                        post_id=pid,
                        rule_id=default_rule_id,
                        compliance_score=96.5,
                        violations_json=[],
                        suggestions="Bản thảo an toàn chuẩn quy định quảng cáo Dược Mỹ Phẩm 2026."
                    )
        finally:
            conn.close()
    except Exception as e:
        print(f"[API] Seed check exception: {e}")


# ============================================================
# === SCHEMAS CHO REQUEST / RESPONSE ===
# ============================================================

class CampaignCreateRequest(BaseModel):
    name: str
    product_name: str
    target_audience: Optional[str] = ""
    budget: Optional[Any] = "$15,000 USD"
    channels: Optional[Any] = "Facebook, TikTok, Instagram"
    status: Optional[str] = "In-Progress"
    start_date: Optional[str] = None
    end_date: Optional[str] = None

class CampaignUpdateRequest(BaseModel):
    name: Optional[str] = None
    product_name: Optional[str] = None
    target_audience: Optional[str] = None
    budget: Optional[Any] = None
    channels: Optional[Any] = None
    status: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None

class PostUpdateRequest(BaseModel):
    title: Optional[str] = None
    hook: Optional[str] = None
    content: Optional[str] = None
    hashtags: Optional[List[str]] = None
    ad_meta: Optional[Dict[str, Any]] = None
    post_kind: Optional[str] = None
    disclosure_label: Optional[str] = None
    compliance_score: Optional[float] = None
    status: Optional[str] = None
    media_url: Optional[str] = None

class RewritePostStyleRequest(BaseModel):
    ad_style: str = "branding"
    target_channel: Optional[str] = None
    custom_note: Optional[str] = ""
    brand_rule_id: Optional[int] = 1

class AiEditPostRequest(BaseModel):
    instruction: str
    scope: str = "all"
    ad_style: Optional[str] = "keep"
    brand_rule_id: Optional[int] = 1
    current_draft: Optional[Dict[str, Any]] = None

class PostFeedbackRequest(BaseModel):
    feedback_note: Optional[str] = ""
    edited_content: Optional[str] = None
    is_approved: Optional[bool] = True

class GenerateVideoRequest(BaseModel):
    script_scenes: Optional[List[Dict[str, Any]]] = None
    base_text: Optional[str] = None
    aspect_ratio: Optional[str] = "9:16"
    voice_id: Optional[str] = "female_warm"
    voice_speed: Optional[float] = 1.0

class VideoScriptRequest(BaseModel):
    post_id: Optional[int] = None
    campaign_id: Optional[int] = None
    product_name: Optional[str] = ""
    title: Optional[str] = ""
    content: Optional[str] = ""
    industry: Optional[str] = "general"
    template_id: Optional[str] = "product_ad"
    target_duration_sec: int = 30
    scene_count: Optional[int] = None
    channel: Optional[str] = "TikTok"

class VideoSceneVisualRequest(BaseModel):
    campaign_id: Optional[int] = None
    post_id: Optional[int] = None
    product_name: Optional[str] = "Sản phẩm thương mại"
    product_image_url: Optional[str] = None
    industry: Optional[str] = "general"
    aspect_ratio: Optional[str] = "9:16"
    style_preset: Optional[str] = "studio_minimal"
    scenes: List[Dict[str, Any]]
    scene_index: Optional[int] = None  # None = tạo cho tất cả cảnh chưa có ảnh; int (0-based) = chỉ tạo cho 1 cảnh
    provider: Optional[str] = "auto"
    allow_local_fallback: bool = True

class VideoAssembleRequest(BaseModel):
    project_key: Optional[str] = None
    campaign_id: Optional[int] = None
    post_id: Optional[int] = None
    owner_id: Optional[str] = None
    aspect_ratio: Optional[str] = "9:16"
    voice_id: Optional[str] = "female_warm"
    voice_speed: float = 1.0
    pause_between_scenes_sec: float = 0.25
    enable_tts: bool = True
    bgm_url: Optional[str] = None
    bgm_volume: float = 0.18
    burn_subtitles: bool = True
    brand_logo_url: Optional[str] = None
    cta_end_text: Optional[str] = ""
    require_real_media: bool = True
    rerender_only_scene_index: Optional[int] = None
    scenes: List[Dict[str, Any]]
    async_mode: bool = False

class VideoAiClipRequest(BaseModel):
    campaign_id: Optional[int] = None
    post_id: Optional[int] = None
    owner_id: Optional[str] = None
    provider: str = "runway"  # runway | veo | kling
    prompt: str
    duration_sec: float = 5.0
    aspect_ratio: str = "9:16"
    image_url: Optional[str] = None
    async_mode: bool = False

class GenerateVariantsRequest(BaseModel):
    post_id: Optional[int] = None
    campaign_id: Optional[int] = None
    owner_id: Optional[str] = None
    product_image_url: Optional[str] = None
    style_reference_url: Optional[str] = None
    layout_reference_url: Optional[str] = None
    model_reference_url: Optional[str] = None
    model_rights_confirmed: bool = False
    industry: Optional[str] = "general"
    brand_name: Optional[str] = ""
    product_name: Optional[str] = "Sản phẩm thương mại"
    product_description: Optional[str] = ""
    usp: Optional[str] = ""
    key_message: Optional[str] = ""
    objective: Optional[str] = "product_showcase"
    setting: Optional[str] = ""
    style_preset: Optional[str] = "studio_minimal"
    style_presets: Optional[List[str]] = None
    aspect_ratio: Optional[str] = "1:1"
    variants_count: int = 1
    creative_mode: Optional[str] = "composite"  # composite | ai_redraw_experimental | graphic_poster
    ai_redraw_confirmed: bool = False
    before_after_real_data_confirmed: bool = False
    character: Optional[str] = "none"
    character_details: Optional[str] = ""
    composition: Optional[str] = "close_up"
    include_text: bool = False
    badge_text: Optional[str] = None
    slogan_text: Optional[str] = None
    cta_text: Optional[str] = None
    prompt: Optional[str] = None
    negative_prompt: Optional[str] = None
    resolution: Optional[str] = "standard"
    creativity: Optional[float] = 0.5
    fidelity: Optional[float] = 0.9
    realism: Optional[float] = 0.9
    provider: Optional[str] = "auto"  # auto | gemini_image | openai_image | studio_composite_local | graphic
    allow_local_fallback: bool = False
    ai_disclosure_label: bool = False
    async_mode: bool = False

class AiPromptAssistRequest(BaseModel):
    product_name: str
    brand_name: Optional[str] = ""
    category: Optional[str] = "general"
    industry: Optional[str] = None
    product_description: Optional[str] = ""
    usp: Optional[str] = ""
    key_message: Optional[str] = ""
    objective: Optional[str] = "product_showcase"
    style_preset: Optional[str] = "studio_minimal"
    style_presets: Optional[List[str]] = None
    setting: Optional[str] = ""
    aspect_ratio: Optional[str] = "1:1"
    character: Optional[str] = "none"
    character_details: Optional[str] = ""
    composition: Optional[str] = "close_up"
    audience: Optional[str] = None

class BrandRuleCreateRequest(BaseModel):
    rule_name: str
    forbidden_words: Optional[str] = ""
    mandatory_keywords: Optional[str] = ""
    tone_of_voice: Optional[str] = "Chuyên gia & Thân thiện"

class UserCreateRequest(BaseModel):
    username: str
    name: str
    email: Optional[str] = ""
    role: Optional[str] = "Content Creator"
    password: Optional[str] = None

class LoginRequest(BaseModel):
    username: str
    password: str
    remember_me: Optional[bool] = False


# ============================================================
# === REST ENDPOINTS ===
# ============================================================

@app.get("/api/health")
def get_health():
    """Kiểm tra tình trạng kết nối DB thời gian thực (PostgreSQL hoặc SQLite) kèm lý do nếu rơi về fallback."""
    start = time.time()
    try:
        conn = get_connection()
        db_type = get_db_type(conn)
        latency = round((time.time() - start) * 1000, 2)
        conn.close()
        diag = get_database_diagnostics()
        return {
            "status": "healthy",
            "db_type": db_type,
            "is_postgres": db_type == "postgres",
            "latency_ms": latency,
            "engine": "PostgreSQL 16" if db_type == "postgres" else "SQLite 3 Fallback",
            "active_pool": 15 if db_type == "postgres" else 1,
            "pg_error": diag.get("last_pg_error") if db_type != "postgres" else None,
            "pg_host": diag.get("pg_host"),
            "pg_port": diag.get("pg_port"),
            "pg_db": diag.get("pg_db"),
            "sqlite_path": diag.get("sqlite_path"),
            "instance_id": os.getenv("AURAAI_INSTANCE_ID") or None,
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        return {
            "status": "degraded",
            "error": str(e),
            "db_type": "sqlite",
            "latency_ms": round((time.time() - start) * 1000, 2)
        }


# --- CAMPAIGNS ---

@app.get("/api/campaigns")
def list_campaigns():
    """Lấy danh sách tất cả chiến dịch kèm số bài viết và điểm tuân thủ thật từ DB."""
    conn = get_connection()
    try:
        camps = crud.get_all_campaigns(conn)
        all_posts = crud.get_all_posts(conn)
        # Tính điểm tuân thủ trung bình thật từ audit_logs nếu có
        cur = conn.cursor()
        camp_scores: Dict[int, List[float]] = {}
        try:
            cur.execute(
                """SELECT p.campaign_id, a.compliance_score
                   FROM audit_logs a
                   JOIN campaign_posts p ON a.post_id = p.id
                   WHERE a.compliance_score IS NOT NULL"""
            )
            for r in cur.fetchall():
                cid_r = r["campaign_id"] if isinstance(r, dict) else r[0]
                sc_r = r["compliance_score"] if isinstance(r, dict) else r[1]
                if cid_r is not None and sc_r is not None:
                    camp_scores.setdefault(int(cid_r), []).append(float(sc_r))
        except Exception:
            pass
        finally:
            cur.close()

        results = []
        for c in camps:
            cid = c.get("id")
            camp_posts = [p for p in all_posts if p.get("campaign_id") == cid]
            channels_list = [ch.strip() for ch in (c.get("channels") or "").split(",") if ch.strip()]
            scores = camp_scores.get(int(cid)) if cid else None
            compliance = round(sum(scores) / len(scores), 1) if scores else None

            results.append({
                "id": cid,
                "name": c.get("name"),
                "sku": f"CAM-2026-PG{str(cid).zfill(2)}",
                "product_name": c.get("product_name"),
                "target_audience": c.get("target_audience") or "Khách hàng mục tiêu",
                "budget": c.get("budget") or "",
                "status": c.get("status") or "Draft",
                "compliance_rate": compliance,
                "posts_count": len(camp_posts),
                "approved_posts_count": len([p for p in camp_posts if p.get("status") in ("Approved", "Published")]),
                "channels": channels_list,
                "start_date": str(c.get("start_date") or ""),
                "end_date": str(c.get("end_date") or ""),
            })
        return results
    finally:
        conn.close()


@app.post("/api/campaigns")
def create_campaign_endpoint(req: CampaignCreateRequest):
    """Tạo mới 1 chiến dịch và lưu trực tiếp vào cơ sở dữ liệu."""
    conn = get_connection()
    try:
        now_date = datetime.now().strftime("%Y-%m-%d")
        budget_str = f"${req.budget:,.0f} USD" if isinstance(req.budget, (int, float)) else str(req.budget or "$15,000 USD")
        channels_str = ", ".join(req.channels) if isinstance(req.channels, list) else str(req.channels or "Facebook, TikTok, Instagram")
        cid = crud.create_campaign(
            conn,
            name=req.name,
            product_name=req.product_name,
            target_audience=req.target_audience or "",
            budget=budget_str,
            channels=channels_str,
            start_date=req.start_date or now_date,
            end_date=req.end_date or "2026-12-31"
        )
        return {"id": cid, "message": "Chiến dịch đã được lưu thành công vào cơ sở dữ liệu."}
    finally:
        conn.close()


@app.delete("/api/campaigns/{campaign_id}")
def delete_campaign_endpoint(campaign_id: int, request: Request):
    """Xóa chiến dịch khỏi DB (yêu cầu quyền Admin / Marketing Lead)."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    conn = get_connection()
    try:
        ok = crud.delete_campaign(conn, campaign_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Không tìm thấy chiến dịch.")
        return {"success": True, "message": f"Đã xóa chiến dịch #{campaign_id}"}
    finally:
        conn.close()


@app.put("/api/campaigns/{campaign_id}")
def update_campaign_endpoint(campaign_id: int, req: CampaignUpdateRequest):
    """Cập nhật thông tin chiến dịch (Sửa Brief, đổi ngân sách, status...)."""
    conn = get_connection()
    try:
        update_data = {k: v for k, v in req.model_dump().items() if v is not None}
        if not update_data:
            return {"success": False, "message": "Không có trường nào cần cập nhật."}
        ok = crud.update_campaign(conn, campaign_id, **update_data)
        if not ok:
            raise HTTPException(status_code=404, detail="Không tìm thấy chiến dịch.")
        return {"success": True, "message": f"Đã cập nhật chiến dịch #{campaign_id} thành công."}
    finally:
        conn.close()


# --- BRAND RULES ---

@app.get("/api/brand-rules")
def list_brand_rules():
    """Lấy danh sách các bộ quy tắc thương hiệu từ DB."""
    conn = get_connection()
    try:
        rules = crud.get_all_brand_rules(conn)
        formatted = []
        for r in rules:
            rid = r.get("id")
            forbidden = [w.strip() for w in (r.get("forbidden_words") or "").split(",") if w.strip()]
            mandatory = [w.strip() for w in (r.get("mandatory_keywords") or "").split(",") if w.strip()]
            
            formatted.append({
                "id": rid,
                "name": r.get("rule_name"),
                "code": f"RULE-BRD-{str(rid).zfill(2)}",
                "status": "Active" if rid == 1 or "Dược" in r.get("rule_name", "") else "Standby",
                "description": f"Bộ quy tắc kiểm định theo chuẩn thương hiệu {r.get('rule_name')}.",
                "forbidden_words": forbidden if len(forbidden) > 0 else ["cam kết 100%", "thần dược", "trị dứt điểm"],
                "mandatory_keywords": mandatory if len(mandatory) > 0 else ["PureGlow", "Serum B5", "Phục hồi da"],
                "tone_of_voice": r.get("tone_of_voice") or "Chuyên gia & Thân thiện",
                "compliance_threshold": 88
            })
        return formatted
    finally:
        conn.close()


@app.post("/api/brand-rules")
def create_brand_rule_endpoint(req: BrandRuleCreateRequest, request: Request):
    """Tạo bộ quy tắc mới (yêu cầu quyền Admin / Marketing Lead)."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    conn = get_connection()
    try:
        rid = crud.create_brand_rule(
            conn,
            rule_name=req.rule_name,
            forbidden_words=req.forbidden_words or "",
            mandatory_keywords=req.mandatory_keywords or "",
            tone_of_voice=req.tone_of_voice or "Chuyên gia & Thân thiện"
        )
        return {"id": rid, "message": "Đã lưu bộ quy tắc mới vào DB."}
    finally:
        conn.close()


@app.put("/api/brand-rules/{rule_id}")
def update_brand_rule_endpoint(rule_id: int, body: Dict[str, Any], request: Request):
    """Cập nhật từ cấm và từ khóa của bộ quy tắc (yêu cầu quyền Admin / Marketing Lead)."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    conn = get_connection()
    try:
        forbidden = body.get("forbidden_words", [])
        if isinstance(forbidden, list):
            forbidden = ", ".join(forbidden)
        mandatory = body.get("mandatory_keywords", [])
        if isinstance(mandatory, list):
            mandatory = ", ".join(mandatory)

        ok = crud.update_brand_rule(
            conn,
            rule_id=rule_id,
            forbidden_words=forbidden,
            mandatory_keywords=mandatory,
            tone_of_voice=body.get("tone_of_voice", "Chuyên gia & Thân thiện")
        )
        return {"success": ok, "message": "Đã đồng bộ quy tắc với cơ sở dữ liệu."}
    finally:
        conn.close()


# --- CAMPAIGN POSTS ---

@app.get("/api/posts")
def list_posts(campaign_id: Optional[int] = None):
    """Lấy danh sách bài viết từ DB kèm điểm tuân thủ thật từ audit_logs."""
    conn = get_connection()
    try:
        if campaign_id:
            posts = crud.get_posts_by_campaign(conn, campaign_id)
        else:
            posts = crud.get_all_posts(conn)

        # Nạp điểm tuân thủ mới nhất cho mỗi post_id từ audit_logs
        score_map: Dict[int, float] = {}
        cur = conn.cursor()
        try:
            cur.execute("SELECT post_id, compliance_score FROM audit_logs ORDER BY id ASC")
            for r in cur.fetchall():
                pid_r = r["post_id"] if isinstance(r, dict) else r[0]
                sc_r = r["compliance_score"] if isinstance(r, dict) else r[1]
                if pid_r is not None and sc_r is not None:
                    score_map[int(pid_r)] = round(float(sc_r), 1)
        except Exception:
            pass
        finally:
            cur.close()

        formatted = []
        for p in posts:
            pid = p.get("id")
            st = p.get("status") or "Pending"
            formatted.append({
                "id": pid,
                "campaign_id": p.get("campaign_id"),
                "stage": p.get("stage") or "Teaser",
                "channel": p.get("channel") or "Facebook",
                "title": p.get("title") or "Bản thảo bài đăng đa kênh",
                "hook": p.get("hook") or "",
                "content": p.get("content") or "",
                "hashtags": p.get("hashtags") if isinstance(p.get("hashtags"), list) else [],
                "scheduled_date": str(p.get("scheduled_date") or ""),
                "status": st,
                "format": p.get("format") or "text_post",
                "post_kind": p.get("post_kind") or "organic",
                "disclosure_label": p.get("disclosure_label") or "",
                "ad_meta": p.get("ad_meta") if isinstance(p.get("ad_meta"), dict) else {},
                "compliance_score": score_map.get(int(pid)) if pid is not None else None,
                "media_url": p.get("media_url") or "",
            })
        return formatted
    finally:
        conn.close()


@app.patch("/api/posts/{post_id}")
def update_post_endpoint(post_id: int, req: PostUpdateRequest):
    """Cập nhật trạng thái hoặc nội dung bài viết trong DB & tự động học hỏi vào Brand Memory khi sửa nội dung."""
    conn = get_connection()
    try:
        p_before = crud.get_post_by_id(conn, post_id)
        if not p_before:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy bài viết #{post_id}.")
        if req.status:
            allowed_statuses = ("Pending", "Approved", "Rejected", "Published")
            if req.status not in allowed_statuses:
                raise HTTPException(
                    status_code=400,
                    detail=f"Trạng thái '{req.status}' không hợp lệ (chỉ nhận: {', '.join(allowed_statuses)}).",
                )
            updated_ok = crud.update_post_status(conn, post_id, req.status)
            if not updated_ok:
                raise HTTPException(status_code=500, detail=f"Không thể cập nhật trạng thái bài viết #{post_id}.")
        has_content_patch = any(
            x is not None for x in (req.title, req.content, req.hook, req.hashtags, req.ad_meta, req.post_kind, req.disclosure_label)
        )
        if has_content_patch:
            if p_before:
                new_title = req.title if req.title is not None else p_before.get("title", "")
                new_content = req.content if req.content is not None else p_before.get("content", "")
                new_media = req.media_url if req.media_url is not None else p_before.get("media_url")
                crud.update_post_content(
                    conn,
                    post_id,
                    new_title,
                    new_content,
                    new_media,
                    hook=req.hook,
                    hashtags=req.hashtags,
                    ad_meta=req.ad_meta,
                    post_kind=req.post_kind,
                    disclosure_label=req.disclosure_label,
                )

                # Human-in-the-Loop: Tự động học nếu nội dung thay đổi đáng kể
                old_cnt = (p_before.get("content") or "").strip()
                if req.content and new_content.strip() != old_cnt and len(new_content.strip()) > 20:
                    try:
                        save_brand_memory(
                            brand_id=str(p_before.get("campaign_id", "default")),
                            memory_type="human_edit",
                            improved_text=new_content,
                            original_text=old_cnt,
                            channel=p_before.get("channel", "Facebook"),
                            feedback_note="Người dùng trực tiếp chỉnh sửa nội dung bài viết",
                            performance_score=90.0
                        )
                    except Exception as e_mem:
                        print(f"[WARN] Khong the luu brand memory: {e_mem}")
        elif req.media_url is not None:
            crud.update_post_media(conn, post_id, req.media_url)

        if req.compliance_score is not None and p_before:
            try:
                crud.create_audit_logs_bulk(conn, [{
                    "post_id": post_id,
                    "rule_id": 1,
                    "compliance_score": round(float(req.compliance_score), 1),
                    "quality_score": 88.0,
                    "violations_json": [],
                    "suggestions": "Cập nhật điểm tuân thủ sau chỉnh sửa nội dung.",
                    "iteration_round": 1,
                }])
            except Exception:
                pass

        return {
            "success": True,
            "post_id": post_id,
            "status": req.status or p_before.get("status") or "Pending",
            "message": f"Đã cập nhật bài viết #{post_id} trong DB.",
        }
    finally:
        conn.close()


@app.get("/api/ad-styles")
def list_ad_styles_endpoint():
    """Trả về danh sách phong cách quảng cáo MXH Việt Nam thực chiến hỗ trợ trong Copywriter."""
    from agents.campaign_copywriter import get_ad_style_catalog
    return {"styles": get_ad_style_catalog()}


@app.post("/api/posts/{post_id}/rewrite-style")
def rewrite_post_style_endpoint(post_id: int, req: RewritePostStyleRequest):
    """Viết lại nhanh 1 bài viết theo phong cách quảng cáo MXH cụ thể (Branding, Review thật, POV Trend, Chốt đơn, Minigame)."""
    from agents.campaign_copywriter import CampaignCopywriterAgent, AD_STYLE_META
    from agents.brand_auditor import BrandComplianceAuditorAgent
    from agents.orchestrator import enrich_brief_and_insights_from_db

    style_key = (req.ad_style or "branding").strip().lower()
    if style_key not in AD_STYLE_META:
        raise HTTPException(status_code=400, detail=f"Phong cách không hợp lệ: {style_key}")

    conn = get_connection()
    try:
        post = crud.get_post_by_id(conn, post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")

        camp_id = post.get("campaign_id")
        brief, insights, brand_rule = enrich_brief_and_insights_from_db(
            conn, camp_id, req.brand_rule_id or 1
        )
        llm = LLMClient(max_retries=2)
        ag2 = CampaignCopywriterAgent(llm)
        ag3 = BrandComplianceAuditorAgent(llm)

        prev_meta = post.get("ad_meta") if isinstance(post.get("ad_meta"), dict) else {}
        effective_channel = (req.target_channel or post.get("channel") or "Facebook").strip()
        angle = {
            "angle_name": f"Viết lại phong cách {AD_STYLE_META[style_key]['label']}",
            "stage": post.get("stage") or "Launch",
            "channel": effective_channel,
            "angle_type": AD_STYLE_META[style_key]["label"],
            "ad_style": style_key,
            "key_message": insights.get("usp") or post.get("title") or brief.get("product_name") or "",
            "hook_idea": post.get("hook") or post.get("title") or "",
            "custom_note": (req.custom_note or "").strip(),
        }
        rewritten = ag2.generate_single_post(
            angle=angle,
            brief=brief,
            channel=effective_channel,
            scheduled_date=str(post.get("scheduled_date") or ""),
            brand_id=str(camp_id or "default"),
            insights=insights,
            brand_rule=brand_rule,
            ad_style=style_key,
        )
        new_meta = dict(prev_meta)
        if isinstance(rewritten.get("ad_meta"), dict):
            new_meta.update(rewritten["ad_meta"])
        new_kind = "paid_ad" if new_meta.get("is_sponsored") else "organic"

        crud.update_post_content(
            conn,
            post_id,
            title=rewritten.get("title") or post.get("title", ""),
            content=rewritten.get("content") or post.get("content", ""),
            hook=rewritten.get("hook") or "",
            hashtags=rewritten.get("hashtags") or [],
            ad_meta=new_meta,
            post_kind=new_kind,
        )

        # Kiểm duyệt nhanh qua Agent 3 & lưu log
        audit = ag3.audit_single_post(rewritten, brand_rule)
        try:
            crud.create_audit_logs_bulk(conn, [{
                "post_id": post_id,
                "rule_id": brand_rule.get("id") or 1,
                "compliance_score": audit.get("compliance_score", 95.0),
                "quality_score": audit.get("quality_score", 88.0),
                "violations_json": audit.get("violations", []),
                "suggestions": audit.get("suggestions", ""),
                "iteration_round": 1,
            }])
        except Exception:
            pass

        updated = crud.get_post_by_id(conn, post_id) or {}
        return {
            "success": True,
            "fallback_used": bool(rewritten.get("fallback_used")),
            "post": {
                "id": post_id,
                "campaign_id": updated.get("campaign_id"),
                "stage": updated.get("stage") or "Launch",
                "channel": updated.get("channel") or "Facebook",
                "title": updated.get("title") or "",
                "hook": updated.get("hook") or "",
                "content": updated.get("content") or "",
                "hashtags": updated.get("hashtags") or [],
                "ad_meta": updated.get("ad_meta") or new_meta,
                "format": updated.get("format") or "text_post",
                "post_kind": updated.get("post_kind") or new_kind,
                "disclosure_label": updated.get("disclosure_label") or "",
                "status": updated.get("status") or "Pending",
                "scheduled_date": str(updated.get("scheduled_date") or ""),
                "media_url": updated.get("media_url") or "",
                "compliance_score": round(float(audit.get("compliance_score", 95.0)), 1),
            },
            "audit": audit,
            "message": f"Đã viết lại bài #{post_id} theo phong cách {AD_STYLE_META[style_key]['label']}!",
        }
    finally:
        conn.close()


@app.post("/api/posts/{post_id}/ai-edit")
def ai_edit_post_endpoint(post_id: int, req: AiEditPostRequest):
    """Dùng AI chỉnh sửa trực tiếp bản thảo đang có theo yêu cầu tự do của người dùng (trả bản đề xuất + điểm kiểm định để xem trước hoặc lưu)."""
    from agents.campaign_copywriter import CampaignCopywriterAgent
    from agents.brand_auditor import BrandComplianceAuditorAgent
    from agents.orchestrator import enrich_brief_and_insights_from_db

    instruction = (req.instruction or "").strip()
    if not instruction:
        raise HTTPException(status_code=400, detail="Vui lòng nhập yêu cầu để AI chỉnh sửa.")

    conn = get_connection()
    try:
        post = crud.get_post_by_id(conn, post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")

        camp_id = post.get("campaign_id")
        brief, insights, brand_rule = enrich_brief_and_insights_from_db(
            conn, camp_id, req.brand_rule_id or 1
        )
        # Trộn bản nháp người dùng đang sửa dở trong modal (nếu có) đè lên bản DB
        draft = dict(post)
        if isinstance(req.current_draft, dict):
            for k in ("title", "hook", "content", "hashtags", "channel", "stage"):
                if req.current_draft.get(k) is not None:
                    draft[k] = req.current_draft[k]
            merged_meta = dict(post.get("ad_meta") or {})
            if isinstance(req.current_draft.get("ad_meta"), dict):
                merged_meta.update(req.current_draft["ad_meta"])
            draft["ad_meta"] = merged_meta

        llm = LLMClient(max_retries=2)
        ag2 = CampaignCopywriterAgent(llm)
        ag3 = BrandComplianceAuditorAgent(llm)

        res = ag2.edit_post_with_ai(
            current_draft=draft,
            instruction=instruction,
            scope=req.scope or "all",
            ad_style=req.ad_style or "keep",
            brief=brief,
            insights=insights,
            brand_rule=brand_rule,
        )
        proposed_post = res["post"]
        audit = ag3.audit_single_post(proposed_post, brand_rule)

        return {
            "success": True,
            "post_id": post_id,
            "fallback_used": bool(res.get("fallback_used")),
            "change_summary": res.get("change_summary", ""),
            "proposed": {
                "title": proposed_post.get("title") or "",
                "hook": proposed_post.get("hook") or "",
                "content": proposed_post.get("content") or "",
                "hashtags": proposed_post.get("hashtags") or [],
                "ad_meta": proposed_post.get("ad_meta") or {},
                "post_kind": proposed_post.get("post_kind") or "organic",
                "channel": proposed_post.get("channel") or draft.get("channel") or "Facebook",
                "stage": proposed_post.get("stage") or draft.get("stage") or "Launch",
            },
            "audit": {
                "compliance_score": round(float(audit.get("compliance_score", 95.0)), 1),
                "quality_score": round(float(audit.get("quality_score", 88.0)), 1),
                "violations": audit.get("violations", []),
                "suggestions": audit.get("suggestions", ""),
            },
        }
    finally:
        conn.close()


@app.post("/api/posts/{post_id}/feedback")
def submit_post_feedback_endpoint(post_id: int, req: PostFeedbackRequest):
    """Gửi góp ý của người dùng cho bài viết và tự động lưu vào Brand Memory để dạy AI qua RAG."""
    conn = get_connection()
    try:
        p = crud.get_post_by_id(conn, post_id)
        if not p:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")

        improved_txt = req.edited_content or p.get("content", "")
        if req.edited_content and req.edited_content != p.get("content"):
            crud.update_post_content(conn, post_id, p.get("title", ""), req.edited_content, p.get("media_url"))
        if req.is_approved:
            crud.update_post_status(conn, post_id, "Approved")

        mem_id = save_brand_memory(
            brand_id=str(p.get("campaign_id", "default")),
            memory_type="human_edit",
            improved_text=improved_txt,
            original_text=p.get("content", ""),
            channel=p.get("channel", "Facebook"),
            feedback_note=req.feedback_note or ("Duyệt bài viết đạt chuẩn" if req.is_approved else "Cần cải thiện"),
            performance_score=95.0 if req.is_approved else 50.0
        )
        return {
            "success": True,
            "post_id": post_id,
            "memory_id": mem_id,
            "message": "Đã ghi nhận phản hồi và đưa vào Bộ nhớ Thương hiệu (Brand Memory) thành công!"
        }
    finally:
        conn.close()


def _safe_resolve_media_path(url: Optional[str]) -> Optional[str]:
    """
    Giải mã an toàn URL /media/... thành đường dẫn cục bộ.
    Chặn triệt để path traversal (../, \\, ký tự null, đường dẫn ngoài MEDIA_ROOT).
    """
    if not url:
        return None
    if "\x00" in url or ".." in url:
        raise HTTPException(status_code=400, detail="Đường dẫn media không hợp lệ (phát hiện path traversal).")
    if not url.startswith("/media/"):
        raise HTTPException(status_code=400, detail="URL media phải nằm trong không gian lưu trữ /media/.")

    rel = url[len("/media/"):].lstrip("/\\")
    base_real = os.path.realpath(MEDIA_ROOT)
    candidate_real = os.path.realpath(os.path.join(base_real, rel))
    if not (candidate_real == base_real or candidate_real.startswith(base_real + os.sep)):
        raise HTTPException(status_code=400, detail="Đường dẫn media vượt ngoài phạm vi cho phép (path traversal blocked).")
    return candidate_real if os.path.exists(candidate_real) else None


def _audit_visual_texts(conn, texts: List[str]) -> Optional[Dict[str, Any]]:
    """
    Kiểm duyệt mọi văn bản chèn lên ảnh qua Brand Auditor (Layer 1 Regex + Legal KB).
    Trả về dict vi phạm đầu tiên nếu phát hiện lỗi, ngược lại trả None.
    """
    combined_text = " | ".join([t.strip() for t in texts if t and t.strip()])
    if not combined_text:
        return None

    rules = crud.get_all_brand_rules(conn)
    all_forbidden = [r.get("forbidden_words", "") for r in rules if r.get("forbidden_words")]
    all_forbidden.append("cam kết 100%, đảm bảo 100%, chắc chắn 100%, số 1, tốt nhất, duy nhất, trị dứt điểm, đặc trị dứt điểm, thần dược, chữa khỏi, triệt để, vĩnh viễn")
    forbidden_combined = ", ".join(all_forbidden)

    from agents.brand_auditor import BrandComplianceAuditorAgent
    auditor = BrandComplianceAuditorAgent(None)
    l1 = auditor._layer1_regex_scan(combined_text, forbidden_combined)
    if l1:
        v = l1[0]
        # Tra cứu thêm điều khoản Legal KB liên quan để gợi ý căn cứ pháp lý
        legal_refs = []
        try:
            hits = search_legal_rules(combined_text[:300], top_k=2)
            legal_refs = [h.get("article_code") for h in hits if h.get("article_code")]
        except Exception:
            pass
        if legal_refs:
            v["legal_references"] = legal_refs
        return v
    return None


@app.post("/api/posts/{post_id}/generate-image")
def generate_post_image_endpoint(post_id: int, req: Optional[Dict[str, Any]] = None):
    """
    [Tương thích ngược v3.0] Tạo ảnh visual mới theo tiêu đề & sản phẩm của bài viết và lưu vào media_url.
    Ưu tiên AI Image Provider nếu đã cấu hình & còn quota; nếu không, dùng Poster đồ họa Pillow
    được gắn nhãn minh bạch `ai_generated = False` (KHÔNG giả làm ảnh AI).
    """
    from services.image_provider import image_manager, ImageProviderError
    conn = get_connection()
    try:
        p = crud.get_post_by_id(conn, post_id)
        if not p:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")
        camp = crud.get_campaign_by_id(conn, p.get("campaign_id")) if p.get("campaign_id") else None
        custom_title = (req or {}).get("title") if isinstance(req, dict) else None
        provider_name = (req or {}).get("provider", "auto") if isinstance(req, dict) else "auto"
        style_preset = (req or {}).get("style_preset", "studio_minimal") if isinstance(req, dict) else "studio_minimal"
        aspect_ratio = (req or {}).get("aspect_ratio", "1:1") if isinstance(req, dict) else "1:1"
        prod_img_url = (req or {}).get("product_image_url") if isinstance(req, dict) else None

        prod_img_path = _safe_resolve_media_path(prod_img_url) if prod_img_url else None
        include_text = bool((req or {}).get("include_text", False)) if isinstance(req, dict) else False
        badge_text = ((req or {}).get("badge_text", "") if isinstance(req, dict) else "") or ""

        if badge_text.strip():
            viol = _audit_visual_texts(conn, [badge_text])
            if viol:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "message": f"Văn bản trên ảnh vi phạm tiêu chuẩn thương hiệu: '{viol.get('offending_text')}'. Gợi ý: {viol.get('suggested_fix')}",
                        "violation": viol,
                    },
                )

        options = {
            "title": custom_title or p.get("title") or (p.get("content") or "")[:90],
            "product_name": (camp or {}).get("product_name") or (camp or {}).get("name") or "AuraAI Campaign",
            "channel": p.get("channel") or "Facebook",
            "stage": p.get("stage") or "Launch",
            "post_id": post_id,
            "product_image_path": prod_img_path,
            "style_preset": style_preset,
            "aspect_ratio": aspect_ratio,
            "include_text": include_text,
            "badge_text": badge_text,
            "allow_local_fallback": False,
        }

        fallback_reason = None
        res = None
        try:
            # Nếu ở TESTING=1 và không chỉ định provider AI, đi thẳng Poster đồ họa nhanh (không gọi mạng tính phí)
            if os.getenv("TESTING") == "1" and provider_name in ("auto", "composite", "graphic"):
                results = image_manager.generate_image_variants(options, variants_count=1, provider_name="graphic")
                res = results[0]
            else:
                results = image_manager.generate_image_variants(options, variants_count=1, provider_name=provider_name)
                res = results[0]
        except ImageProviderError as e_prov:
            # Tương thích ngược endpoint v3: rơi về Poster đồ họa Pillow gắn nhãn minh bạch ai_generated=False
            fallback_reason = e_prov.message
            results = image_manager.generate_image_variants(options, variants_count=1, provider_name="graphic")
            res = results[0]
            res.setdefault("metadata", {})["fallback_reason"] = fallback_reason

        if not res or not res.get("success"):
            raise HTTPException(status_code=500, detail="Không thể tạo ảnh visual.")

        media_url = res["image_url"]
        crud.update_post_media(conn, post_id, media_url)

        job_id = crud.create_image_generation_job(
            conn,
            provider=res.get("provider", "pillow_graphic"),
            job_type="single_post_visual",
            campaign_id=p.get("campaign_id"),
            post_id=post_id,
            model=res.get("model", "pillow-poster-v3.0"),
            prompt_sent=res.get("prompt_used"),
            aspect_ratio=aspect_ratio,
            variants_count=1,
            options_json=json.dumps(options, ensure_ascii=False),
            cost_estimate=float(res.get("cost_estimate", 0.0)),
            status="succeeded",
        )
        crud.update_image_generation_job(
            conn,
            job_id,
            "succeeded",
            output_urls=[media_url],
            duration_ms=res.get("duration_ms", 0),
        )

        asset_id = crud.create_media_asset(
            conn,
            asset_type="generated_image" if res.get("ai_generated") else "graphic_poster",
            file_path=res.get("file_path", ""),
            file_url=media_url,
            file_size_bytes=os.path.getsize(res["file_path"]) if os.path.exists(res.get("file_path", "")) else 0,
            aspect_ratio=aspect_ratio,
            width=res.get("width", 1080),
            height=res.get("height", 1080),
            ai_generated=bool(res.get("ai_generated", False)),
            provider=res.get("provider"),
            model=res.get("model"),
            prompt=res.get("prompt_used"),
            metadata_json=json.dumps(res.get("metadata", {}), ensure_ascii=False),
            campaign_id=p.get("campaign_id"),
            post_id=post_id,
            job_id=job_id,
            compliance_status="approved",
        )

        return {
            "success": True,
            "post_id": post_id,
            "media_url": media_url,
            "job_id": job_id,
            "asset_id": asset_id,
            "provider": res.get("provider", "pillow_graphic"),
            "ai_generated": bool(res.get("ai_generated", False)),
            "label": (res.get("metadata") or {}).get("label", "Poster đồ họa (Pillow)"),
            "fallback_reason": fallback_reason,
        }
    finally:
        conn.close()


@app.post("/api/media/upload-product")
async def upload_product_media_endpoint(
    file: UploadFile = File(...),
    campaign_id: Optional[int] = Form(None),
    asset_type: str = Form("product_raw"),
    rights_confirmed: bool = Form(False),
    owner_id: Optional[str] = Form(None),
):
    """
    Upload ảnh đầu vào (phân biệt rõ 4 loại theo Phase 1.2):
    - product_raw: Ảnh sản phẩm gốc (mặc định)
    - style_reference: Ảnh tham khảo phong cách
    - layout_reference: Ảnh tham khảo bố cục
    - model_reference: Ảnh người mẫu tham chiếu (BẮT BUỘC rights_confirmed=True)
    - before_after_proof: Ảnh dữ liệu thật Before/After
    Kiểm tra MIME thật (magic bytes qua Pillow verify), giới hạn 10MB, chống path traversal.
    """
    allowed_asset_types = {"product_raw", "style_reference", "layout_reference", "model_reference", "before_after_proof"}
    if asset_type not in allowed_asset_types:
        raise HTTPException(
            status_code=400,
            detail=f"Loại tài nguyên không hợp lệ: '{asset_type}'. Cho phép: {', '.join(sorted(allowed_asset_types))}.",
        )

    if asset_type == "model_reference" and not rights_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Ảnh người mẫu tham chiếu chỉ được phép sử dụng khi người dùng xác nhận có quyền sử dụng hợp pháp (rights_confirmed=true).",
        )

    allowed_mimes = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
    if file.content_type not in allowed_mimes:
        raise HTTPException(
            status_code=400,
            detail=f"Định dạng tệp không hợp lệ: {file.content_type}. Chỉ chấp nhận PNG, JPG, WEBP.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Tệp tải lên rỗng.")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Dung lượng tệp vượt quá giới hạn 10MB.")

    # Kiểm MIME THẬT bằng magic bytes / Pillow verify (chống giả mạo Content-Type)
    import io as _io
    from PIL import Image as _PILImage
    try:
        with _PILImage.open(_io.BytesIO(content)) as im_verify:
            real_fmt = (im_verify.format or "").upper()
            im_verify.verify()
        if real_fmt not in ("PNG", "JPEG", "WEBP"):
            raise HTTPException(
                status_code=400,
                detail=f"Định dạng ảnh thực tế không được hỗ trợ ({real_fmt}). Chỉ chấp nhận PNG, JPEG, WEBP.",
            )
        with _PILImage.open(_io.BytesIO(content)) as im_size:
            w, h = im_size.size
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Tệp không phải là ảnh hợp lệ hoặc đã bị hỏng (kiểm tra magic bytes thất bại).",
        )

    ext_map = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
    real_mime_map = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
    ext = ext_map[real_fmt]
    real_mime = real_mime_map[real_fmt]

    sub_dir = "products" if asset_type == "product_raw" else "references"
    target_dir = os.path.join(MEDIA_ROOT, sub_dir)
    os.makedirs(target_dir, exist_ok=True)
    safe_name = f"{asset_type}_{int(time.time() * 1000)}_{abs(hash((file.filename or 'img', len(content)))) % 100000}.{ext}"
    dest_path = os.path.join(target_dir, safe_name)

    with open(dest_path, "wb") as f:
        f.write(content)

    file_url = f"/media/{sub_dir}/{safe_name}"

    conn = get_connection()
    try:
        asset_id = crud.create_media_asset(
            conn,
            asset_type=asset_type,
            file_path=dest_path,
            file_url=file_url,
            file_size_bytes=len(content),
            mime_type=real_mime,
            width=w,
            height=h,
            ai_generated=False,
            provider="user_upload",
            owner_id=owner_id,
            metadata_json=json.dumps({
                "original_filename": os.path.basename(file.filename or safe_name),
                "rights_confirmed": rights_confirmed,
                "verified_format": real_fmt,
            }, ensure_ascii=False),
            campaign_id=campaign_id,
            compliance_status="approved",
        )
        return {
            "success": True,
            "file_url": file_url,
            "file_path": dest_path,
            "asset_id": asset_id,
            "asset_type": asset_type,
            "filename": os.path.basename(file.filename or safe_name),
            "mime_type": real_mime,
            "width": w,
            "height": h,
        }
    finally:
        conn.close()


@app.post("/api/images/generate-variants")
def generate_image_variants_endpoint(req: GenerateVariantsRequest):
    """
    Tạo 1–4 biến thể ảnh thương mại (Phase 1 v3.1):
    - Kiểm duyệt Brand Auditor trên mọi văn bản chèn lên ảnh.
    - Kiểm soát hạn mức ngày (MAX_DAILY_IMAGE_JOBS) và giới hạn đồng thời.
    - Bảo toàn 100% bao bì sản phẩm thật ở chế độ composite.
    - Trung thực về trạng thái AI provider: nếu thiếu key / HTTP 429 và không bật allow_local_fallback,
      trả lỗi cấu hình rõ ràng (KHÔNG giả lập ảnh AI).
    """
    from services.image_provider import (
        image_manager,
        build_commercial_prompt,
        ImageProviderError,
        ProviderNotConfiguredError,
        ProviderQuotaError,
        JobCancelledError,
    )
    conn = get_connection()
    try:
        # 1. Kiểm tra Brand Auditor cho TẤT CẢ chữ người dùng nhập (badge, slogan, cta)
        text_fields = [req.badge_text or "", req.slogan_text or "", req.cta_text or ""]
        viol = _audit_visual_texts(conn, text_fields)
        if viol:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "BRAND_COMPLIANCE_BLOCKED",
                    "message": f"Văn bản trên ảnh vi phạm tiêu chuẩn thương hiệu: '{viol.get('offending_text')}'. Gợi ý: {viol.get('suggested_fix')}",
                    "violation": viol,
                },
            )

        # 2. Chặn Before/After giả (Quy tắc A3.11 & Phase 1.3)
        selected_styles = list(req.style_presets or [])
        if req.style_preset and req.style_preset not in selected_styles:
            selected_styles.insert(0, req.style_preset)
        if "before_after_verified" in selected_styles:
            if not req.product_image_url or not req.before_after_real_data_confirmed:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "BEFORE_AFTER_DATA_REQUIRED",
                        "message": "Phong cách Before/After chỉ được phép khi bạn đã tải lên ảnh/dữ liệu thực tế và xác nhận tuân thủ (không tạo ảnh trước-sau giả bằng AI).",
                    },
                )

        # 3. Kiểm tra quyền sử dụng ảnh người mẫu tham chiếu (Phase 1.2)
        if req.model_reference_url and not req.model_rights_confirmed:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "MODEL_RIGHTS_REQUIRED",
                    "message": "Bắt buộc xác nhận bạn có quyền sử dụng hợp pháp đối với ảnh người mẫu tham chiếu.",
                },
            )

        # 4. Kiểm soát hạn mức ngày (Quy tắc A3.16)
        max_daily = int(os.getenv("MAX_DAILY_IMAGE_JOBS", "100"))
        today_count = crud.count_today_image_jobs(conn, owner_id=req.owner_id)
        if today_count >= max_daily:
            raise HTTPException(
                status_code=429,
                detail={
                    "code": "DAILY_QUOTA_EXCEEDED",
                    "message": f"Đã đạt hạn mức tối đa {max_daily} tác vụ sinh ảnh trong ngày (MAX_DAILY_IMAGE_JOBS).",
                },
            )

        # 5. Giải mã an toàn tất cả đường dẫn media (chống path traversal)
        prod_path = _safe_resolve_media_path(req.product_image_url) if req.product_image_url else None
        style_ref_path = _safe_resolve_media_path(req.style_reference_url) if req.style_reference_url else None
        layout_ref_path = _safe_resolve_media_path(req.layout_reference_url) if req.layout_reference_url else None
        model_ref_path = _safe_resolve_media_path(req.model_reference_url) if req.model_reference_url else None

        variants_count = max(1, min(int(req.variants_count), 4))
        creative_mode = req.creative_mode or "composite"

        options = {
            "industry": req.industry or "general",
            "brand_name": req.brand_name or "",
            "product_name": req.product_name or "Sản phẩm AuraAI",
            "product_description": req.product_description or "",
            "usp": req.usp or "",
            "key_message": req.key_message or "",
            "objective": req.objective or "product_showcase",
            "setting": req.setting or "",
            "product_image_path": prod_path,
            "style_reference_path": style_ref_path,
            "layout_reference_path": layout_ref_path,
            "model_reference_path": model_ref_path,
            "style_preset": req.style_preset or "studio_minimal",
            "style_presets": selected_styles,
            "aspect_ratio": req.aspect_ratio or "1:1",
            "creative_mode": creative_mode,
            "character": req.character or "none",
            "character_details": req.character_details or "",
            "composition": req.composition or "close_up",
            "include_text": bool(req.include_text),
            "badge_text": (req.badge_text or "").strip(),
            "slogan_text": (req.slogan_text or "").strip(),
            "cta_text": (req.cta_text or "").strip(),
            "prompt": req.prompt or "",
            "negative_prompt": req.negative_prompt or "",
            "resolution": req.resolution or "standard",
            "creativity": req.creativity,
            "fidelity": req.fidelity,
            "realism": req.realism,
            "allow_local_fallback": bool(req.allow_local_fallback),
            "post_id": req.post_id,
            "campaign_id": req.campaign_id,
        }

        preview_prompt, _ = build_commercial_prompt(options, backdrop_only=bool(prod_path and creative_mode == "composite"))
        est_cost = image_manager.estimate_cost_usd(req.provider or "auto", variants_count)

        # 6. Tạo bản ghi Job (trạng thái queued nếu chạy nền async_mode, running nếu đồng bộ)
        job_id = crud.create_image_generation_job(
            conn,
            provider=req.provider or "auto",
            job_type=creative_mode,
            campaign_id=req.campaign_id,
            post_id=req.post_id,
            owner_id=req.owner_id,
            model="pending",
            prompt_sent=preview_prompt,
            aspect_ratio=req.aspect_ratio or "1:1",
            variants_count=variants_count,
            options_json=json.dumps({k: v for k, v in options.items() if not k.endswith("_path")}, ensure_ascii=False),
            cost_estimate=est_cost,
            status="queued" if req.async_mode else "running",
        )

        if req.async_mode:
            def _bg_image_task(progress_cb, cancel_ev):
                progress_cb(15, f"Đang khởi chạy sinh {variants_count} biến thể ảnh...")
                t_bg = time.time()
                bg_conn = get_connection()
                try:
                    crud.update_image_generation_job(bg_conn, job_id, "running")
                    variants_bg = image_manager.generate_image_variants(
                        options,
                        variants_count=variants_count,
                        provider_name=req.provider,
                        job_id=job_id,
                    )
                    if cancel_ev.is_set():
                        crud.update_image_generation_job(bg_conn, job_id, "cancelled", error_message="Đã hủy theo yêu cầu", duration_ms=int((time.time() - t_bg) * 1000))
                        return {"success": False, "status": "cancelled", "job_id": job_id}
                    progress_cb(85, "Đang lưu tài nguyên ảnh vào thư viện Media Assets...")
                    dur_bg = int((time.time() - t_bg) * 1000)
                    urls_bg = [v["image_url"] for v in variants_bg if v.get("success")]
                    act_prov = variants_bg[0].get("provider", req.provider or "auto") if variants_bg else (req.provider or "auto")
                    act_mod = variants_bg[0].get("model", "unknown") if variants_bg else "unknown"
                    act_prompt = variants_bg[0].get("prompt_used", preview_prompt) if variants_bg else preview_prompt
                    act_cost = round(sum(float(v.get("cost_estimate", 0.0)) for v in variants_bg), 4)
                    crud.update_image_generation_job(
                        bg_conn, job_id, "succeeded",
                        output_urls=urls_bg, provider=act_prov, model=act_mod,
                        prompt_sent=act_prompt, cost_estimate=act_cost, duration_ms=dur_bg,
                    )
                    for v in variants_bg:
                        if v.get("success"):
                            aid = crud.create_media_asset(
                                bg_conn,
                                asset_type="generated_image" if v.get("ai_generated") else "studio_composite_local",
                                file_path=v.get("file_path", ""),
                                file_url=v.get("image_url", ""),
                                file_size_bytes=os.path.getsize(v["file_path"]) if os.path.exists(v.get("file_path", "")) else 0,
                                aspect_ratio=v.get("aspect_ratio", "1:1"),
                                width=v.get("width", 1080),
                                height=v.get("height", 1080),
                                ai_generated=bool(v.get("ai_generated", False)),
                                ai_disclosure_label=bool(req.ai_disclosure_label and v.get("ai_generated", False)),
                                provider=v.get("provider", act_prov),
                                model=v.get("model", act_mod),
                                prompt=v.get("prompt_used", act_prompt),
                                owner_id=req.owner_id,
                                metadata_json=json.dumps(v.get("metadata", {}), ensure_ascii=False),
                                campaign_id=req.campaign_id,
                                post_id=req.post_id,
                                job_id=job_id,
                                compliance_status="pending_packaging_review" if creative_mode == "ai_redraw_experimental" else "approved",
                            )
                            v["asset_id"] = aid
                    if req.post_id and urls_bg and (creative_mode != "ai_redraw_experimental" or req.ai_redraw_confirmed):
                        crud.update_post_media(bg_conn, req.post_id, urls_bg[0])
                    return {
                        "success": True,
                        "job_id": job_id,
                        "status": "succeeded",
                        "variants": variants_bg,
                        "output_urls": urls_bg,
                        "provider": act_prov,
                        "model": act_mod,
                        "duration_ms": dur_bg,
                    }
                except Exception as exc_bg:
                    crud.update_image_generation_job(bg_conn, job_id, "failed", error_message=str(exc_bg), duration_ms=int((time.time() - t_bg) * 1000))
                    raise
                finally:
                    bg_conn.close()

            st = job_worker.submit_job(
                job_type="image",
                worker_fn=_bg_image_task,
                job_key=f"image_{job_id}",
                db_job_id=job_id,
                cancel_hook=lambda: image_manager.cancel_job(job_id),
            )
            return {
                "success": True,
                "async_mode": True,
                "job_id": job_id,
                "job_key": st.job_key,
                "status": st.status,
                "progress_pct": st.progress_pct,
                "stage_message": st.stage_message,
            }

        t_start = time.time()
        try:
            variants = image_manager.generate_image_variants(
                options,
                variants_count=variants_count,
                provider_name=req.provider,
                job_id=job_id,
            )
        except JobCancelledError as ce:
            crud.update_image_generation_job(conn, job_id, "cancelled", error_message=ce.message, duration_ms=int((time.time() - t_start) * 1000))
            raise HTTPException(status_code=499, detail={"code": ce.code, "message": ce.message, "job_id": job_id})
        except ProviderNotConfiguredError as nce:
            crud.update_image_generation_job(conn, job_id, "failed", error_message=nce.message, duration_ms=int((time.time() - t_start) * 1000))
            raise HTTPException(
                status_code=503,
                detail={
                    "code": nce.code,
                    "message": nce.message,
                    "missing_env_var": nce.env_var,
                    "can_use_local_fallback": True,
                    "job_id": job_id,
                },
            )
        except ProviderQuotaError as qe:
            crud.update_image_generation_job(conn, job_id, "failed", error_message=qe.message, duration_ms=int((time.time() - t_start) * 1000))
            raise HTTPException(
                status_code=429,
                detail={
                    "code": qe.code,
                    "message": qe.message,
                    "is_free_tier_zero": qe.is_free_tier_zero,
                    "can_use_local_fallback": True,
                    "job_id": job_id,
                },
            )
        except ImageProviderError as pe:
            crud.update_image_generation_job(conn, job_id, "failed", error_message=pe.message, duration_ms=int((time.time() - t_start) * 1000))
            raise HTTPException(
                status_code=pe.http_status,
                detail={"code": pe.code, "message": pe.message, "can_use_local_fallback": True, "job_id": job_id},
            )

        total_duration_ms = int((time.time() - t_start) * 1000)
        urls = [v["image_url"] for v in variants if v.get("success")]
        actual_provider = variants[0].get("provider", req.provider or "auto") if variants else (req.provider or "auto")
        actual_model = variants[0].get("model", "unknown") if variants else "unknown"
        actual_prompt = variants[0].get("prompt_used", preview_prompt) if variants else preview_prompt
        actual_cost = round(sum(float(v.get("cost_estimate", 0.0)) for v in variants), 4)

        crud.update_image_generation_job(
            conn,
            job_id,
            "succeeded",
            output_urls=urls,
            provider=actual_provider,
            model=actual_model,
            prompt_sent=actual_prompt,
            cost_estimate=actual_cost,
            duration_ms=total_duration_ms,
        )

        # Lưu từng biến thể vào media_assets kèm trạng thái tuân thủ & ai_generated trung thực
        for v in variants:
            if v.get("success"):
                asset_id = crud.create_media_asset(
                    conn,
                    asset_type="generated_image" if v.get("ai_generated") else "studio_composite_local",
                    file_path=v.get("file_path", ""),
                    file_url=v.get("image_url", ""),
                    file_size_bytes=os.path.getsize(v["file_path"]) if os.path.exists(v.get("file_path", "")) else 0,
                    aspect_ratio=v.get("aspect_ratio", "1:1"),
                    width=v.get("width", 1080),
                    height=v.get("height", 1080),
                    ai_generated=bool(v.get("ai_generated", False)),
                    ai_disclosure_label=bool(req.ai_disclosure_label and v.get("ai_generated", False)),
                    provider=v.get("provider", actual_provider),
                    model=v.get("model", actual_model),
                    prompt=v.get("prompt_used", actual_prompt),
                    owner_id=req.owner_id,
                    metadata_json=json.dumps(v.get("metadata", {}), ensure_ascii=False),
                    campaign_id=req.campaign_id,
                    post_id=req.post_id,
                    job_id=job_id,
                    compliance_status="pending_packaging_review" if creative_mode == "ai_redraw_experimental" else "approved",
                )
                v["asset_id"] = asset_id

        # Ở chế độ thử nghiệm AI vẽ lại sản phẩm, KHÔNG tự động ghi đè vào bài viết nếu user chưa xác nhận nhãn bao bì
        requires_packaging_verification = (creative_mode == "ai_redraw_experimental")
        if req.post_id and urls and (not requires_packaging_verification or req.ai_redraw_confirmed):
            crud.update_post_media(conn, req.post_id, urls[0])

        return {
            "success": True,
            "job_id": job_id,
            "provider": actual_provider,
            "model": actual_model,
            "ai_generated": bool(variants[0].get("ai_generated", False)) if variants else False,
            "duration_ms": total_duration_ms,
            "cost_estimate": actual_cost,
            "requires_packaging_verification": requires_packaging_verification,
            "variants": variants,
            "count": len(variants),
            "primary_image_url": urls[0] if urls else None,
        }
    finally:
        conn.close()


@app.post("/api/images/ai-prompt-assist")
def ai_prompt_assist_endpoint(req: AiPromptAssistRequest):
    """
    Agent viết và tinh chỉnh prompt ảnh thương mại đa ngành trước khi người dùng sinh ảnh.
    Gọi LLM thật (Gemini 3.6 Flash) nếu GEMINI_API_KEY đã cấu hình và không ở TESTING=1;
    fallback về prompt builder có cấu trúc khi offline/test.
    """
    from services.image_provider import STYLE_PRESETS, build_commercial_prompt
    style_key = req.style_preset or "studio_minimal"
    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["studio_minimal"])

    opts = {
        "product_name": req.product_name,
        "brand_name": req.brand_name or "",
        "industry": req.industry or req.category or "general",
        "product_description": req.product_description or "",
        "usp": req.usp or "",
        "key_message": req.key_message or "",
        "objective": req.objective or "product_showcase",
        "style_preset": style_key,
        "style_presets": req.style_presets or [style_key],
        "setting": req.setting or "",
        "aspect_ratio": req.aspect_ratio or "1:1",
        "character": req.character or "none",
        "character_details": req.character_details or "",
        "composition": req.composition or "close_up",
    }
    base_prompt, neg_prompt = build_commercial_prompt(opts, backdrop_only=False)
    llm_used = False

    # Thử dùng Gemini 3.6 Flash thật để nâng cấp câu chữ nghệ thuật chụp ảnh thương mại
    if os.getenv("TESTING") != "1" and os.getenv("GEMINI_API_KEY", "").strip():
        try:
            llm = LLMClient(temperature=0.6, max_retries=1)
            if llm.is_configured:
                sys_inst = (
                    "Bạn là Art Director & Commercial Photography Prompt Engineer chuyên nghiệp. "
                    "Nhiệm vụ: chuyển đổi thông tin đầu vào thành JSON gồm prompt tiếng Anh nhiếp ảnh thương mại (80-120 từ) "
                    "và negative_prompt (20-35 từ). Quy tắc bắt buộc: KHÔNG tự thêm chữ/text vào ảnh, "
                    "KHÔNG thay đổi nhãn/bao bì gốc, KHÔNG tạo ảnh before-after giả."
                )
                user_msg = (
                    f"Thông tin đầu vào: {json.dumps(opts, ensure_ascii=False)}\n"
                    'Trả về JSON đúng định dạng: {"prompt": "...", "negative_prompt": "..."}'
                )
                resp = llm.call_json(system_prompt=sys_inst, user_prompt=user_msg)
                if isinstance(resp, dict) and resp.get("prompt"):
                    base_prompt = str(resp["prompt"]).strip()
                    if resp.get("negative_prompt"):
                        neg_prompt = str(resp["negative_prompt"]).strip()
                    llm_used = True
        except Exception as e_llm:
            print(f"[WARN] AI prompt assist LLM fallback: {e_llm}")

    return {
        "success": True,
        "prompt": base_prompt,
        "suggested_prompt": base_prompt,
        "negative_prompt": neg_prompt,
        "lighting": style.get("lighting"),
        "style_info": style,
        "llm_enhanced": llm_used,
    }


@app.get("/api/images/styles")
def get_image_styles_endpoint():
    """Lấy toàn bộ danh mục preset đa ngành: phong cách, tỷ lệ, mục tiêu, nhân vật, góc chụp."""
    from services.image_provider import (
        STYLE_PRESETS,
        ASPECT_RATIO_MAP,
        INDUSTRY_PRESETS,
        IMAGE_OBJECTIVES,
        CHARACTER_OPTIONS,
        COMPOSITION_OPTIONS,
    )
    return {
        "styles": [
            {
                "id": k,
                "name": v["name"],
                "group": v.get("group", "Chung"),
                "industries": v.get("industries", ["all"]),
                "description": v["description"],
                "lighting": v.get("lighting"),
                "requires_real_data_upload": bool(v.get("requires_real_data_upload", False)),
            }
            for k, v in STYLE_PRESETS.items()
        ],
        "aspect_ratios": [
            {"ratio": k, "width": v[0], "height": v[1], "label": f"{k} ({v[0]}x{v[1]})"}
            for k, v in ASPECT_RATIO_MAP.items()
        ],
        "industries": INDUSTRY_PRESETS,
        "objectives": IMAGE_OBJECTIVES,
        "characters": CHARACTER_OPTIONS,
        "compositions": COMPOSITION_OPTIONS,
    }


@app.get("/api/images/providers/status")
def get_image_providers_status_endpoint():
    """Trả về trạng thái cấu hình thật của các Image Providers, biến môi trường còn thiếu và ước tính chi phí."""
    from services.image_provider import image_manager
    conn = get_connection()
    try:
        status = image_manager.get_providers_status()
        status["today_jobs_used"] = crud.count_today_image_jobs(conn)
        return status
    finally:
        conn.close()


@app.get("/api/images/jobs")
def list_image_jobs_endpoint(
    campaign_id: Optional[int] = Query(None),
    post_id: Optional[int] = Query(None),
    limit: int = Query(30),
):
    """Lấy lịch sử các tác vụ sinh ảnh kèm prompt đã gửi, provider, model, chi phí và thời gian."""
    conn = get_connection()
    try:
        return crud.list_image_generation_jobs(conn, campaign_id=campaign_id, post_id=post_id, limit=limit)
    finally:
        conn.close()


@app.get("/api/images/jobs/{job_id}")
def get_image_job_endpoint(job_id: int):
    """Lấy chi tiết và tiến độ thực tế (kèm % từ BackgroundJobWorker) của tác vụ sinh ảnh."""
    conn = get_connection()
    try:
        job = crud.get_image_generation_job(conn, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Không tìm thấy job sinh ảnh.")
        rt = job_worker.get_by_db_id("image", job_id)
        if rt:
            job["progress_pct"] = rt["progress_pct"]
            job["stage_message"] = rt["stage_message"]
            job["job_key"] = rt["job_key"]
            if rt.get("result"):
                job["runtime_result"] = rt["result"]
        else:
            job["progress_pct"] = 100 if job.get("status") == "succeeded" else (0 if job.get("status") == "queued" else 50)
        return job
    finally:
        conn.close()


@app.post("/api/images/jobs/{job_id}/cancel")
def cancel_image_job_endpoint(job_id: int):
    """Hủy một tác vụ sinh ảnh đang chạy hoặc đánh dấu hủy trong DB."""
    from services.image_provider import image_manager
    conn = get_connection()
    try:
        job = crud.get_image_generation_job(conn, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Không tìm thấy job sinh ảnh.")
        if job.get("status") in ("succeeded", "failed", "cancelled"):
            return {"success": False, "job_id": job_id, "status": job["status"], "message": f"Job đã ở trạng thái '{job['status']}', không thể hủy."}
        job_worker.cancel_job(f"image_{job_id}")
        image_manager.cancel_job(job_id)
        crud.cancel_image_generation_job(conn, job_id)
        return {"success": True, "job_id": job_id, "status": "cancelled", "message": "Đã gửi yêu cầu hủy job sinh ảnh."}
    finally:
        conn.close()


@app.get("/api/media/assets")
def get_media_assets_endpoint(
    request: Request,
    campaign_id: Optional[int] = Query(None),
    post_id: Optional[int] = Query(None),
    asset_type: Optional[str] = Query(None),
    owner_id: Optional[str] = Query(None),
    limit: int = Query(50),
):
    """Lấy danh sách tài nguyên Media Assets (kiểm tra quyền truy cập theo JWT / vai trò & owner_id)."""
    actor = _get_current_actor(request)
    actor_role = (actor.get("role") or "").strip().lower()
    actor_id = (actor.get("user_id") or "").strip()
    restricted_owner = None
    if actor_role == "content creator" and actor_id:
        allowed_owners = {x for x in (actor_id, (actor.get("username") or "").strip()) if x}
        if owner_id and owner_id.strip() not in allowed_owners:
            raise HTTPException(
                status_code=403,
                detail="Content Creator chỉ được xem tài nguyên do chính mình tạo hoặc tài nguyên dùng chung.",
            )
        restricted_owner = actor_id

    conn = get_connection()
    try:
        assets = crud.get_media_assets(
            conn,
            campaign_id=campaign_id,
            post_id=post_id,
            asset_type=asset_type,
            owner_id=owner_id,
            restricted_to_owner=restricted_owner,
            limit=limit,
        )
        return assets
    finally:
        conn.close()


@app.get("/api/videos/templates")
def get_video_templates_and_status_endpoint():
    """Lấy toàn bộ cấu hình Video Studio v3.1 (templates, tỷ lệ, thời lượng, giọng đọc TTS, trạng thái Video AI 2B, thư viện BGM)."""
    from services.video.short_video_producer import (
        VIDEO_TEMPLATES, VIDEO_ASPECT_RATIOS, DURATION_PRESETS, CAMERA_MOTIONS, TRANSITIONS, BGM_DIR
    )
    from services.video.tts_provider import tts_manager
    from services.video.video_ai_provider import video_ai_manager

    bgm_files = []
    if os.path.exists(BGM_DIR):
        for fn in sorted(os.listdir(BGM_DIR)):
            if fn.lower().endswith((".mp3", ".wav", ".m4a", ".ogg")):
                bgm_files.append({"name": fn, "url": f"/media/bgm/{fn}"})

    conn = get_connection()
    try:
        today_jobs = crud.count_today_video_jobs(conn)
    finally:
        conn.close()

    ai_status = video_ai_manager.get_status()
    ai_status["today_jobs_used"] = today_jobs

    return {
        "templates": VIDEO_TEMPLATES,
        "aspect_ratios": [
            {"ratio": k, "width": v[0], "height": v[1], "label": f"{k} ({v[0]}x{v[1]})"}
            for k, v in VIDEO_ASPECT_RATIOS.items()
        ],
        "durations": DURATION_PRESETS,
        "camera_motions": CAMERA_MOTIONS,
        "transitions": TRANSITIONS,
        "tts": tts_manager.get_status(),
        "video_ai": ai_status,
        "bgm_library": bgm_files,
    }


@app.post("/api/videos/script")
def generate_video_script_v31_endpoint(req: VideoScriptRequest):
    """Bước 2 (Phase 2A): Sinh kịch bản 3–10 cảnh kèm mô tả hình ảnh độc lập (visual_prompt), góc máy, chuyển động, thời lượng."""
    from services.video.short_video_producer import generate_video_script
    conn = get_connection()
    try:
        title = req.title or ""
        content = req.content or ""
        prod_name = req.product_name or ""
        channel = req.channel or "TikTok"
        if req.post_id:
            p = crud.get_post_by_id(conn, req.post_id)
            if p:
                title = title or p.get("title", "")
                content = content or p.get("content", "")
                channel = req.channel or p.get("channel") or "TikTok"
                if p.get("campaign_id") and not prod_name:
                    camp = crud.get_campaign_by_id(conn, p["campaign_id"])
                    prod_name = (camp or {}).get("product_name") or (camp or {}).get("name") or ""

        scenes = generate_video_script(
            post_title=title,
            post_content=content,
            product_name=prod_name,
            channel=channel,
            target_duration_sec=req.target_duration_sec,
            template_id=req.template_id or "product_ad",
            industry=req.industry or "general",
            scene_count=req.scene_count,
        )
        return {
            "success": True,
            "post_id": req.post_id,
            "template_id": req.template_id,
            "target_duration_sec": req.target_duration_sec,
            "scenes_count": len(scenes),
            "script_scenes": scenes,
        }
    finally:
        conn.close()


@app.post("/api/videos/scenes/generate-visual")
def generate_video_scene_visuals_endpoint(req: VideoSceneVisualRequest):
    """Bước 3 (Phase 2A): Sinh ảnh AI thật (dùng Phase 1 Image Provider — Cloudflare FLUX / Composite) cho 1 cảnh hoặc toàn bộ cảnh."""
    from services.image_provider import image_manager, ImageProviderError
    prod_path = _safe_resolve_media_path(req.product_image_url) if req.product_image_url else None

    target_indices = (
        [req.scene_index]
        if req.scene_index is not None and 0 <= req.scene_index < len(req.scenes)
        else list(range(len(req.scenes)))
    )

    updated_scenes = [dict(sc) for sc in req.scenes]
    generated_count = 0
    errors: List[str] = []

    conn = get_connection()
    try:
        for idx in target_indices:
            sc = updated_scenes[idx]
            # Khi tạo hàng loạt, bỏ qua cảnh đã có hình sẵn trừ khi chỉ định rõ scene_index
            if req.scene_index is None and sc.get("media_url"):
                continue
            opts = {
                "product_name": req.product_name or "Sản phẩm thương mại",
                "product_image_path": prod_path,
                "industry": req.industry or "general",
                "style_preset": req.style_preset or "studio_minimal",
                "aspect_ratio": req.aspect_ratio or "9:16",
                "prompt": sc.get("visual_prompt") or sc.get("visual_text") or f"Commercial shot for {req.product_name}",
                "include_text": False,
                "allow_local_fallback": bool(req.allow_local_fallback),
                "post_id": req.post_id,
                "campaign_id": req.campaign_id,
            }
            try:
                variants = image_manager.generate_image_variants(opts, variants_count=1, provider_name=req.provider or "auto")
                v = variants[0]
                sc["media_url"] = v["image_url"]
                sc["media_path"] = v["file_path"]
                sc["media_type"] = "image"
                sc["ai_generated"] = bool(v.get("ai_generated", False))
                sc["visual_provider"] = v.get("provider")
                generated_count += 1

                crud.create_media_asset(
                    conn,
                    asset_type="video_scene_visual",
                    file_path=v.get("file_path", ""),
                    file_url=v.get("image_url", ""),
                    file_size_bytes=os.path.getsize(v["file_path"]) if os.path.exists(v.get("file_path", "")) else 0,
                    aspect_ratio=req.aspect_ratio or "9:16",
                    width=v.get("width", 1080),
                    height=v.get("height", 1920),
                    ai_generated=bool(v.get("ai_generated", False)),
                    provider=v.get("provider"),
                    model=v.get("model"),
                    prompt=v.get("prompt_used"),
                    campaign_id=req.campaign_id,
                    post_id=req.post_id,
                    compliance_status="approved",
                )
            except ImageProviderError as pe:
                errors.append(f"Cảnh {idx + 1}: {pe.message}")
            except Exception as exc:
                errors.append(f"Cảnh {idx + 1}: {exc}")

        return {
            "success": generated_count > 0 or len(errors) == 0,
            "generated_count": generated_count,
            "scenes": updated_scenes,
            "errors": errors,
        }
    finally:
        conn.close()


@app.post("/api/videos/upload-media")
async def upload_video_studio_media_endpoint(
    file: UploadFile = File(...),
    media_kind: str = Form("scene_media"),  # scene_media (image/video) | bgm (audio) | logo (image)
    campaign_id: Optional[int] = Form(None),
    rights_confirmed: bool = Form(True),
):
    """Upload ảnh/clip thật cho từng cảnh, logo hoặc nhạc nền có bản quyền vào Video Studio."""
    if media_kind == "bgm" and not rights_confirmed:
        raise HTTPException(status_code=400, detail="Vui lòng xác nhận nhạc nền tải lên có quyền sử dụng hợp pháp.")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Tệp tải lên rỗng.")

    orig_name = os.path.basename(file.filename or "upload.bin")
    ext = orig_name.rsplit(".", 1)[-1].lower() if "." in orig_name else ""

    if media_kind == "bgm":
        if ext not in ("mp3", "wav", "m4a", "ogg"):
            raise HTTPException(status_code=400, detail="Nhạc nền chỉ chấp nhận định dạng MP3, WAV, M4A, OGG.")
        if len(content) > 15 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Nhạc nền vượt quá giới hạn 15MB.")
        target_dir = os.path.join(MEDIA_ROOT, "bgm")
        os.makedirs(target_dir, exist_ok=True)
        safe_name = f"bgm_{int(time.time() * 1000)}_{abs(hash(orig_name)) % 10000}.{ext}"
        dest = os.path.join(target_dir, safe_name)
        with open(dest, "wb") as f:
            f.write(content)
        return {"success": True, "media_kind": "bgm", "media_type": "audio", "file_url": f"/media/bgm/{safe_name}", "file_path": dest, "filename": orig_name}

    # Image or Video clip cho cảnh / logo
    is_video = ext in ("mp4", "mov", "webm")
    is_image = ext in ("png", "jpg", "jpeg", "webp")
    if not (is_video or is_image):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ ảnh (PNG, JPG, WEBP) hoặc video clip (MP4, MOV, WEBM).")
    if len(content) > (50 * 1024 * 1024 if is_video else 10 * 1024 * 1024):
        raise HTTPException(status_code=400, detail="Dung lượng tệp vượt quá giới hạn cho phép (10MB ảnh / 50MB video).")

    w, h = 1080, 1920
    if is_image:
        import io as _io
        from PIL import Image as _PILImage
        try:
            with _PILImage.open(_io.BytesIO(content)) as im:
                im.verify()
            with _PILImage.open(_io.BytesIO(content)) as im2:
                w, h = im2.size
        except Exception:
            raise HTTPException(status_code=400, detail="Tệp ảnh không hợp lệ (kiểm tra magic bytes thất bại).")

    sub = "video_clips" if is_video else "video_scenes"
    target_dir = os.path.join(MEDIA_ROOT, sub)
    os.makedirs(target_dir, exist_ok=True)
    safe_name = f"{media_kind}_{int(time.time() * 1000)}_{abs(hash(orig_name)) % 100000}.{ext}"
    dest = os.path.join(target_dir, safe_name)
    with open(dest, "wb") as f:
        f.write(content)
    url = f"/media/{sub}/{safe_name}"

    conn = get_connection()
    try:
        asset_id = crud.create_media_asset(
            conn,
            asset_type="video_clip_upload" if is_video else "video_scene_image",
            file_path=dest,
            file_url=url,
            file_size_bytes=len(content),
            mime_type=file.content_type or ("video/mp4" if is_video else "image/png"),
            width=w,
            height=h,
            ai_generated=False,
            provider="user_upload",
            campaign_id=campaign_id,
            compliance_status="approved",
        )
        return {
            "success": True,
            "asset_id": asset_id,
            "media_kind": media_kind,
            "media_type": "video" if is_video else "image",
            "file_url": url,
            "file_path": dest,
            "filename": orig_name,
            "width": w,
            "height": h,
        }
    finally:
        conn.close()


@app.post("/api/videos/assemble")
def assemble_video_v31_endpoint(req: VideoAssembleRequest):
    """
    Bước 4–5 (Phase 2A): Dựng hoàn chỉnh video nhiều cảnh bằng FFmpeg (Ken Burns + xfade + phụ đề vùng an toàn
    + TTS đa adapter + nhạc nền BGM + xuất SRT), hoặc render lại riêng 1 cảnh (`rerender_only_scene_index`).
    """
    from services.video.short_video_producer import assemble_video_project
    conn = get_connection()
    try:
        # 1. Kiểm duyệt Brand Auditor toàn bộ lời thoại, phụ đề, chữ hiển thị và CTA (Quy tắc A3.12)
        all_texts: List[str] = [req.cta_end_text or ""]
        for sc in req.scenes:
            all_texts.extend([
                str(sc.get("voiceover_text") or ""),
                str(sc.get("subtitle_text") or ""),
                str(sc.get("visual_text") or ""),
            ])
        viol = _audit_visual_texts(conn, all_texts)
        if viol:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "BRAND_COMPLIANCE_BLOCKED",
                    "message": f"Nội dung kịch bản/phụ đề video vi phạm tiêu chuẩn thương hiệu: '{viol.get('offending_text')}'. Gợi ý: {viol.get('suggested_fix')}",
                    "violation": viol,
                },
            )

        # 2. Giải mã an toàn đường dẫn media cho từng cảnh (chống path traversal)
        resolved_scenes: List[Dict[str, Any]] = []
        for idx, sc in enumerate(req.scenes):
            sc_copy = dict(sc)
            sc_copy.setdefault("scene_id", f"sc_{idx + 1}")
            sc_copy.setdefault("scene_index", idx + 1)
            if sc_copy.get("media_url"):
                sc_copy["media_path"] = _safe_resolve_media_path(sc_copy["media_url"])
            elif sc_copy.get("media_path"):
                # Đảm bảo media_path cũng nằm trong MEDIA_ROOT
                real_base = os.path.realpath(MEDIA_ROOT)
                real_cand = os.path.realpath(str(sc_copy["media_path"]))
                if not real_cand.startswith(real_base + os.sep):
                    raise HTTPException(status_code=400, detail="Đường dẫn media cảnh nằm ngoài phạm vi cho phép.")
            resolved_scenes.append(sc_copy)

        bgm_path = _safe_resolve_media_path(req.bgm_url) if req.bgm_url else None
        logo_path = _safe_resolve_media_path(req.brand_logo_url) if req.brand_logo_url else None
        project_key = req.project_key or (f"post_{req.post_id}_{int(time.time()) % 100000}" if req.post_id else f"vid_{int(time.time())}")
        total_dur = sum(max(1.0, float(s.get("duration_sec", 4.0))) for s in resolved_scenes)

        job_id = crud.create_video_generation_job(
            conn,
            provider="ffmpeg_2a",
            mode="assembly_2a",
            campaign_id=req.campaign_id,
            post_id=req.post_id,
            owner_id=req.owner_id,
            project_key=project_key,
            model="ffmpeg-kenburns-v3.1",
            aspect_ratio=req.aspect_ratio or "9:16",
            duration_target_sec=total_dur,
            scenes_json=json.dumps([{k: v for k, v in s.items() if k != "media_path"} for s in resolved_scenes], ensure_ascii=False),
            options_json=json.dumps({
                "voice_id": req.voice_id, "voice_speed": req.voice_speed,
                "enable_tts": req.enable_tts, "bgm_volume": req.bgm_volume,
                "burn_subtitles": req.burn_subtitles,
                "rerender_only_scene_index": req.rerender_only_scene_index,
            }, ensure_ascii=False),
            ai_generated=any(bool(s.get("ai_generated")) for s in resolved_scenes),
            cost_estimate=0.0,
            status="queued" if req.async_mode else "running",
        )

        if req.async_mode:
            def _bg_assemble_task(progress_cb, cancel_ev):
                progress_cb(15, f"Đang dựng {len(resolved_scenes)} phân cảnh bằng FFmpeg...")
                t_bg = time.time()
                bg_conn = get_connection()
                try:
                    crud.update_video_generation_job(bg_conn, job_id, "running")
                    res_bg = assemble_video_project(
                        project_key=project_key,
                        scenes=resolved_scenes,
                        aspect_ratio=req.aspect_ratio or "9:16",
                        voice_id=req.voice_id or "female_warm",
                        voice_speed=req.voice_speed,
                        pause_between_scenes_sec=req.pause_between_scenes_sec,
                        enable_tts=bool(req.enable_tts and os.getenv("TESTING") != "1"),
                        bgm_path=bgm_path,
                        bgm_volume=req.bgm_volume,
                        burn_subtitles=req.burn_subtitles,
                        brand_logo_path=logo_path,
                        cta_end_text=req.cta_end_text or "",
                        require_real_media=req.require_real_media,
                        rerender_only_scene_index=req.rerender_only_scene_index,
                    )
                    dur_bg = int((time.time() - t_bg) * 1000)
                    if cancel_ev.is_set():
                        crud.update_video_generation_job(bg_conn, job_id, "cancelled", error_message="Đã hủy theo yêu cầu", duration_ms=dur_bg)
                        return {"success": False, "status": "cancelled", "job_id": job_id}
                    if not res_bg.get("success"):
                        crud.update_video_generation_job(bg_conn, job_id, "failed", error_message=res_bg.get("message"), duration_ms=dur_bg)
                        raise RuntimeError(res_bg.get("message") or "Lỗi dựng video FFmpeg")
                    progress_cb(90, "Đang lưu MP4 & SRT vào Media Assets...")
                    crud.update_video_generation_job(
                        bg_conn, job_id, "succeeded",
                        output_video_url=res_bg["video_url"], output_video_path=res_bg["video_path"],
                        output_srt_url=res_bg["srt_url"], output_srt_path=res_bg["srt_path"],
                        audio_status=res_bg.get("audio_status", "unknown"), duration_ms=dur_bg,
                    )
                    crud.create_media_asset(
                        bg_conn,
                        asset_type="generated_video",
                        file_path=res_bg["video_path"],
                        file_url=res_bg["video_url"],
                        file_size_bytes=res_bg.get("file_size_bytes", 0),
                        mime_type="video/mp4",
                        aspect_ratio=res_bg["aspect_ratio"],
                        width=res_bg["width"],
                        height=res_bg["height"],
                        ai_generated=any(bool(s.get("ai_generated")) for s in resolved_scenes),
                        provider="ffmpeg_2a",
                        model="ffmpeg-kenburns-v3.1",
                        owner_id=req.owner_id,
                        campaign_id=req.campaign_id,
                        post_id=req.post_id,
                        compliance_status="approved",
                    )
                    res_bg["job_id"] = job_id
                    res_bg["duration_ms"] = dur_bg
                    return res_bg
                except Exception as exc_bg:
                    crud.update_video_generation_job(bg_conn, job_id, "failed", error_message=str(exc_bg), duration_ms=int((time.time() - t_bg) * 1000))
                    raise
                finally:
                    bg_conn.close()

            st = job_worker.submit_job(
                job_type="video",
                worker_fn=_bg_assemble_task,
                job_key=f"video_{job_id}",
                db_job_id=job_id,
            )
            return {
                "success": True,
                "async_mode": True,
                "job_id": job_id,
                "job_key": st.job_key,
                "status": st.status,
                "progress_pct": st.progress_pct,
                "stage_message": st.stage_message,
            }

        t0 = time.time()
        try:
            res = assemble_video_project(
                project_key=project_key,
                scenes=resolved_scenes,
                aspect_ratio=req.aspect_ratio or "9:16",
                voice_id=req.voice_id or "female_warm",
                voice_speed=req.voice_speed,
                pause_between_scenes_sec=req.pause_between_scenes_sec,
                enable_tts=bool(req.enable_tts and os.getenv("TESTING") != "1"),
                bgm_path=bgm_path,
                bgm_volume=req.bgm_volume,
                burn_subtitles=req.burn_subtitles,
                brand_logo_path=logo_path,
                cta_end_text=req.cta_end_text or "",
                require_real_media=req.require_real_media,
                rerender_only_scene_index=req.rerender_only_scene_index,
            )
        except Exception as exc:
            crud.update_video_generation_job(conn, job_id, "failed", error_message=str(exc), duration_ms=int((time.time() - t0) * 1000))
            raise HTTPException(status_code=500, detail={"code": "ASSEMBLY_ERROR", "message": str(exc), "job_id": job_id})

        if not res.get("success"):
            crud.update_video_generation_job(conn, job_id, "failed", error_message=res.get("message"), duration_ms=int((time.time() - t0) * 1000))
            raise HTTPException(status_code=400, detail={**res, "job_id": job_id})

        dur_ms = int((time.time() - t0) * 1000)
        crud.update_video_generation_job(
            conn,
            job_id,
            "succeeded",
            output_video_url=res["video_url"],
            output_video_path=res["video_path"],
            output_srt_url=res["srt_url"],
            output_srt_path=res["srt_path"],
            audio_status=res.get("audio_status", "unknown"),
            duration_ms=dur_ms,
        )

        crud.create_media_asset(
            conn,
            asset_type="generated_video",
            file_path=res["video_path"],
            file_url=res["video_url"],
            file_size_bytes=res.get("file_size_bytes", 0),
            mime_type="video/mp4",
            aspect_ratio=res["aspect_ratio"],
            width=res["width"],
            height=res["height"],
            ai_generated=any(bool(s.get("ai_generated")) for s in resolved_scenes),
            provider="ffmpeg_2a",
            model="ffmpeg-kenburns-v3.1",
            campaign_id=req.campaign_id,
            post_id=req.post_id,
            compliance_status="approved",
        )

        res["job_id"] = job_id
        res["duration_ms"] = dur_ms
        return res
    finally:
        conn.close()


@app.post("/api/videos/ai-clip")
def generate_video_ai_clip_2b_endpoint(req: VideoAiClipRequest):
    """
    Phase 2B: Gọi Video AI Provider (Runway / Veo / Kling) sinh clip text-to-video / image-to-video.
    Nếu chưa cấu hình key -> trả lỗi cấu hình minh bạch (HTTP 503) kèm gợi ý dùng Phase 2A.
    """
    from services.video.video_ai_provider import video_ai_manager, VideoProviderError, VideoProviderNotConfiguredError
    conn = get_connection()
    try:
        max_daily = int(os.getenv("MAX_DAILY_VIDEO_JOBS", "50"))
        if crud.count_today_video_jobs(conn, owner_id=req.owner_id) >= max_daily:
            raise HTTPException(status_code=429, detail={"code": "DAILY_QUOTA_EXCEEDED", "message": f"Đã chạm hạn mức {max_daily} video job/ngày."})

        img_path = _safe_resolve_media_path(req.image_url) if req.image_url else None
        est = video_ai_manager.estimate_cost(req.provider, req.duration_sec)
        job_id = crud.create_video_generation_job(
            conn,
            provider=req.provider,
            mode="ai_video_2b",
            campaign_id=req.campaign_id,
            post_id=req.post_id,
            owner_id=req.owner_id,
            aspect_ratio=req.aspect_ratio,
            duration_target_sec=req.duration_sec,
            script_json=json.dumps({"prompt": req.prompt}, ensure_ascii=False),
            ai_generated=True,
            cost_estimate=est["cost_estimate_usd"],
            status="queued" if req.async_mode else "running",
        )

        if req.async_mode:
            def _bg_video_ai_task(progress_cb, cancel_ev):
                progress_cb(15, f"Đang gửi yêu cầu sinh clip tới {req.provider}...")
                t_bg = time.time()
                bg_conn = get_connection()
                try:
                    crud.update_video_generation_job(bg_conn, job_id, "running")
                    res_bg = video_ai_manager.generate_ai_clip(
                        provider_id=req.provider,
                        prompt=req.prompt,
                        duration_sec=req.duration_sec,
                        aspect_ratio=req.aspect_ratio,
                        image_path=img_path,
                        job_id=job_id,
                    )
                    crud.update_video_generation_job(
                        bg_conn, job_id, "succeeded",
                        output_video_url=res_bg["clip_url"], output_video_path=res_bg["clip_path"],
                        model=res_bg.get("model"),
                        cost_estimate=res_bg.get("cost_estimate", est["cost_estimate_usd"]),
                        duration_ms=res_bg.get("duration_ms", int((time.time() - t_bg) * 1000)),
                    )
                    res_bg["job_id"] = job_id
                    return res_bg
                except Exception as exc_bg:
                    crud.update_video_generation_job(bg_conn, job_id, "failed", error_message=str(exc_bg), duration_ms=int((time.time() - t_bg) * 1000))
                    raise
                finally:
                    bg_conn.close()

            st = job_worker.submit_job(
                job_type="video_ai",
                worker_fn=_bg_video_ai_task,
                job_key=f"video_{job_id}",
                db_job_id=job_id,
                cancel_hook=lambda: video_ai_manager.cancel_job(job_id),
            )
            return {
                "success": True,
                "async_mode": True,
                "job_id": job_id,
                "job_key": st.job_key,
                "status": st.status,
                "progress_pct": st.progress_pct,
                "stage_message": st.stage_message,
                "cost_estimate_usd": est["cost_estimate_usd"],
            }

        t0 = time.time()
        try:
            res = video_ai_manager.generate_ai_clip(
                provider_id=req.provider,
                prompt=req.prompt,
                duration_sec=req.duration_sec,
                aspect_ratio=req.aspect_ratio,
                image_path=img_path,
                job_id=job_id,
            )
        except VideoProviderNotConfiguredError as nce:
            crud.update_video_generation_job(conn, job_id, "failed", error_message=nce.message, duration_ms=int((time.time() - t0) * 1000))
            raise HTTPException(
                status_code=503,
                detail={
                    "code": nce.code,
                    "message": nce.message,
                    "missing_env_var": nce.env_var,
                    "recommended_mode": "assembly_2a",
                    "cost_estimate_usd": est["cost_estimate_usd"],
                    "job_id": job_id,
                },
            )
        except VideoProviderError as vpe:
            crud.update_video_generation_job(conn, job_id, "failed", error_message=vpe.message, duration_ms=int((time.time() - t0) * 1000))
            raise HTTPException(status_code=vpe.http_status, detail={"code": vpe.code, "message": vpe.message, "job_id": job_id})

        crud.update_video_generation_job(
            conn,
            job_id,
            "succeeded",
            output_video_url=res["clip_url"],
            output_video_path=res["clip_path"],
            model=res.get("model"),
            cost_estimate=res.get("cost_estimate", est["cost_estimate_usd"]),
            duration_ms=res.get("duration_ms", 0),
        )
        res["job_id"] = job_id
        return res
    finally:
        conn.close()


@app.get("/api/videos/jobs")
def list_video_jobs_endpoint(campaign_id: Optional[int] = Query(None), post_id: Optional[int] = Query(None), limit: int = Query(30)):
    conn = get_connection()
    try:
        return crud.list_video_generation_jobs(conn, campaign_id=campaign_id, post_id=post_id, limit=limit)
    finally:
        conn.close()


@app.get("/api/videos/jobs/{job_id}")
def get_video_job_endpoint(job_id: int):
    conn = get_connection()
    try:
        job = crud.get_video_generation_job(conn, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Không tìm thấy video job.")
        rt = job_worker.get_job(f"video_{job_id}")
        if rt:
            job["progress_pct"] = rt["progress_pct"]
            job["stage_message"] = rt["stage_message"]
            job["job_key"] = rt["job_key"]
            if rt.get("result"):
                job["runtime_result"] = rt["result"]
        else:
            job["progress_pct"] = 100 if job.get("status") == "succeeded" else (0 if job.get("status") == "queued" else 50)
        return job
    finally:
        conn.close()


@app.post("/api/videos/jobs/{job_id}/cancel")
def cancel_video_job_endpoint(job_id: int):
    from services.video.video_ai_provider import video_ai_manager
    conn = get_connection()
    try:
        job = crud.get_video_generation_job(conn, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Không tìm thấy video job.")
        if job.get("status") in ("succeeded", "failed", "cancelled"):
            return {"success": False, "job_id": job_id, "status": job["status"]}
        job_worker.cancel_job(f"video_{job_id}")
        video_ai_manager.cancel_job(job_id)
        crud.cancel_video_generation_job(conn, job_id)
        return {"success": True, "job_id": job_id, "status": "cancelled", "message": "Đã hủy video job."}
    finally:
        conn.close()


@app.get("/api/jobs")
def list_background_jobs_endpoint(job_type: Optional[str] = Query(None), limit: int = Query(30)):
    """Liệt kê các tác vụ nền đang/đã chạy trong BackgroundJobWorker."""
    return job_worker.list_jobs(job_type=job_type, limit=limit)


@app.get("/api/jobs/{job_key}")
def get_background_job_endpoint(job_key: str):
    """Polling tiến độ thực 0-100% và kết quả của tác vụ nền (image / video / video_ai / koc_audit)."""
    st = job_worker.get_job(job_key)
    if not st:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tác vụ nền '{job_key}'.")
    return st


@app.post("/api/jobs/{job_key}/cancel")
def cancel_background_job_endpoint(job_key: str):
    """Hủy tác vụ nền theo job_key."""
    ok = job_worker.cancel_job(job_key)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tác vụ nền '{job_key}'.")
    return {"success": True, "job_key": job_key, "status": "cancelled", "message": "Đã gửi lệnh hủy tác vụ nền."}


@app.post("/api/posts/{post_id}/generate-script")
def generate_post_script_endpoint(post_id: int):
    """[Tương thích ngược v3.0] Bước 1: Tạo kịch bản phân cảnh (Hook -> Vấn đề -> Giải pháp -> CTA) trước khi dựng video."""
    from services.video.short_video_producer import generate_video_script
    conn = get_connection()
    try:
        p = crud.get_post_by_id(conn, post_id)
        if not p:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")
        camp = crud.get_campaign_by_id(conn, p.get("campaign_id")) if p.get("campaign_id") else None
        scenes = generate_video_script(
            post_title=p.get("title", ""),
            post_content=p.get("content", ""),
            product_name=(camp or {}).get("product_name") or (camp or {}).get("name") or "",
            channel=p.get("channel") or "TikTok",
            target_duration_sec=15,
        )
        return {"success": True, "post_id": post_id, "script_scenes": scenes}
    finally:
        conn.close()


@app.post("/api/posts/{post_id}/generate-video")
def generate_post_video_endpoint(post_id: int, req: Optional[GenerateVideoRequest] = None):
    """[Tương thích ngược v3.0] Tự động dựng video ngắn 9:16 (1080x1920) mp4 kèm giọng đọc AI và phụ đề cho bài viết."""
    conn = get_connection()
    try:
        p = crud.get_post_by_id(conn, post_id)
        if not p:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")

        scenes = req.script_scenes if req else None
        base_txt = (req.base_text if req and req.base_text else None) or p.get("content", "")

        video_res = produce_short_video(
            post_id=post_id,
            script_scenes=scenes,
            base_text=base_txt,
            aspect_ratio=(req.aspect_ratio if req and req.aspect_ratio else "9:16"),
            voice_id=(req.voice_id if req and req.voice_id else "female_warm"),
            voice_speed=(req.voice_speed if req and req.voice_speed else 1.0),
        )
        return video_res
    finally:
        conn.close()


@app.post("/api/video/audit-koc")
async def audit_koc_video_endpoint(
    video: UploadFile = File(...),
    campaign_id: int = Form(1),
    async_mode: bool = Form(False),
):
    """Kiểm duyệt video KOC theo mốc giây bằng STT thật (chạy non-blocking qua threadpool hoặc BackgroundJobWorker)."""
    orig = os.path.basename(video.filename or "koc_upload.mp4")
    ext = orig.rsplit(".", 1)[-1].lower() if "." in orig else "mp4"
    if ext not in ("mp4", "mov", "webm", "mkv", "wav", "mp3", "m4a"):
        raise HTTPException(status_code=400, detail="Định dạng video/audio KOC không hợp lệ (hỗ trợ MP4, MOV, WEBM, MP3, WAV).")
    content = await video.read()
    if not content:
        raise HTTPException(status_code=400, detail="Tệp video tải lên rỗng.")
    if len(content) > 100 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Dung lượng video KOC vượt quá 100MB.")

    safe_name = f"koc_{int(time.time() * 1000)}_{abs(hash(orig)) % 100000}.{ext}"
    dest_path = os.path.join(UPLOAD_KOC_DIR, safe_name)
    with open(dest_path, "wb") as buffer:
        buffer.write(content)

    if async_mode:
        def _bg_koc_task(progress_cb, cancel_ev):
            progress_cb(20, "Đang tách âm thanh WAV 16kHz & bóc băng giọng nói KOC...")
            rep = audit_koc_video(video_path=dest_path, campaign_id=campaign_id)
            progress_cb(95, "Hoàn tất rà soát tuân thủ 3 lớp.")
            return rep

        st = job_worker.submit_job(job_type="koc_audit", worker_fn=_bg_koc_task)
        return {
            "success": True,
            "async_mode": True,
            "job_key": st.job_key,
            "status": st.status,
            "progress_pct": st.progress_pct,
            "stage_message": st.stage_message,
        }

    # Không bao giờ chặn event loop chính của FastAPI/Uvicorn
    report = await asyncio.to_thread(audit_koc_video, video_path=dest_path, campaign_id=campaign_id)
    return report


@app.post("/api/posts/{post_id}/publish-now")
def publish_post_now_endpoint(
    post_id: int,
    request: Request,
    force: bool = Query(False),
    target_platform: Optional[str] = Query(None),
    body: Optional[Dict[str, Any]] = Body(default=None),
):
    """Xuất bản ngay lập tức bài viết lên Fanpage, YouTube Shorts, WordPress, Webhook hoặc AuraAI Web Portal."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    resolved_target = target_platform or (body.get("target_platform") if isinstance(body, dict) else None)
    try:
        res = publish_post_now(post_id, force=force, target_platform=resolved_target)
    except PermissionError as pe:
        raise HTTPException(
            status_code=400,
            detail={"code": "POST_NOT_APPROVED", "message": str(pe)},
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))

    if not res.get("success", True):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "PUBLISH_FAILED",
                "message": res.get("error") or "Xuất bản thất bại. Vui lòng kiểm tra cấu hình kênh.",
                "platform": res.get("platform"),
                "mode": res.get("mode"),
            },
        )
    return res


@app.post("/api/posts/{post_id}/sync-metrics")
def sync_post_metrics_endpoint(post_id: int):
    """Đồng bộ chỉ số tương tác thật và tự động đưa vào Brand Memory nếu đạt tier high."""
    res = sync_post_metrics_now(post_id)
    return res


@app.get("/api/published-metrics")
def get_published_metrics_endpoint(
    campaign_id: Optional[int] = Query(None),
    platform: Optional[str] = Query(None),
    exclude_simulated: bool = Query(False),
):
    """Lấy danh sách các bài đăng đã xuất bản kèm mode ('live' vs 'simulated') và nguồn dữ liệu."""
    from services.analytics_service import _infer_published_mode
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """SELECT m.id, m.post_id, m.platform, m.external_post_id, m.post_url, m.status,
                      m.likes, m.comments, m.shares, m.views, m.performance_tier,
                      m.mode, m.data_source, m.published_at, m.last_synced_at,
                      p.title, p.channel, p.campaign_id, p.scheduled_date
               FROM published_posts_metrics m
               LEFT JOIN campaign_posts p ON m.post_id = p.id
               ORDER BY m.id DESC LIMIT 100"""
        )
        rows = cursor.fetchall()
        results = []
        for r in rows:
            if isinstance(r, dict):
                item = dict(r)
                item["published_at"] = str(item.get("published_at") or "")
                item["last_synced_at"] = str(item.get("last_synced_at") or "")
                item["scheduled_date"] = str(item.get("scheduled_date") or "")
            else:
                item = {
                    "id": r[0], "post_id": r[1], "platform": r[2], "external_post_id": r[3],
                    "post_url": r[4], "status": r[5], "likes": r[6], "comments": r[7],
                    "shares": r[8], "views": r[9], "performance_tier": r[10],
                    "mode": r[11], "data_source": r[12],
                    "published_at": str(r[13]), "last_synced_at": str(r[14]),
                    "title": r[15], "channel": r[16], "campaign_id": r[17], "scheduled_date": str(r[18] or ""),
                }
            mode = _infer_published_mode(item)
            item["mode"] = mode
            item["is_simulated"] = (mode == "simulated")
            if campaign_id is not None and item.get("campaign_id") != campaign_id:
                continue
            if platform and platform.lower() != "all" and platform.lower() not in (item.get("platform") or "").lower():
                continue
            if exclude_simulated and item["is_simulated"]:
                continue
            results.append(item)
        return results
    finally:
        conn.close()


@app.get("/api/brand-memory")
def get_brand_memory_endpoint(
    brand_id: str = "default",
    top_k: int = 20,
    q: Optional[str] = Query(None),
    memory_type: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
):
    """Lấy & tìm kiếm danh sách các bài học Brand Memory AI đã lưu (tương thích ngược v3.0)."""
    conn = get_connection()
    try:
        return crud.search_brand_memory_records(
            conn,
            brand_id=brand_id,
            q=q,
            memory_type=memory_type,
            channel=channel,
            limit=top_k,
        )
    finally:
        conn.close()


@app.delete("/api/brand-memory/{memory_id}")
def delete_brand_memory_endpoint(
    memory_id: int,
    request: Request,
    user_role: Optional[str] = Query(None),
):
    """Phase 3C: Xóa một mẫu đã học trong Brand Memory (kiểm tra phân quyền JWT / vai trò)."""
    allowed_roles = {"admin", "system admin", "marketing lead", "reviewer", "legal reviewer"}
    _require_roles(request, allowed_roles, fallback_role=user_role, require_explicit_in_testing=True)
    conn = get_connection()
    try:
        ok = crud.delete_brand_memory_record(conn, memory_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy Brand Memory #{memory_id}.")
        return {"success": True, "deleted_id": memory_id, "message": f"Đã xóa mẫu Brand Memory #{memory_id}."}
    finally:
        conn.close()


@app.post("/api/posts/{post_id}/publish")
def publish_post_endpoint(
    post_id: int,
    request: Request,
    force: bool = Query(False),
    target_platform: Optional[str] = Query(None),
    body: Optional[Dict[str, Any]] = Body(default=None),
):
    """Xuất bản bài viết qua bộ điều phối đa kênh thật (Fanpage / YouTube / WordPress / Webhook / AuraAI Web)."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    resolved_target = target_platform or (body.get("target_platform") if isinstance(body, dict) else None)
    try:
        res = publish_post_now(post_id, force=force, target_platform=resolved_target)
    except PermissionError as pe:
        raise HTTPException(
            status_code=400,
            detail={"code": "POST_NOT_APPROVED", "message": str(pe)},
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))

    if not res.get("success", True):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "PUBLISH_FAILED",
                "message": res.get("error") or "Xuất bản thất bại.",
                "platform": res.get("platform"),
                "mode": res.get("mode"),
            },
        )
    return {
        "success": True,
        "post_id": post_id,
        "platform": res.get("platform", ""),
        "status": res.get("status", "Published"),
        "mode": res.get("mode", "simulated"),
        "published_at": res.get("published_at", datetime.now().strftime("%H:%M:%S")),
        "post_url": res.get("post_url", ""),
    }


# --- USERS & RBAC ---

@app.get("/api/users")
def list_users():
    """Lấy danh sách người dùng từ DB với last_login thực tế."""
    conn = get_connection()
    try:
        users = crud.get_all_users(conn)
        formatted = []
        for u in users:
            name = u.get("full_name") or u.get("username")
            initials = "".join([part[0] for part in name.split()]).upper()[:2] or "US"
            raw_last_login = u.get("last_login")
            last_login_str = str(raw_last_login)[:19] if raw_last_login else "Chưa đăng nhập"
            formatted.append({
                "id": u.get("id"),
                "username": u.get("username"),
                "name": name,
                "initials": initials,
                "email": u.get("email") or f"{u.get('username')}@aura.ai",
                "role": u.get("role") or "Content Creator",
                "status": "Active" if u.get("is_active") else "Inactive",
                "two_fa": False,
                "last_login": last_login_str,
            })
        return formatted
    finally:
        conn.close()


@app.post("/api/users")
def create_user_endpoint(req: UserCreateRequest, request: Request):
    """Thêm tài khoản người dùng vào DB (yêu cầu quyền Admin và mật khẩu >= 6 ký tự)."""
    _require_roles(request, {"admin", "system admin"})
    pwd = (req.password or "").strip()
    if len(pwd) < 6:
        raise HTTPException(status_code=400, detail="Mật khẩu phải có tối thiểu 6 ký tự.")
    allowed_user_roles = {"Admin", "Marketing Lead", "Content Creator"}
    target_role = req.role if req.role in allowed_user_roles else "Content Creator"
    conn = get_connection()
    try:
        uid = crud.create_user(
            conn,
            username=req.username,
            password=pwd,
            full_name=req.name,
            email=req.email or "",
            role=target_role,
        )
        return {"id": uid, "message": "Đã tạo tài khoản thành công trong DB."}
    finally:
        conn.close()


@app.delete("/api/users/{user_id}")
def delete_user_endpoint(user_id: int, request: Request):
    """Xóa tài khoản người dùng khỏi DB (chỉ dành cho Admin)."""
    _require_roles(request, {"admin", "system admin"})
    conn = get_connection()
    try:
        ok = crud.delete_user(conn, user_id)
        return {"success": ok, "message": f"Đã xóa người dùng #{user_id}."}
    finally:
        conn.close()


@app.post("/api/auth/login")
@app.post("/api/login")
def login_endpoint(req: LoginRequest, response: Response):
    """Xác thực đăng nhập thật, cấp JWT ký HS256 và gắn cookie HttpOnly cho truy cập media."""
    conn = get_connection()
    try:
        user = crud.authenticate_user(conn, req.username, req.password)
        if not user:
            raise HTTPException(status_code=401, detail="Tên đăng nhập hoặc mật khẩu không chính xác, hoặc tài khoản đã bị vô hiệu hóa.")

        full_name = user.get("full_name") or user.get("username")
        words = full_name.split()
        initials = "".join([w[0] for w in words[:2]]).upper() if words else "US"
        role = user.get("role") or "Marketing Lead"
        remember = bool(req.remember_me)
        jwt_token = create_access_token(
            user_id=int(user["id"]),
            username=str(user["username"]),
            role=role,
            remember_me=remember,
        )
        max_age = REMEMBER_TOKEN_TTL_SEC if remember else DEFAULT_TOKEN_TTL_SEC
        response.set_cookie(
            key=AUTH_COOKIE_NAME,
            value=jwt_token,
            httponly=True,
            samesite="lax",
            max_age=max_age,
            path="/",
        )

        return {
            "success": True,
            "user": {
                "id": user.get("id"),
                "username": user.get("username"),
                "name": full_name,
                "initials": initials,
                "email": user.get("email") or f"{user.get('username')}@marketing.ai",
                "role": role,
                "status": "Active" if user.get("is_active") else "Disabled",
                "two_fa": False,
                "last_login": str(user.get("last_login") or "")[:19],
            },
            "token": jwt_token,
            "token_type": "Bearer",
        }
    finally:
        conn.close()


@app.post("/api/auth/logout")
def logout_endpoint(response: Response):
    """Đăng xuất phiên hiện tại và xóa cookie xác thực."""
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")
    return {"success": True, "message": "Đã đăng xuất thành công."}


@app.get("/api/auth/me")
def get_current_user_endpoint(request: Request):
    """Xác minh JWT hiện tại và trả về thông tin người dùng đã xác thực."""
    actor = _get_current_actor(request)
    if not actor["authenticated"]:
        raise HTTPException(status_code=401, detail={"code": "AUTH_REQUIRED", "message": "Chưa đăng nhập hoặc thiếu JWT hợp lệ."})
    return {"authenticated": True, "user": actor}


# --- SYSTEM STATS ---

@app.get("/api/stats")
def get_system_stats():
    """Lấy số liệu tổng hợp hệ thống trực tiếp từ DB (không hardcode)."""
    start_t = time.time()
    conn = get_connection()
    try:
        db_type = get_db_type(conn)
        camps = crud.get_all_campaigns(conn)
        posts = crud.get_all_posts(conn)
        users = crud.get_all_users(conn)

        cur = conn.cursor()
        total_tokens = 0
        total_cost = 0.0
        try:
            cur.execute("SELECT COALESCE(SUM(COALESCE(input_tokens,0) + COALESCE(output_tokens,0)), 0), COALESCE(SUM(COALESCE(cost_usd,0)), 0) FROM ai_jobs")
            row = cur.fetchone()
            if row:
                if isinstance(row, dict):
                    vals = list(row.values())
                    total_tokens = int(vals[0] or 0)
                    total_cost = float(vals[1] or 0.0)
                else:
                    total_tokens = int(row[0] or 0)
                    total_cost = float(row[1] or 0.0)
        except Exception:
            pass
        finally:
            cur.close()

        latency_ms = round((time.time() - start_t) * 1000, 1)
        return {
            "system_health": "Healthy",
            "outages": 0,
            "total_tokens_used": total_tokens,
            "token_cost": f"${total_cost:.4f}",
            "active_users": len(users),
            "database_engine": "PostgreSQL 16" if db_type == "postgres" else "SQLite 3 Fallback",
            "db_latency_ms": latency_ms,
            "campaigns_count": len(camps),
            "posts_count": len(posts),
        }
    finally:
        conn.close()


# ============================================================
# === NEW SCHEMAS ===
# ============================================================

class TransitionRequest(BaseModel):
    to_status: str

class ObjectiveCreateRequest(BaseModel):
    objective_type: str
    metric: str
    target_value: float
    unit: Optional[str] = None
    deadline: str
    baseline_value: Optional[float] = None

class BudgetLineCreateRequest(BaseModel):
    category: str
    channel: Optional[str] = None
    planned_amount: float
    note: Optional[str] = ""

class PerformanceMetricRequest(BaseModel):
    channel: str
    metric_date: str
    traffic_type: Optional[str] = "organic"
    post_id: Optional[int] = None
    views: Optional[int] = 0
    impressions: Optional[int] = 0
    reach: Optional[int] = 0
    engagements: Optional[int] = 0
    clicks: Optional[int] = 0
    leads: Optional[int] = 0
    orders: Optional[int] = 0
    conversions: Optional[int] = None
    gmv: Optional[float] = 0
    revenue: Optional[float] = None
    spend: Optional[float] = 0
    ad_spend: Optional[float] = None
    content_type: Optional[str] = None
    brand_name: Optional[str] = None
    product_name: Optional[str] = None
    data_source: Optional[str] = "manual_input"
    mode: Optional[str] = "manual"

class PartnerCreateRequest(BaseModel):
    partner_type: str
    name: str
    platform: Optional[str] = None
    follower_count: Optional[int] = 0
    contact_email: Optional[str] = None
    fee_per_post: Optional[float] = None

class AiJobRequest(BaseModel):
    agent: str
    type: Optional[str] = "swot"
    data: Optional[Any] = None
    campaign_id: Optional[int] = None

class ProductClaimCreateRequest(BaseModel):
    claim_text: str
    claim_type: Optional[str] = "benefit"
    valid_until: Optional[str] = "2027-12-31"

class ClaimApproveRequest(BaseModel):
    approved_by: Optional[str] = "Legal Reviewer"

class RunPipelineRequest(BaseModel):
    brand_rule_id: Optional[int] = 1
    num_posts: Optional[int] = 5
    run_async: Optional[bool] = False
    ad_style: Optional[str] = "auto_mix"

class PostFeedbackRequest(BaseModel):
    feedback_note: Optional[str] = ""
    edited_content: Optional[str] = None
    is_approved: Optional[bool] = True

class ApiKeysConfigRequest(BaseModel):
    gemini_api_key: Optional[str] = None
    tiktok_secret: Optional[str] = None
    meta_token: Optional[str] = None

class MarketAnalysisSaveRequest(BaseModel):
    swot: Optional[Dict[str, Any]] = None
    competitors: Optional[List[Dict[str, Any]]] = None
    stp: Optional[Dict[str, Any]] = None
    personas: Optional[List[Dict[str, Any]]] = None


# ============================================================
# === COMPLIANCE ENGINE (3 lớp) ===
# ============================================================

import re

_CORE_CRITICAL = [
    ("cam kết 100%", "CORE-001", "Cụm từ cam kết tuyệt đối không có bằng chứng.", "Thay bằng: 'có thể giúp cải thiện...' hoặc dẫn chứng nghiên cứu cụ thể."),
    ("đảm bảo 100%", "CORE-001", "Cụm từ cam kết tuyệt đối không có bằng chứng.", "Thay bằng: 'có thể giúp cải thiện...' hoặc dẫn chứng nghiên cứu cụ thể."),
    ("chắc chắn 100%", "CORE-001", "Cụm từ cam kết tuyệt đối không có bằng chứng.", "Thay bằng: 'có thể giúp cải thiện...'."),
    ("chữa khỏi", "CORE-002", "Ngôn ngữ điều trị bệnh không được dùng cho mỹ phẩm.", "Dùng: 'giúp làm dịu', 'hỗ trợ cải thiện'."),
    ("trị dứt điểm", "CORE-002", "Tuyên bố chữa trị dứt điểm không phù hợp với mỹ phẩm.", "Dùng: 'giúp giảm thiểu', 'hỗ trợ kiểm soát'."),
    ("thần dược", "CORE-003", "Từ 'thần dược' gây hiểu lầm về công dụng sản phẩm.", "Mô tả cụ thể thành phần và tác dụng thực tế."),
    ("số 1 việt nam", "CORE-004", "Tuyên bố dẫn đầu thị trường cần có bằng chứng kiểm định.", "Thêm nguồn: 'theo khảo sát X năm Y' hoặc bỏ tuyên bố."),
]

_CORE_WARNING = [
    ("tốt nhất", "CORE-005", "Từ ngữ tuyệt đối yêu cầu bằng chứng.", "Thêm nguồn hoặc giải thích cụ thể."),
    ("duy nhất", "CORE-005", "Tuyên bố độc quyền cần căn cứ pháp lý.", "Thêm: 'Tính năng X độc quyền theo bằng sáng chế số...'"),
    ("vô địch", "CORE-005", "Từ ngữ cường điệu, không phù hợp.", "Dùng ngôn ngữ cụ thể và có thể kiểm chứng."),
    ("không tác dụng phụ", "CORE-006", "Tuyên bố an toàn tuyệt đối không có căn cứ.", "Dùng: 'Đã thử nghiệm da liễu' hoặc 'Phù hợp với da nhạy cảm'."),
]

_COSMETICS_CRITICAL = [
    ("điều trị", "COS-001", "Từ 'điều trị' thuộc lĩnh vực y tế, không phù hợp với mỹ phẩm.", "Dùng: 'chăm sóc', 'cải thiện', 'hỗ trợ'."),
    ("chữa bệnh", "COS-001", "Mỹ phẩm không được phép tuyên bố chữa bệnh.", "Dùng: 'giúp làm dịu', 'hỗ trợ phục hồi da'."),
    ("bác sĩ khuyên dùng", "COS-002", "Tuyên bố được bác sĩ khuyên cần có văn bản xác nhận.", "Thêm thông tin bác sĩ cụ thể hoặc bỏ tuyên bố."),
    ("đặc trị", "COS-003", "Ngôn ngữ y tế không phù hợp với mỹ phẩm.", "Dùng: 'chuyên biệt cho', 'thiết kế dành cho'."),
    ("kháng sinh", "COS-004", "Từ dược phẩm không được dùng trong quảng cáo mỹ phẩm.", "Mô tả thành phần cụ thể (vd: Niacinamide giúp giảm mụn)."),
]

_COSMETICS_WARNING = [
    ("tiêm filler", "COS-005", "So sánh với thủ thuật y tế nhạy cảm.", "Dùng: 'hiệu quả căng mịn tương đương' + disclaimer."),
    ("botox", "COS-005", "So sánh với thủ thuật y tế nhạy cảm.", "Dùng: 'giúp làm mờ nếp nhăn tạm thời'."),
    ("phẫu thuật", "COS-006", "So sánh với phẫu thuật gây hiểu lầm.", "Mô tả rõ hiệu quả thực tế của sản phẩm."),
]


def run_compliance_engine(content: str, post_kind: str = "organic",
                          disclosure_label: str = None,
                          brand_mandatory: list = None) -> Dict[str, Any]:
    """Chạy compliance engine 3 lớp và trả về kết quả."""
    findings = []
    text_lower = (content or "").lower()

    # Layer 1: Core Critical
    for kw, code, msg, suggestion in _CORE_CRITICAL:
        if kw in text_lower:
            findings.append({
                "rule_code": code,
                "severity": "critical",
                "field": "content",
                "matched_text": kw,
                "message": msg,
                "suggestion": suggestion
            })

    # Layer 1: Core Warning
    for kw, code, msg, suggestion in _CORE_WARNING:
        if kw in text_lower:
            findings.append({
                "rule_code": code,
                "severity": "warning",
                "field": "content",
                "matched_text": kw,
                "message": msg,
                "suggestion": suggestion
            })

    # Layer 2: Industry Cosmetics Critical
    for kw, code, msg, suggestion in _COSMETICS_CRITICAL:
        if kw in text_lower:
            findings.append({
                "rule_code": code,
                "severity": "critical",
                "field": "content",
                "matched_text": kw,
                "message": msg,
                "suggestion": suggestion
            })

    # Layer 2: Industry Cosmetics Warning
    for kw, code, msg, suggestion in _COSMETICS_WARNING:
        if kw in text_lower:
            findings.append({
                "rule_code": code,
                "severity": "warning",
                "field": "content",
                "matched_text": kw,
                "message": msg,
                "suggestion": suggestion
            })

    # Layer 3: Brand — disclosure label bắt buộc cho paid/creator
    if post_kind in ("paid_ad", "creator_partnership") and not disclosure_label:
        findings.append({
            "rule_code": "BRAND-001",
            "severity": "critical",
            "field": "disclosure_label",
            "matched_text": "(thiếu nhãn quảng cáo)",
            "message": "Bài có quan hệ thương mại phải có nhãn quảng cáo rõ ràng.",
            "suggestion": "Thêm nhãn '#QuảngCáo', '#Sponsored' hoặc 'Nội dung được tài trợ bởi...'."
        })

    # Layer 3: Brand — mandatory keywords check
    if brand_mandatory:
        for kw in brand_mandatory:
            if kw.lower() not in text_lower:
                findings.append({
                    "rule_code": "BRAND-002",
                    "severity": "warning",
                    "field": "content",
                    "matched_text": f"(thiếu từ khóa: {kw})",
                    "message": f"Từ khóa thương hiệu bắt buộc '{kw}' chưa xuất hiện trong nội dung.",
                    "suggestion": f"Thêm từ khóa '{kw}' vào nội dung bài đăng."
                })

    n_critical = sum(1 for f in findings if f["severity"] == "critical")
    n_warning = sum(1 for f in findings if f["severity"] == "warning")
    n_info = sum(1 for f in findings if f["severity"] == "info")
    score = max(0, 100 - 40 * n_critical - 10 * n_warning - 2 * n_info)
    risk_level = "critical" if n_critical > 0 else ("warning" if n_warning > 0 else "low")

    return {"score": score, "risk_level": risk_level, "findings": findings}


# ============================================================
# === NEW API ENDPOINTS ===
# ============================================================

# --- Campaign Transition ---

@app.post("/api/campaigns/{campaign_id}/transition")
def transition_campaign(campaign_id: int, req: TransitionRequest, request: Request):
    """Chuyển trạng thái chiến dịch sang trạng thái mới (yêu cầu quyền Admin / Marketing Lead)."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    allowed = {"Draft", "In-Progress", "Review", "Approved", "Published", "Archived", "Paused"}
    if req.to_status not in allowed:
        raise HTTPException(status_code=400, detail=f"to_status không hợp lệ. Cho phép: {allowed}")
    conn = get_connection()
    try:
        ok = crud.update_campaign_status(conn, campaign_id, req.to_status)
        if not ok:
            raise HTTPException(status_code=404, detail="Không tìm thấy chiến dịch.")
        return {"success": True, "campaign_id": campaign_id, "new_status": req.to_status}
    finally:
        conn.close()


# --- Objectives ---

@app.get("/api/campaigns/{campaign_id}/objectives")
def list_objectives(campaign_id: int):
    """Lấy danh sách mục tiêu SMART của chiến dịch."""
    conn = get_connection()
    try:
        return crud.get_objectives(conn, campaign_id)
    finally:
        conn.close()


@app.post("/api/campaigns/{campaign_id}/objectives")
def create_objective(campaign_id: int, req: ObjectiveCreateRequest):
    """Tạo mục tiêu SMART cho chiến dịch."""
    conn = get_connection()
    try:
        oid = crud.create_objective(
            conn, campaign_id=campaign_id,
            objective_type=req.objective_type, metric=req.metric,
            target_value=req.target_value, unit=req.unit,
            deadline=req.deadline, baseline_value=req.baseline_value
        )
        return {"id": oid, "message": "Đã tạo mục tiêu SMART thành công."}
    finally:
        conn.close()


# --- Budget Lines ---

@app.get("/api/campaigns/{campaign_id}/budget-lines")
def list_budget_lines(campaign_id: int):
    """Lấy danh sách dòng ngân sách của chiến dịch."""
    conn = get_connection()
    try:
        return crud.get_budget_lines(conn, campaign_id)
    finally:
        conn.close()


@app.post("/api/campaigns/{campaign_id}/budget-lines")
def create_budget_line(campaign_id: int, req: BudgetLineCreateRequest):
    """Tạo dòng ngân sách mới cho chiến dịch."""
    conn = get_connection()
    try:
        cat = (req.category or "other").lower().strip()
        if cat in ("media", "ads", "advertising"):
            cat = "paid_media"
        allowed_cats = ('paid_media','kol_koc','production','event','promotion','sponsorship','tools','contingency','other')
        if cat not in allowed_cats:
            cat = "other"
        bid = crud.create_budget_line(
            conn, campaign_id=campaign_id,
            category=cat, channel=req.channel or "",
            planned_amount=req.planned_amount, note=req.note or ""
        )
        return {"id": bid, "message": "Đã thêm dòng ngân sách thành công."}
    finally:
        conn.close()


# --- Compliance Check ---

@app.post("/api/posts/{post_id}/compliance-check")
def run_compliance_check(post_id: int):
    """Chạy compliance engine 3 lớp cho bài viết và lưu kết quả vào DB."""
    conn = get_connection()
    try:
        post = crud.get_post_by_id(conn, post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết.")

        content = post.get("content", "")
        post_kind = post.get("post_kind", "organic")
        disclosure_label = post.get("disclosure_label")

        # Lấy brand mandatory keywords từ brand_rules
        brand_mandatory = []
        try:
            rules = crud.get_all_brand_rules(conn)
            if rules:
                mk = rules[0].get("mandatory_keywords", "")
                brand_mandatory = [w.strip() for w in (mk or "").split(",") if w.strip()]
        except Exception:
            pass

        result = run_compliance_engine(
            content=content,
            post_kind=post_kind,
            disclosure_label=disclosure_label,
            brand_mandatory=brand_mandatory
        )

        check_id = crud.create_compliance_check(
            conn, post_id=post_id,
            score=result["score"],
            risk_level=result["risk_level"],
            findings=result["findings"],
            engine_version="1.0"
        )

        return {
            "check_id": check_id,
            "post_id": post_id,
            "score": result["score"],
            "risk_level": result["risk_level"],
            "findings": result["findings"],
            "violations": result["findings"],
            "disclaimer": "Kết quả hỗ trợ rà soát rủi ro, không thay thế ý kiến của người có thẩm quyền."
        }
    finally:
        conn.close()


# --- Performance Metrics ---

@app.get("/api/campaigns/{campaign_id}/performance")
def get_campaign_performance(campaign_id: int):
    """Lấy số liệu hiệu suất của chiến dịch."""
    conn = get_connection()
    try:
        return crud.get_campaign_performance(conn, campaign_id)
    finally:
        conn.close()


@app.post("/api/campaigns/{campaign_id}/performance")
def submit_performance(campaign_id: int, req: PerformanceMetricRequest):
    """Nhập số liệu hiệu suất thực cho chiến dịch (ghi rõ nguồn dữ liệu & mode)."""
    conn = get_connection()
    try:
        final_spend = req.spend if (req.spend and req.spend > 0) else (req.ad_spend or 0.0)
        final_conv = req.conversions if req.conversions is not None else (req.orders or 0)
        final_rev = req.revenue if req.revenue is not None else (req.gmv or 0.0)
        ok = crud.upsert_performance_metrics(
            conn,
            campaign_id=campaign_id,
            channel=req.channel,
            metric_date=req.metric_date,
            traffic_type=req.traffic_type or "organic",
            post_id=req.post_id,
            views=req.views or 0,
            impressions=req.impressions or 0,
            reach=req.reach or 0,
            engagements=req.engagements or 0,
            clicks=req.clicks or 0,
            leads=req.leads or 0,
            orders=final_conv,
            conversions=final_conv,
            gmv=final_rev,
            revenue=final_rev,
            spend=final_spend,
            content_type=req.content_type,
            brand_name=req.brand_name,
            product_name=req.product_name,
            data_source=req.data_source or "manual_input",
            mode=req.mode or "manual",
        )
        return {
            "success": ok,
            "message": "Đã lưu số liệu hiệu suất thật.",
            "data_source": req.data_source or "manual_input",
            "mode": req.mode or "manual",
        }
    finally:
        conn.close()


# ============================================================
# === PHASE 4: REAL ANALYTICS DASHBOARD, CSV IMPORT & AI INSIGHTS ===
# ============================================================

@app.get("/api/analytics/dashboard")
def get_analytics_dashboard_endpoint(
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    product: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    content_type: Optional[str] = Query(None),
    post_status: Optional[str] = Query(None),
):
    """
    Phase 4: Tổng hợp 100% số liệu thật từ CSDL với 7 bộ lọc, loại trừ dữ liệu simulated khỏi KPI thật,
    trả 'Chưa có dữ liệu' khi thiếu đầu vào hoặc mẫu số = 0.
    """
    from services.analytics_service import compute_analytics_dashboard
    conn = get_connection()
    try:
        filters = {
            "date_from": date_from,
            "date_to": date_to,
            "campaign_id": campaign_id,
            "brand": brand,
            "product": product,
            "platform": platform,
            "content_type": content_type,
            "post_status": post_status,
        }
        return compute_analytics_dashboard(conn, filters=filters)
    finally:
        conn.close()


@app.post("/api/analytics/ai-insights")
def get_analytics_ai_insights_endpoint(filters: Optional[Dict[str, Any]] = Body(default=None)):
    """
    Phase 4 Item 6: AI Performance Insights có nêu rõ số liệu căn cứ & cỡ mẫu;
    nếu không đủ dữ liệu thì trả rõ 'Chưa đủ dữ liệu để kết luận'.
    """
    from services.analytics_service import compute_analytics_dashboard, generate_ai_performance_insights
    conn = get_connection()
    try:
        dashboard = compute_analytics_dashboard(conn, filters=filters or {})
        llm_client = LLMClient() if os.getenv("TESTING") != "1" else None
        return generate_ai_performance_insights(dashboard, llm_client=llm_client)
    finally:
        conn.close()


@app.get("/api/analytics/csv-template")
def download_analytics_csv_template():
    """Tải file mẫu CSV nhập chi phí, doanh thu & chỉ số hiệu suất có cấu trúc."""
    from fastapi.responses import Response
    from services.analytics_service import CSV_TEMPLATE_CONTENT
    return Response(
        content=CSV_TEMPLATE_CONTENT.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="auraai_performance_template.csv"'},
    )


@app.post("/api/analytics/import-csv")
async def import_analytics_csv_endpoint(
    file: UploadFile = File(...),
    campaign_id: Optional[int] = Form(None),
    source_label: str = Form("csv_import"),
):
    """Nhập file CSV chi phí / doanh thu / hiệu suất có cấu trúc vào bảng `performance_metrics`."""
    from services.analytics_service import parse_metrics_csv
    fname = os.path.basename(file.filename or "metrics.csv")
    if not fname.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Chỉ chấp nhận tệp định dạng .csv có cấu trúc.")
    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Kích thước file CSV vượt quá 10MB.")

    valid_rows, errors = parse_metrics_csv(raw, default_campaign_id=campaign_id, source_label=source_label or "csv_import")
    if not valid_rows:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "CSV_INVALID",
                "message": (errors[0]["message"] if errors else "Không có dòng hợp lệ nào trong file CSV."),
                "errors": errors,
            },
        )

    conn = get_connection()
    try:
        inserted = crud.bulk_insert_performance_metrics(conn, valid_rows)
        return {
            "success": True,
            "inserted_rows": inserted,
            "skipped_errors": errors,
            "data_source": source_label or "csv_import",
            "message": f"Đã nạp thành công {inserted} dòng số liệu từ CSV (nguồn: {source_label or 'csv_import'}).",
        }
    finally:
        conn.close()


# --- Partners ---

@app.get("/api/partners")
def list_partners():
    """Lấy danh sách tất cả đối tác (KOL/KOC/agency)."""
    conn = get_connection()
    try:
        return crud.get_all_partners(conn)
    finally:
        conn.close()


@app.post("/api/partners")
def create_partner(req: PartnerCreateRequest):
    """Thêm đối tác mới vào hệ thống."""
    conn = get_connection()
    try:
        pid = crud.create_partner(
            conn, partner_type=req.partner_type, name=req.name,
            platform=req.platform, follower_count=req.follower_count or 0,
            contact_email=req.contact_email, fee_per_post=req.fee_per_post
        )
        return {"id": pid, "message": "Đã thêm đối tác thành công."}
    finally:
        conn.close()


# --- AI Jobs ---

@app.get("/api/ai-jobs")
def list_ai_jobs():
    """Lấy danh sách AI jobs gần nhất."""
    conn = get_connection()
    try:
        return crud.get_all_ai_jobs(conn)
    finally:
        conn.close()


@app.post("/api/ai-jobs")
def create_ai_job_endpoint(req: AiJobRequest):
    """Khởi tạo và thực thi tác vụ AI theo quy trình 4 giai đoạn."""
    conn = get_connection()
    try:
        camp_id = req.campaign_id or 1
        job_id = crud.create_ai_job(conn, agent=req.agent, campaign_id=camp_id, input_data=req.model_dump())
        
        output_data = ""
        llm_used = False
        llm_client = None
        req_data = req.data
        if req.agent == "market_intel":
            req_type = req.type or "swot"
            if req_type == "swot":
                # Phân tích định lượng chuyên sâu
                camp = crud.get_campaign_by_id(conn, camp_id) or {}
                budget_str = str(camp.get("budget") or "")
                
                # Ưu tiên gọi trực tiếp Mô hình AI Gemini thật (LLM) nếu có API Key
                llm_used = False
                if os.getenv("TESTING") != "1":
                    try:
                        llm_client = LLMClient()
                        if llm_client.is_configured:
                            s = (req_data.get("strengths") or "").strip()
                            w = (req_data.get("weaknesses") or "").strip()
                            o = (req_data.get("opportunities") or "").strip()
                            t = (req_data.get("threats") or "").strip()
                            sys_p = (
                                "Bạn là Giám đốc Chiến lược Marketing (Chief Marketing Officer - CMO) hàng đầu tại thị trường Việt Nam.\n"
                                "Nhiệm vụ của bạn là phân tích sâu sắc dữ liệu đầu vào của sản phẩm, lập Báo cáo Tình báo Chiến lược & Kế hoạch Tác chiến GTM (Go-To-Market) chuyên sâu, sắc sảo:\n"
                                "1. BỨC TRANH THỊ TRƯỜNG & ĐỐI THỦ CẠNH TRANH THỰC TẾ TẠI VIỆT NAM (phân khúc, đối thủ lớn, khoảng trống chiến lược).\n"
                                "2. GIẢI MÃ TÂM LÝ & 3 RÀO CẢN MUA HÀNG LỚN NHẤT CỦA KHÁCH HÀNG Ở MỨC GIÁ NÀY.\n"
                                "3. KẾ HOẠCH TÁC CHIẾN GO-TO-MARKET 3 GIAI ĐOẠN CỤ THỂ (Giai đoạn 1 Teaser/Blind test, Giai đoạn 2 Bẻ gãy rào cản giá/bảo hành, Giai đoạn 3 Phân phối trải nghiệm).\n"
                                "4. BỘ CHỈ SỐ BENCHMARK NGÀNH & MÔ HÌNH PHỄU THỰC CHIẾN (Thời gian cân nhắc, CVR, Target CAC, Phân bổ ngân sách).\n"
                                "5. MA TRẬN PHỐI HỢP CHIẾN LƯỢC HÀNH ĐỘNG TOWS CHUYÊN SÂU (CHIẾN LƯỢC S-O, CHIẾN LƯỢC W-O, CHIẾN LƯỢC S-T, CHIẾN LƯỢC W-T).\n"
                                "6. CẢNH BÁO PHÁP LÝ (Luật Quảng cáo Việt Nam) VÀ RỦI RO KỸ THUẬT.\n"
                                "Yêu cầu: Viết chuyên nghiệp, sắc sảo, không chung chung, dùng số liệu và thuật ngữ marketing chuyên nghiệp thực chiến."
                            )
                            user_p = (
                                f"Dữ liệu phân tích SWOT đầu vào:\n"
                                f"- Điểm mạnh (Strengths): {s}\n"
                                f"- Điểm yếu (Weaknesses): {w}\n"
                                f"- Cơ hội (Opportunities): {o}\n"
                                f"- Thách thức (Threats): {t}\n"
                                f"- Ngân sách chiến dịch: {budget_str}\n\n"
                                "Hãy phân tích toàn diện và đưa ra báo cáo chiến lược hoàn chỉnh."
                            )
                            output_data = llm_client.call(sys_p, user_p)
                            if output_data and len(output_data) > 100:
                                llm_used = True
                    except Exception as e_llm:
                        logger.warning(f"Lỗi khi gọi Gemini LLM: {e_llm}, sử dụng engine dự phòng")

                if not llm_used or not output_data:
                    if isinstance(req_data, dict) and any(str(v).strip() for v in req_data.values()):
                        output_data = analyze_swot(req_data, budget_str=budget_str)
                    else:
                        output_data = analyze_swot({}, budget_str=budget_str)
            elif req_type == "competitor":
                comps = req_data if isinstance(req_data, list) else []
                output_data = analyze_competitors(comps)
            elif req_type == "stp":
                if isinstance(req_data, dict):
                    output_data = analyze_stp(req_data.get("stp", {}), req_data.get("personas", []))
                else:
                    output_data = analyze_stp({}, [])
            else:
                output_data = f"Đã hoàn thành phân tích {req_type} cho chiến dịch."
        elif req.agent == "brief_architect":
            camp = crud.get_campaign_by_id(conn, camp_id) or {}
            p_name = camp.get("product_name") or camp.get("name") or "Sản phẩm chiến dịch"
            p_target = camp.get("target_audience") or "Khách hàng tiềm năng mục tiêu"
            p_chan = camp.get("channels") or "TikTok, Instagram, Facebook"
            p_voice = camp.get("brand_voice") or "Sáng tạo, Chuyên nghiệp"
            output_data = (
                f"📋 [Agent 02 - Brief Architect] Creative Brief Tự Động Hóa Cho: {p_name}\n"
                f"{'='*65}\n"
                f"• Định vị chiến dịch: {camp.get('name', 'Chiến dịch trọng điểm')}\n"
                f"• Phân khúc khách hàng mục tiêu: {p_target}\n"
                f"• Kênh truyền thông phân phối: {p_chan}\n"
                f"• Giọng văn thương hiệu (Brand Voice): {p_voice}\n"
                f"• Ma trận trụ cột nội dung đề xuất (Content Pillars):\n"
                f"  1. Hero Hook (Nhận diện & Gây sốc thông số): Video ngắn tập trung trực diện vào tính năng nổi bật nhất.\n"
                f"  2. Social Proof & Blind Test: Đánh giá thực nghiệm khách quan từ chuyên gia & Reviewer.\n"
                f"  3. Conversion & Urgency: Thúc đẩy hành động mua ngay với đặc quyền bảo hành và tài chính linh hoạt."
            )
        else:
            output_data = "Tác vụ AI hoàn thành thành công."

        # Ghi nhận đúng số token/chi phí thực tế từ LLM (0 nếu không gọi LLM thật)
        real_in_tok = int((llm_client.last_usage.get("input_tokens") if llm_used else 0) or 0)
        real_out_tok = int((llm_client.last_usage.get("output_tokens") if llm_used else 0) or 0)
        real_cost = float((llm_client.last_usage.get("cost_usd") if llm_used else 0.0) or 0.0)
        crud.update_ai_job(
            conn,
            job_id=job_id,
            status="succeeded",
            output={"result": output_data},
            tokens_in=real_in_tok,
            tokens_out=real_out_tok,
            cost=real_cost,
        )
        
        return {
            "id": job_id,
            "agent": req.agent,
            "status": "succeeded",
            "output": output_data,
            "message": "Phân tích AI hoàn thành thành công."
        }
    finally:
        conn.close()


# --- PRODUCTS & CLAIMS (Nguyên tắc P3 & Mục 5.3) ---

@app.get("/api/products")
def list_products():
    """Lấy danh sách sản phẩm từ DB."""
    conn = get_connection()
    try:
        return crud.get_all_products(conn)
    finally:
        conn.close()


@app.get("/api/products/{product_id}/claims")
def list_product_claims(product_id: int):
    """Lấy danh sách các claim được duyệt và chờ duyệt của sản phẩm."""
    conn = get_connection()
    try:
        return crud.get_claims_by_product(conn, product_id)
    finally:
        conn.close()


@app.post("/api/products/{product_id}/claims")
def create_claim_endpoint(product_id: int, req: ProductClaimCreateRequest):
    """Tạo claim mới ở trạng thái draft (chờ Legal duyệt theo nguyên tắc P3)."""
    conn = get_connection()
    try:
        ctype = (req.claim_type or "benefit").lower().strip()
        allowed_types = ('benefit', 'ingredient', 'certification', 'comparison', 'statistic', 'other')
        if ctype not in allowed_types:
            ctype = 'benefit'
        cid = crud.create_product_claim(conn, product_id, req.claim_text, ctype, req.valid_until)
        return {"id": cid, "message": "Claim đã được lưu ở trạng thái draft, cần Legal phê duyệt trước khi AI được phép sử dụng."}
    finally:
        conn.close()


@app.post("/api/claims/{claim_id}/approve")
def approve_claim_endpoint(claim_id: int, req: ClaimApproveRequest, request: Request):
    """Phê duyệt claim sản phẩm (Legal Reviewer / Compliance Auditor / Lead / Admin)."""
    _require_roles(
        request,
        {"admin", "system admin", "marketing lead", "compliance auditor", "reviewer", "legal reviewer"},
    )
    conn = get_connection()
    try:
        ok = crud.approve_claim(conn, claim_id, req.approved_by)
        return {"success": ok, "message": f"Claim #{claim_id} đã được phê duyệt hợp lệ."}
    finally:
        conn.close()


# --- AI PIPELINE ORCHESTRATION ---

@app.post("/api/campaigns/{campaign_id}/run-pipeline")
def run_campaign_pipeline_endpoint(
    campaign_id: int,
    req: Optional[RunPipelineRequest] = None,
    background_tasks: BackgroundTasks = BackgroundTasks()
):
    """
    Chạy toàn bộ quy trình AI Multi-Agent v3.0:
    Agent 1 (Market Intelligence) -> Agent 2 (Per-Post Copywriter) <-> Agent 3 (Reflection Loop).
    Hỗ trợ cả chế độ đồng bộ và chạy nền bất đồng bộ (BackgroundTasks).
    """
    conn = get_connection()
    try:
        camp = crud.get_campaign_by_id(conn, campaign_id)
        if not camp:
            raise HTTPException(status_code=404, detail="Không tìm thấy chiến dịch.")

        brand_rule_id = (req.brand_rule_id if req else 1) or 1
        num_posts = (req.num_posts if req and req.num_posts else 5)
        run_async = (req.run_async if req else False)
        ad_style = ((req.ad_style if req and req.ad_style else "auto_mix") or "auto_mix").strip().lower()

        rules = crud.get_all_brand_rules(conn)
        if rules and not any(r["id"] == brand_rule_id for r in rules):
            brand_rule_id = rules[0]["id"]

        # Tạo bản ghi ai_job để theo dõi tiến trình
        job_id = crud.create_ai_job(
            conn,
            agent="content_synthesizer",
            campaign_id=campaign_id,
            input_data={"brand_rule_id": brand_rule_id, "num_posts": num_posts}
        )

        def _execute_pipeline_task(j_id: int):
            t_conn = get_connection()
            try:
                llm = LLMClient()
                orch = AgentOrchestrator(llm, t_conn)
                res = orch.run_pipeline(campaign_id, brand_rule_id, num_posts=num_posts, ad_style=ad_style)
                crud.update_ai_job(
                    t_conn, j_id, "succeeded",
                    output={
                        "overall_score": res.get("overall_score", 95),
                        "overall_quality_score": res.get("overall_quality_score", 85),
                        "total_posts": res.get("total_posts", 0),
                        "summary": res.get("audit_report", {}).get("summary", ""),
                        "logs": res.get("logs", [])
                    }
                )
            except Exception as ex:
                crud.update_ai_job(t_conn, j_id, "failed", error=str(ex))
            finally:
                t_conn.close()

        if run_async and background_tasks:
            background_tasks.add_task(_execute_pipeline_task, job_id)
            return {
                "success": True,
                "job_id": job_id,
                "status": "processing",
                "campaign_id": campaign_id,
                "message": "Pipeline AI đã được khởi chạy trong nền. Truy vấn GET /api/ai-jobs để kiểm tra tiến độ."
            }

        # Chạy đồng bộ (đảm bảo tương thích ngược 100% với test suite hiện có)
        llm_client = LLMClient()
        orchestrator = AgentOrchestrator(llm_client, conn)
        result = orchestrator.run_pipeline(campaign_id, brand_rule_id, num_posts=num_posts, ad_style=ad_style)

        created_posts = crud.get_posts_by_campaign(conn, campaign_id)
        overall_score = result.get("overall_score", 95)
        insights = result.get("insights", {})

        crud.update_ai_job(
            conn, job_id, "succeeded",
            output={
                "overall_score": overall_score,
                "overall_quality_score": result.get("overall_quality_score", 85),
                "total_posts": len(created_posts),
                "logs": orchestrator.logs
            }
        )

        return {
            "success": True,
            "job_id": job_id,
            "campaign_id": campaign_id,
            "posts_count": len(created_posts),
            "overall_score": overall_score,
            "overall_quality_score": result.get("overall_quality_score", 85),
            "logs": orchestrator.logs,
            "insights": insights,
            "posts": created_posts,
            "audit_report": result.get("audit_report", {}),
            # v3: Lịch sử Reflection Loop từng bài (Vòng 1→3) để frontend hiển thị timeline
            "reflection_timeline": [
                {
                    "post_index": idx + 1,
                    "title": p.get("title", ""),
                    "channel": p.get("channel", ""),
                    "iterations": p.get("iteration_logs", []),
                }
                for idx, p in enumerate(result.get("posts", []))
            ],
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi thực thi Pipeline AI: {str(e)}")
    finally:
        conn.close()


# --- MARKET ANALYSIS PERSISTENCE ---

@app.get("/api/campaigns/{campaign_id}/market-analysis")
def get_campaign_market_analysis(campaign_id: int):
    """Lấy dữ liệu phân tích thị trường mới nhất của chiến dịch từ ai_jobs."""
    conn = get_connection()
    try:
        jobs = crud.get_all_ai_jobs(conn)
        camp_jobs = [j for j in jobs if j.get("campaign_id") == campaign_id and j.get("agent") == "market_intel"]
        
        swot_job = next((j for j in camp_jobs if (j.get("input_data") or {}).get("type") == "swot"), None)
        comp_job = next((j for j in camp_jobs if (j.get("input_data") or {}).get("type") == "competitor"), None)
        stp_job = next((j for j in camp_jobs if (j.get("input_data") or {}).get("type") == "stp"), None)

        return {
            "campaign_id": campaign_id,
            "swot": (swot_job.get("input_data") or {}).get("data") if swot_job else None,
            "swot_output": (swot_job.get("output") or {}).get("result") if swot_job else None,
            "competitors": (comp_job.get("input_data") or {}).get("data") if comp_job else None,
            "competitors_output": (comp_job.get("output") or {}).get("result") if comp_job else None,
            "stp": (stp_job.get("input_data") or {}).get("data") if stp_job else None,
            "stp_output": (stp_job.get("output") or {}).get("result") if stp_job else None
        }
    finally:
        conn.close()


@app.post("/api/campaigns/{campaign_id}/market-analysis")
def save_campaign_market_analysis(campaign_id: int, req: MarketAnalysisSaveRequest):
    """Lưu phân tích thị trường (SWOT, Competitor, STP) cho chiến dịch vào DB."""
    conn = get_connection()
    try:
        saved = []
        if req.swot:
            swot_out = analyze_swot(req.swot)
            jid = crud.create_ai_job(conn, agent="market_intel", campaign_id=campaign_id, input_data={"type": "swot", "data": req.swot})
            crud.update_ai_job(conn, job_id=jid, status="succeeded", output={"result": swot_out})
            saved.append("swot")
        if req.competitors:
            comp_out = analyze_competitors(req.competitors)
            jid = crud.create_ai_job(conn, agent="market_intel", campaign_id=campaign_id, input_data={"type": "competitor", "data": req.competitors})
            crud.update_ai_job(conn, job_id=jid, status="succeeded", output={"result": comp_out})
            saved.append("competitors")
        if req.stp or req.personas:
            stp_out = analyze_stp(req.stp or {}, req.personas or [])
            jid = crud.create_ai_job(conn, agent="market_intel", campaign_id=campaign_id, input_data={"type": "stp", "data": {"stp": req.stp, "personas": req.personas}})
            crud.update_ai_job(conn, job_id=jid, status="succeeded", output={"result": stp_out})
            saved.append("stp")

        return {"success": True, "saved_sections": saved, "campaign_id": campaign_id}
    finally:
        conn.close()


# ============================================================
# === PHASE 3A: STRUCTURED MARKET ANALYSIS (16 MỤC CÓ NGUỒN) ===
# ============================================================

class MarketReportDraftRequest(BaseModel):
    report_id: Optional[int] = None
    campaign_id: Optional[int] = None
    owner_id: Optional[str] = None
    title: Optional[str] = None
    input_payload: Dict[str, Any]


class MarketReportAnalyzeRequest(BaseModel):
    report_id: Optional[int] = None
    campaign_id: Optional[int] = None
    owner_id: Optional[str] = None
    title: Optional[str] = None
    input_payload: Dict[str, Any]
    enable_web_search: bool = True
    max_web_sources: int = 8
    search_queries: Optional[List[str]] = None


class CampaignStrategyDraftRequest(BaseModel):
    market_report_id: Optional[int] = None
    owner_id: Optional[str] = None
    builder_payload: Dict[str, Any]


class CampaignStrategyPlanRequest(BaseModel):
    market_report_id: Optional[int] = None
    owner_id: Optional[str] = None
    brand_rule_id: Optional[int] = 1
    builder_payload: Dict[str, Any]


class CampaignStrategyConfirmRequest(BaseModel):
    market_report_id: Optional[int] = None
    owner_id: Optional[str] = None
    confirmed_by: Optional[str] = "Marketing Lead"
    builder_payload: Optional[Dict[str, Any]] = None
    confirmed_plan: Dict[str, Any]


class CampaignBuilderCreateRequest(BaseModel):
    market_report_id: Optional[int] = None
    owner_id: Optional[str] = None
    is_draft: bool = True
    builder_payload: Dict[str, Any]


class SuggestContentMixRequest(BaseModel):
    objectives: List[str] = []


RESEARCH_DOCS_DIR = os.path.join(MEDIA_ROOT, "research_docs")
os.makedirs(RESEARCH_DOCS_DIR, exist_ok=True)


@app.get("/api/market-reports/providers")
def get_market_research_providers_endpoint():
    """Trạng thái các nguồn tra cứu web tự động (Gemini Search Grounding, Google News RSS, Wikipedia, Tavily)."""
    from services.research_collector import get_search_providers_status
    return get_search_providers_status()


@app.get("/api/market-reports")
def list_market_reports_endpoint(
    campaign_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(30),
):
    """Lấy danh sách báo cáo & bản nháp phân tích thị trường 360° (Phase 3A)."""
    conn = get_connection()
    try:
        return crud.list_market_reports(conn, campaign_id=campaign_id, status=status, limit=limit)
    finally:
        conn.close()


@app.get("/api/market-reports/{report_id}")
def get_market_report_endpoint(report_id: int):
    """Xem chi tiết một báo cáo hoặc bản nháp Market Analysis."""
    conn = get_connection()
    try:
        rep = crud.get_market_report(conn, report_id)
        if not rep:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy báo cáo thị trường #{report_id}.")
        return rep
    finally:
        conn.close()


@app.delete("/api/market-reports/{report_id}")
def delete_market_report_endpoint(report_id: int, request: Request):
    """Xóa một báo cáo hoặc bản nháp Market Analysis (yêu cầu quyền Admin / Marketing Lead)."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    conn = get_connection()
    try:
        ok = crud.delete_market_report(conn, report_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy báo cáo thị trường #{report_id}.")
        return {"success": True, "deleted_id": report_id}
    finally:
        conn.close()


@app.post("/api/market-reports/upload-doc")
async def upload_market_research_doc_endpoint(file: UploadFile = File(...)):
    """Upload và bóc tách nội dung tài liệu (PDF, Excel, CSV, DOCX, TXT, Ảnh) cho Phase 3A."""
    from services.research_collector import extract_uploaded_document

    orig_name = os.path.basename(file.filename or "document.txt")
    ext = os.path.splitext(orig_name)[1].lower()
    allowed_exts = {".pdf", ".xlsx", ".xlsm", ".csv", ".docx", ".txt", ".md", ".json", ".png", ".jpg", ".jpeg", ".webp"}
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail=f"Định dạng '{ext}' không được hỗ trợ. Cho phép: {', '.join(sorted(allowed_exts))}.",
        )
    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Dung lượng tài liệu vượt quá giới hạn 15MB.")

    safe_stem = re.sub(r"[^a-zA-Z0-9_-]", "_", os.path.splitext(orig_name)[0])[:48] or "doc"
    saved_name = f"mr_{int(time.time() * 1000) % 10000000}_{safe_stem}{ext}"
    dest_path = os.path.join(RESEARCH_DOCS_DIR, saved_name)
    with open(dest_path, "wb") as f:
        f.write(content)

    parsed = extract_uploaded_document(dest_path, original_name=orig_name)
    if not parsed.get("ok"):
        raise HTTPException(status_code=400, detail=parsed.get("error", "Không thể đọc nội dung tài liệu."))

    parsed["file_url"] = f"/media/research_docs/{saved_name}"
    parsed["filename"] = orig_name
    parsed["file_size_bytes"] = len(content)
    return {"success": True, "document": parsed}


@app.post("/api/market-reports/draft")
def save_market_report_draft_endpoint(req: MarketReportDraftRequest):
    """Lưu nháp form Market Analysis 6 bước vào DB (thoát ra quay lại không mất dữ liệu)."""
    conn = get_connection()
    try:
        inp = req.input_payload or {}
        biz = inp.get("business") or {}
        prod = inp.get("product") or {}
        title = (req.title or f"Nháp phân tích: {prod.get('name') or biz.get('name') or 'Thị trường mới'}").strip()[:250]
        rid = crud.create_or_update_market_report(
            conn,
            title=title,
            input_payload=inp,
            status="draft",
            campaign_id=req.campaign_id,
            owner_id=req.owner_id,
            business_name=biz.get("name"),
            industry=biz.get("industry"),
            product_name=prod.get("name"),
            report_id=req.report_id,
        )
        saved = crud.get_market_report(conn, rid)
        return {"success": True, "report_id": rid, "report_record": saved}
    finally:
        conn.close()


@app.post("/api/market-reports/analyze")
def analyze_market_report_v31_endpoint(req: MarketReportAnalyzeRequest):
    """
    Phase 3A: Thu thập dữ liệu có nguồn (tài liệu upload + URL tôn trọng robots.txt + tra cứu web tự động)
    và sinh Báo cáo 16 mục chuẩn có nhãn nguồn (`sourced_data`/`user_input`/`ai_insight`/`hypothesis`) & mức tin cậy.
    """
    from services.research_collector import collect_market_sources
    from agents.market_intelligence import run_structured_market_analysis

    conn = get_connection()
    try:
        inp = req.input_payload or {}
        biz = inp.get("business") or {}
        prod = inp.get("product") or {}
        title = (req.title or f"Báo cáo 360°: {prod.get('name') or biz.get('name') or 'Thị trường'}").strip()[:250]

        collected = collect_market_sources(
            input_payload=inp,
            enable_web_search=req.enable_web_search,
            max_web_sources=max(1, min(int(req.max_web_sources or 8), 15)),
            search_queries_override=req.search_queries,
        )
        llm_client = LLMClient() if os.getenv("TESTING") != "1" else None
        report = run_structured_market_analysis(inp, collected, llm_client=llm_client)

        rid = crud.create_or_update_market_report(
            conn,
            title=title,
            input_payload=inp,
            report=report,
            sources=collected.get("sources") or [],
            missing_data=report.get("missing_information") or [],
            status="completed",
            campaign_id=req.campaign_id,
            owner_id=req.owner_id,
            business_name=biz.get("name"),
            industry=biz.get("industry"),
            product_name=prod.get("name"),
            web_search_used=bool(collected.get("web_search_used")),
            report_id=req.report_id,
        )
        rec = crud.get_market_report(conn, rid)
        return {
            "success": True,
            "report_id": rid,
            "web_search_used": bool(collected.get("web_search_used")),
            "sources_count": len(collected.get("sources") or []),
            "provider_trace": collected.get("provider_trace") or [],
            "report_record": rec,
        }
    finally:
        conn.close()


# ============================================================
# === PHASE 3B: CAMPAIGN BUILDER (9 BƯỚC) & AI CAMPAIGN PLAN ===
# ============================================================

@app.get("/api/campaigns/builder/metadata")
def get_campaign_builder_metadata_endpoint():
    """Metadata chuẩn cho form Campaign Builder 9 bước."""
    from agents.campaign_planner import OBJECTIVE_OPTIONS, CONTENT_MIX_KEYS, CHANNEL_OPTIONS, suggest_content_mix_by_objectives
    return {
        "objectives": OBJECTIVE_OPTIONS,
        "channels": CHANNEL_OPTIONS,
        "content_mix_keys": [{"key": k, "label": lbl} for k, lbl in CONTENT_MIX_KEYS],
        "default_content_mix": suggest_content_mix_by_objectives(["Awareness"]),
    }


@app.post("/api/campaigns/builder/suggest-mix")
def suggest_campaign_content_mix_endpoint(req: SuggestContentMixRequest):
    """Đề xuất tỷ lệ Content Strategy (tổng = 100%) dựa theo mục tiêu đã chọn."""
    from agents.campaign_planner import suggest_content_mix_by_objectives
    mix = suggest_content_mix_by_objectives(req.objectives)
    return {"success": True, "mix_pct": mix, "total_pct": sum(mix.values())}


@app.post("/api/campaigns/builder/create")
def create_campaign_from_builder_endpoint(req: CampaignBuilderCreateRequest):
    """Tạo chiến dịch mới từ Campaign Builder 9 bước kèm kiểm tra tổng ngân sách % = 100% và lưu vào campaign_strategies."""
    from agents.campaign_planner import validate_campaign_builder_payload

    ok, errors, warnings = validate_campaign_builder_payload(req.builder_payload, is_draft=req.is_draft)
    if not ok:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "CAMPAIGN_VALIDATION_FAILED",
                "message": errors[0]["message"],
                "errors": errors,
                "warnings": warnings,
            },
        )

    conn = get_connection()
    try:
        bp = req.builder_payload or {}
        basic = bp.get("basic") or {}
        budget = bp.get("budget") or {}
        channels = bp.get("channels") or []
        aud = bp.get("audience") or {}
        personas = aud.get("selected_personas") or []

        name = (basic.get("name") or "Chiến dịch mới (Nháp)").strip()
        product_name = (basic.get("product_name") or name).strip()
        ch_str = ", ".join(c.get("channel") for c in channels if isinstance(c, dict) and c.get("channel")) or "Facebook, TikTok"
        total_amt = budget.get("total_amount")
        curr = budget.get("currency") or "VND"
        budget_str = f"{float(total_amt):,.0f} {curr}" if total_amt not in (None, "") else "Chưa nhập ngân sách"
        aud_str = (
            ", ".join(p.get("name", "") for p in personas if isinstance(p, dict) and p.get("name"))
            or aud.get("summary")
            or "Khách hàng mục tiêu"
        )
        start_d = (basic.get("start_date") or datetime.now().strftime("%Y-%m-%d"))[:10]
        end_d = (basic.get("end_date") or (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d"))[:10]
        status_val = basic.get("status") if basic.get("status") in ("Draft", "In-Progress", "Approved", "Completed") else "Draft"

        camp_id = crud.create_campaign(
            conn,
            name=name,
            product_name=product_name,
            target_audience=aud_str,
            budget=budget_str,
            channels=ch_str,
            start_date=start_d,
            end_date=end_d,
        )
        if status_val and status_val != "Draft":
            crud.update_campaign_status(conn, camp_id, status_val)
        strat_id = crud.save_campaign_strategy(
            conn,
            campaign_id=camp_id,
            builder_payload=bp,
            market_report_id=req.market_report_id,
            owner_id=req.owner_id,
            status="draft",
        )
        return {
            "success": True,
            "campaign_id": camp_id,
            "strategy_id": strat_id,
            "warnings": warnings,
            "strategy": crud.get_campaign_strategy_by_campaign(conn, camp_id),
        }
    finally:
        conn.close()


@app.get("/api/campaigns/{campaign_id}/strategy")
def get_campaign_strategy_endpoint(campaign_id: int):
    """Lấy bản nháp / kế hoạch AI / kế hoạch đã xác nhận của chiến dịch. Chiến dịch cũ không có strategy trả exists=false."""
    conn = get_connection()
    try:
        camp = crud.get_campaign_by_id(conn, campaign_id)
        if not camp:
            raise HTTPException(status_code=404, detail="Không tìm thấy chiến dịch.")
        strat = crud.get_campaign_strategy_by_campaign(conn, campaign_id)
        return {
            "exists": strat is not None,
            "campaign": camp,
            "strategy": strat,
        }
    finally:
        conn.close()


@app.post("/api/campaigns/{campaign_id}/strategy/draft")
def save_campaign_strategy_draft_endpoint(campaign_id: int, req: CampaignStrategyDraftRequest):
    """Lưu nháp form Campaign Builder 9 bước cho chiến dịch (chặn ngay nếu tổng % ngân sách/content sai 100%)."""
    from agents.campaign_planner import validate_campaign_builder_payload

    ok, errors, warnings = validate_campaign_builder_payload(req.builder_payload, is_draft=True)
    if not ok:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "CAMPAIGN_VALIDATION_FAILED",
                "message": errors[0]["message"],
                "errors": errors,
                "warnings": warnings,
            },
        )
    conn = get_connection()
    try:
        camp = crud.get_campaign_by_id(conn, campaign_id)
        if not camp:
            raise HTTPException(status_code=404, detail="Không tìm thấy chiến dịch.")
        sid = crud.save_campaign_strategy(
            conn,
            campaign_id=campaign_id,
            builder_payload=req.builder_payload,
            market_report_id=req.market_report_id,
            owner_id=req.owner_id,
            status="draft",
        )
        return {
            "success": True,
            "strategy_id": sid,
            "warnings": warnings,
            "strategy": crud.get_campaign_strategy_by_campaign(conn, campaign_id),
        }
    finally:
        conn.close()


@app.post("/api/campaigns/{campaign_id}/strategy/plan")
def generate_campaign_ai_plan_endpoint(campaign_id: int, req: CampaignStrategyPlanRequest):
    """
    Phase 3B: Kiểm tra hợp lệ đầy đủ Campaign Builder 9 bước + Quét Legal KB/Brand Auditor
    + Sinh AI Campaign Plan (mọi đề xuất có lý do, mọi dự báo gắn nhãn 'ước tính').
    """
    from agents.campaign_planner import validate_campaign_builder_payload, generate_ai_campaign_plan

    ok, errors, warnings = validate_campaign_builder_payload(req.builder_payload, is_draft=False)
    if not ok:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "CAMPAIGN_VALIDATION_FAILED",
                "message": errors[0]["message"],
                "errors": errors,
                "warnings": warnings,
            },
        )
    conn = get_connection()
    try:
        camp = crud.get_campaign_by_id(conn, campaign_id)
        if not camp:
            raise HTTPException(status_code=404, detail="Không tìm thấy chiến dịch.")

        market_rep_data = None
        if req.market_report_id:
            mr = crud.get_market_report(conn, req.market_report_id)
            if mr:
                market_rep_data = mr.get("report")

        brand_rule = crud.get_brand_rule_by_id(conn, req.brand_rule_id or 1)
        if not brand_rule:
            all_rules = crud.get_all_brand_rules(conn)
            brand_rule = all_rules[0] if all_rules else None

        llm_client = LLMClient() if os.getenv("TESTING") != "1" else None
        plan = generate_ai_campaign_plan(
            builder_payload=req.builder_payload,
            market_report=market_rep_data,
            brand_rule=brand_rule,
            llm_client=llm_client,
        )
        sid = crud.save_campaign_strategy(
            conn,
            campaign_id=campaign_id,
            builder_payload=req.builder_payload,
            market_report_id=req.market_report_id,
            owner_id=req.owner_id,
            status="ai_proposed",
            ai_plan=plan,
        )
        return {
            "success": True,
            "strategy_id": sid,
            "warnings": warnings,
            "ai_plan": plan,
            "strategy": crud.get_campaign_strategy_by_campaign(conn, campaign_id),
        }
    finally:
        conn.close()


@app.post("/api/campaigns/{campaign_id}/strategy/confirm")
def confirm_campaign_strategy_endpoint(campaign_id: int, req: CampaignStrategyConfirmRequest):
    """Người dùng xác nhận kế hoạch sau khi chỉnh sửa — làm đầu vào trực tiếp cho Orchestrator."""
    conn = get_connection()
    try:
        camp = crud.get_campaign_by_id(conn, campaign_id)
        if not camp:
            raise HTTPException(status_code=404, detail="Không tìm thấy chiến dịch.")
        existing = crud.get_campaign_strategy_by_campaign(conn, campaign_id)
        bp = req.builder_payload or (existing.get("builder_payload") if existing else {})
        mr_id = req.market_report_id or (existing.get("market_report_id") if existing else None)
        sid = crud.save_campaign_strategy(
            conn,
            campaign_id=campaign_id,
            builder_payload=bp,
            market_report_id=mr_id,
            owner_id=req.owner_id,
            status="confirmed",
            confirmed_plan=req.confirmed_plan,
            confirmed_by=req.confirmed_by or "Marketing Lead",
        )
        # Đồng bộ các dòng KOL/KOC người dùng nhập vào bảng campaign_partners (không tạo dữ liệu mẫu)
        kol_rows = (bp or {}).get("kol_partners") or []
        for k in kol_rows:
            if isinstance(k, dict) and (k.get("name") or "").strip():
                try:
                    crud.create_partner(
                        conn,
                        partner_type=str(k.get("type") or "koc").lower(),
                        name=str(k["name"]).strip(),
                        platform=str(k.get("platform") or ""),
                        follower_count=int(re.sub(r"[^0-9]", "", str(k.get("followers") or "0")) or 0),
                        contact_email=str(k.get("contact_email") or ""),
                        fee_per_post=float(re.sub(r"[^0-9.]", "", str(k.get("cost") or "0")) or 0),
                    )
                except Exception:
                    pass
        return {
            "success": True,
            "strategy_id": sid,
            "status": "confirmed",
            "message": "Đã xác nhận kế hoạch chiến dịch. Có thể khởi chạy AI Orchestrator tạo nội dung ngay.",
            "strategy": crud.get_campaign_strategy_by_campaign(conn, campaign_id),
        }
    finally:
        conn.close()


# --- CONFIG & SYSTEM ADMIN ---

def _require_admin_if_role_supplied(request: Request):
    """Alias tương thích ngược gọi _require_roles nghiêm ngặt cho vai trò Admin."""
    return _require_roles(request, {"admin", "system admin"})


def _mask_secret(val: str) -> str:
    val = (val or "").strip()
    if not val:
        return ""
    if len(val) > 10:
        return f"{val[:4]}...{val[-4:]}"
    return "***"


def _resolve_env_file_path() -> str:
    """Xác định tệp .env ghi cấu hình (ưu tiên AURAAI_DATA_DIR khi chạy bản Desktop đóng gói)."""
    data_dir = (os.getenv("AURAAI_DATA_DIR") or "").strip()
    if data_dir:
        os.makedirs(data_dir, exist_ok=True)
        return os.path.join(data_dir, ".env")
    return os.path.join(os.path.dirname(__file__), ".env")


def _upsert_env_vars(updates: Dict[str, str]) -> None:
    """Cập nhật biến môi trường an toàn vào tệp .env (chỉ ghi đĩa khi không ở chế độ TESTING=1)."""
    if not updates:
        return
    for k, v in updates.items():
        os.environ[k] = v
    if os.getenv("TESTING") == "1":
        return
    env_path = _resolve_env_file_path()
    try:
        import re
        content = ""
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                content = f.read()
        for k, v in updates.items():
            clean_v = str(v).replace("\r", "").replace("\n", "")
            pattern = rf"^{re.escape(k)}=.*$"
            if re.search(pattern, content, flags=re.MULTILINE):
                content = re.sub(pattern, lambda _m, _k=k, _v=clean_v: f"{_k}={_v}", content, flags=re.MULTILINE)
            else:
                sep = "" if (not content or content.endswith("\n")) else "\n"
                content += f"{sep}{k}={clean_v}\n"
        with open(env_path, "w", encoding="utf-8") as f:
            f.write(content)
    except Exception as exc:
        logger.warning(f"Không thể ghi cấu hình vào {env_path}: {exc}")


@app.get("/api/config/api-keys")
def get_api_keys_config(request: Request):
    """Lấy trạng thái cấu hình khóa API từ biến môi trường backend (luôn che bảo mật, không lộ raw key)."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    key = os.getenv("GEMINI_API_KEY", "").strip()
    cf_acc = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cf_tok = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    fb_id = os.getenv("FB_PAGE_ID", "").strip()
    fb_tok = os.getenv("FB_PAGE_ACCESS_TOKEN", "").strip()
    yt_sec = os.getenv("YT_CLIENT_SECRETS_FILE", "credentials/youtube_client_secrets.json")
    yt_tok = os.getenv("YT_TOKEN_FILE", "credentials/youtube_token.json")
    wp_url = os.getenv("WP_SITE_URL", "").strip()
    wp_user = os.getenv("WP_USERNAME", "").strip()
    wp_pass = os.getenv("WP_APP_PASSWORD", "").strip()
    wh_url = os.getenv("WEBHOOK_PUBLISH_URL", "").strip()
    return {
        "gemini_api_key_configured": bool(key and not key.startswith("your_")),
        "gemini_api_key_masked": _mask_secret(key),
        "llm_model": os.getenv("GEMINI_MODEL") or os.getenv("LLM_MODEL", "gemini-3-flash-preview"),
        "cloudflare_configured": bool(cf_acc and cf_tok),
        "cloudflare_masked": _mask_secret(cf_tok),
        "openai_configured": bool(os.getenv("OPENAI_API_KEY", "").strip()),
        "fb_configured": bool(fb_id and fb_tok and not fb_tok.startswith("[") and not fb_tok.startswith("your_")),
        "fb_page_id_masked": _mask_secret(fb_id),
        "yt_configured": bool(os.path.exists(yt_tok) or os.path.exists(yt_sec)),
        "wp_configured": bool(wp_url and wp_user and wp_pass),
        "wp_site_url": wp_url,
        "webhook_configured": bool(wh_url.startswith(("http://", "https://"))),
        "max_daily_image_jobs": int(os.getenv("MAX_DAILY_IMAGE_JOBS", "100")),
        "max_daily_video_jobs": int(os.getenv("MAX_DAILY_VIDEO_JOBS", "50")),
    }


@app.post("/api/config/api-keys")
def save_api_keys_config(req: ApiKeysConfigRequest, request: Request):
    """Lưu và áp dụng cấu hình khóa API an toàn (chặn mock/placeholder ghi đè .env)."""
    _require_admin_if_role_supplied(request)
    if req.gemini_api_key and req.gemini_api_key.strip():
        val = req.gemini_api_key.strip()
        if any(tok in val for tok in ("_MOCK_", "long_lived_token", "your_gemini")):
            raise HTTPException(status_code=400, detail="Không chấp nhận khóa API giả/mẫu.")
        if "_TEST_" in val:
            os.environ["GEMINI_API_KEY"] = val
        else:
            _upsert_env_vars({"GEMINI_API_KEY": val})
    return {"success": True, "message": "Đã lưu cấu hình API Keys thành công."}


# ============================================================
# === v3.3: KÊNH XUẤT BẢN WEB & FANPAGE + PUBLIC WEB PORTAL ===
# ============================================================

class ChannelConfigRequest(BaseModel):
    fb_page_id: Optional[str] = None
    fb_page_access_token: Optional[str] = None
    wp_site_url: Optional[str] = None
    wp_username: Optional[str] = None
    wp_app_password: Optional[str] = None
    webhook_publish_url: Optional[str] = None
    webhook_secret: Optional[str] = None
    public_web_base_url: Optional[str] = None
    ig_user_id: Optional[str] = None
    public_media_base_url: Optional[str] = None


class ChannelTestRequest(BaseModel):
    channel: str
    overrides: Optional[Dict[str, Any]] = None


@app.get("/api/channels/status")
def get_channels_status():
    """Trả về trạng thái thực tế của tất cả kênh xuất bản Web & Fanpage."""
    from services.publishers.facebook_publisher import is_facebook_configured
    from services.publishers.youtube_publisher import is_youtube_configured
    from services.publishers.website_publisher import is_wordpress_configured, is_webhook_configured

    fb_ok = is_facebook_configured()
    yt_ok = is_youtube_configured()
    wp_ok = is_wordpress_configured()
    wh_ok = is_webhook_configured()
    ig_ok = bool(os.getenv("IG_USER_ID", "").strip() and fb_ok and os.getenv("PUBLIC_MEDIA_BASE_URL", "").strip().startswith("https://"))
    tt_ok = bool(os.getenv("TIKTOK_ACCESS_TOKEN", "").strip())

    return {
        "channels": [
            {
                "id": "facebook_page",
                "name": "Facebook Fanpage & Reels",
                "configured": fb_ok,
                "mode": "live" if fb_ok else "simulated",
                "target_masked": _mask_secret(os.getenv("FB_PAGE_ID", "")),
                "note": "Đăng bài ảnh/text và Reels trực tiếp qua Meta Graph API v20.0." if fb_ok else "Chưa nhập FB_PAGE_ID & FB_PAGE_ACCESS_TOKEN.",
            },
            {
                "id": "youtube_shorts",
                "name": "YouTube Shorts",
                "configured": yt_ok,
                "mode": "live" if yt_ok else "simulated",
                "note": "Đã sẵn sàng OAuth2 YouTube Data API v3." if yt_ok else "Chưa chạy scripts/auth_youtube.py để cấp token OAuth2.",
            },
            {
                "id": "wordpress",
                "name": "Website WordPress (REST API)",
                "configured": wp_ok,
                "mode": "live" if wp_ok else "unconfigured",
                "target_masked": os.getenv("WP_SITE_URL", "").strip(),
                "note": f"Sẵn sàng đăng bài + ảnh đại diện lên {os.getenv('WP_SITE_URL', '').strip()}." if wp_ok else "Nhập WP_SITE_URL, WP_USERNAME và Application Password để đăng lên Website.",
            },
            {
                "id": "webhook",
                "name": "Custom Website / CMS Webhook",
                "configured": wh_ok,
                "mode": "live" if wh_ok else "unconfigured",
                "target_masked": _mask_secret(os.getenv("WEBHOOK_PUBLISH_URL", "")),
                "note": "Gửi JSON ký HMAC-SHA256 tới Website riêng / n8n / Make / Zapier." if wh_ok else "Nhập WEBHOOK_PUBLISH_URL để tích hợp mọi CMS (Next.js, Shopify, Haravan, Sapo...).",
            },
            {
                "id": "aura_web",
                "name": "AuraAI Public Web Portal",
                "configured": True,
                "mode": "live",
                "target_masked": "/public/blog",
                "note": "Cổng trang Web bài viết công khai tích hợp sẵn tại /public/blog và /public/posts/{id}.",
            },
            {
                "id": "instagram",
                "name": "Instagram Business",
                "configured": ig_ok,
                "mode": "live" if ig_ok else "unconfigured",
                "note": "Sẵn sàng Meta Instagram Graph API." if ig_ok else "Cần IG_USER_ID, FB_PAGE_ACCESS_TOKEN và PUBLIC_MEDIA_BASE_URL (HTTPS).",
            },
            {
                "id": "tiktok",
                "name": "TikTok Video",
                "configured": tt_ok,
                "mode": "configured" if tt_ok else "unconfigured",
                "note": "Yêu cầu TikTok Content Posting API OAuth token." if not tt_ok else "Đã có TIKTOK_ACCESS_TOKEN (cần App Review cho Direct Post).",
            },
        ]
    }


@app.post("/api/channels/config")
def save_channels_config(req: ChannelConfigRequest, request: Request):
    """Lưu cấu hình kết nối thật cho Fanpage Facebook, WordPress và Custom Website Webhook (Admin)."""
    _require_roles(request, {"admin", "system admin"})
    from services.research_collector import is_safe_public_url

    mapping = {
        "FB_PAGE_ID": req.fb_page_id,
        "FB_PAGE_ACCESS_TOKEN": req.fb_page_access_token,
        "WP_SITE_URL": req.wp_site_url,
        "WP_USERNAME": req.wp_username,
        "WP_APP_PASSWORD": req.wp_app_password,
        "WEBHOOK_PUBLISH_URL": req.webhook_publish_url,
        "WEBHOOK_SECRET": req.webhook_secret,
        "PUBLIC_WEB_BASE_URL": req.public_web_base_url,
        "IG_USER_ID": req.ig_user_id,
        "PUBLIC_MEDIA_BASE_URL": req.public_media_base_url,
    }
    updates: Dict[str, str] = {}
    for env_key, raw_val in mapping.items():
        if raw_val is None:
            continue
        val = str(raw_val).strip()
        if not val:
            continue
        if any(bad in val for bad in ("_MOCK_", "long_lived_token", "your_page", "your_token")):
            raise HTTPException(status_code=400, detail=f"Không chấp nhận giá trị giả/mẫu cho {env_key}.")
        if env_key in ("WP_SITE_URL", "WEBHOOK_PUBLISH_URL") and os.getenv("ALLOW_LOCAL_WEBHOOK") != "1" and os.getenv("TESTING") != "1":
            safe, reason = is_safe_public_url(val)
            if not safe:
                raise HTTPException(status_code=400, detail=f"{env_key} không hợp lệ hoặc bị chặn SSRF: {reason}")
        updates[env_key] = val

    if not updates:
        return {"success": True, "updated_keys": [], "message": "Không có trường mới nào cần cập nhật."}

    _upsert_env_vars(updates)
    return {
        "success": True,
        "updated_keys": list(updates.keys()),
        "message": f"Đã lưu cấu hình cho {len(updates)} thông số kênh xuất bản.",
    }


@app.post("/api/channels/test")
def test_channel_connection_endpoint(req: ChannelTestRequest, request: Request):
    """Kiểm tra kết nối trực tiếp tới Facebook Page / YouTube / WordPress / Webhook / AuraAI Web."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    from services.publishers.facebook_publisher import test_facebook_connection
    from services.publishers.youtube_publisher import test_youtube_connection
    from services.publishers.website_publisher import test_wordpress_connection, test_webhook_connection

    ch = (req.channel or "").strip().lower()
    ov = req.overrides or {}
    if ch in ("facebook", "facebook_page", "facebook_reels", "fanpage"):
        return test_facebook_connection(
            page_id=ov.get("fb_page_id"),
            access_token=ov.get("fb_page_access_token"),
        )
    if ch in ("youtube", "youtube_shorts"):
        return test_youtube_connection()
    if ch in ("wordpress", "wp"):
        return test_wordpress_connection(overrides=ov)
    if ch in ("webhook", "custom_web", "cms"):
        return test_webhook_connection(overrides=ov)
    if ch in ("aura_web", "web_portal", "portal"):
        return {
            "ok": True,
            "channel": "aura_web",
            "target_name": "/public/blog",
            "message": "AuraAI Public Web Portal đang hoạt động trực tuyến tại /public/blog và /public/posts/{id}.",
        }
    raise HTTPException(status_code=400, detail=f"Kênh kiểm tra '{req.channel}' không được hỗ trợ.")


@app.get("/public/blog", response_class=HTMLResponse)
def public_web_blog_index():
    """Trang Web công khai liệt kê các bài viết chiến dịch đã duyệt / xuất bản."""
    from services.publishers.website_publisher import render_public_blog_html

    conn = get_connection()
    try:
        all_posts = crud.get_all_posts(conn)
        visible = [
            p for p in all_posts
            if str(p.get("status") or "").strip().lower() in ("published", "approved")
        ]
        visible.sort(key=lambda x: int(x.get("id") or 0), reverse=True)
        return HTMLResponse(content=render_public_blog_html(visible[:60]))
    finally:
        conn.close()


@app.get("/public/posts/{post_id}", response_class=HTMLResponse)
def public_web_post_detail(post_id: int):
    """Trang bài viết HTML chuẩn SEO/OpenGraph cho từng bài đã duyệt/xuất bản (chặn Draft/Pending)."""
    from services.publishers.website_publisher import render_public_post_html

    conn = get_connection()
    try:
        post = crud.get_post_by_id(conn, post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài viết công khai.")
        status_lower = str(post.get("status") or "").strip().lower()
        if status_lower not in ("published", "approved"):
            raise HTTPException(status_code=404, detail="Bài viết chưa được phê duyệt để hiển thị công khai.")

        camp_name = ""
        if post.get("campaign_id"):
            camp = crud.get_campaign_by_id(conn, int(post["campaign_id"]))
            if camp:
                camp_name = camp.get("name") or ""

        video_url = ""
        try:
            vjobs = crud.list_video_jobs(conn, post_id=post_id, limit=1)
            if vjobs and vjobs[0].get("video_url"):
                video_url = str(vjobs[0]["video_url"])
        except Exception:
            pass

        return HTMLResponse(content=render_public_post_html(post, campaign_name=camp_name, video_url=video_url))
    finally:
        conn.close()


class DatabaseConfigRequest(BaseModel):
    pg_host: Optional[str] = "localhost"
    pg_port: Optional[int] = 5432
    pg_db: Optional[str] = "marketing_ai"
    pg_user: Optional[str] = "postgres"
    pg_password: Optional[str] = None
    database_url: Optional[str] = None
    force_sqlite: Optional[bool] = False


@app.get("/api/config/database")
def get_database_config_endpoint(request: Request):
    """Lấy trạng thái & thông số kết nối cơ sở dữ liệu hiện tại (không lộ mật khẩu)."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    conn = get_connection()
    try:
        db_type = get_db_type(conn)
    finally:
        conn.close()
    diag = get_database_diagnostics()
    return {
        "db_type": db_type,
        "is_postgres": db_type == "postgres",
        "engine": "PostgreSQL 16" if db_type == "postgres" else "SQLite 3 Fallback",
        **diag,
    }


@app.post("/api/config/database/test")
def test_database_config_endpoint(req: DatabaseConfigRequest, request: Request):
    """Kiểm tra thử kết nối PostgreSQL trước khi lưu cấu hình."""
    _require_roles(request, {"admin", "system admin", "marketing lead"})
    return test_postgres_connection(
        host=req.pg_host,
        port=req.pg_port,
        dbname=req.pg_db,
        user=req.pg_user,
        password=req.pg_password,
        database_url=req.database_url,
    )


@app.post("/api/config/database")
def save_database_config_endpoint(req: DatabaseConfigRequest, request: Request):
    """Lưu cấu hình kết nối PostgreSQL / SQLite vào .env và kết nối lại ngay không cần khởi động lại app."""
    _require_roles(request, {"admin", "system admin"})
    from urllib.parse import quote_plus
    from database.models import init_database

    updates: Dict[str, str] = {}
    if req.force_sqlite:
        updates["AURAAI_FORCE_SQLITE"] = "1"
    else:
        updates["AURAAI_FORCE_SQLITE"] = "0"
        host = (req.pg_host or "localhost").strip()
        port = int(req.pg_port or 5432)
        dbname = (req.pg_db or "marketing_ai").strip()
        user = (req.pg_user or "postgres").strip()
        pwd = req.pg_password if (req.pg_password is not None and req.pg_password != "") else os.getenv("POSTGRES_PASSWORD", "")

        # Kiểm tra kết nối trước khi ghi đè để tránh lưu thông số sai
        probe = test_postgres_connection(
            host=host,
            port=port,
            dbname=dbname,
            user=user,
            password=pwd,
            database_url=(req.database_url or "").strip() or None,
        )
        if not probe.get("ok"):
            raise HTTPException(
                status_code=400,
                detail={"code": "DB_CONNECTION_FAILED", "message": probe.get("message") or "Không kết nối được PostgreSQL."},
            )

        updates["POSTGRES_HOST"] = host
        updates["POSTGRES_PORT"] = str(port)
        updates["POSTGRES_DB"] = dbname
        updates["POSTGRES_USER"] = user
        if pwd:
            updates["POSTGRES_PASSWORD"] = pwd
        if (req.database_url or "").strip():
            updates["DATABASE_URL"] = req.database_url.strip()
        else:
            updates["DATABASE_URL"] = f"postgresql://{quote_plus(user)}:{quote_plus(pwd)}@{host}:{port}/{dbname}"

    _upsert_env_vars(updates)
    result = reconnect_database()
    try:
        init_database()
    except Exception as exc:
        logger.warning(f"init_database after reconnect warning: {exc}")

    return {
        "success": True,
        "message": (
            f"Đã kết nối thành công tới PostgreSQL ({updates.get('POSTGRES_DB')})!"
            if result.get("is_postgres")
            else "Đã chuyển sang chế độ SQLite cục bộ."
        ),
        **result,
    }


@app.post("/api/admin/clear-cache")
def clear_system_cache(request: Request):
    """Dọn dẹp thực sự tệp tạm trong media/temp và reset trạng thái cooldown model LLM (Admin)."""
    _require_roles(request, {"admin", "system admin"})
    import utils.llm_client as llm_mod

    cleared_cooldowns = len(llm_mod._DEGRADED_MODELS)
    llm_mod._DEGRADED_MODELS.clear()

    temp_dir = os.path.join(os.path.abspath(os.getenv("MEDIA_DIR", "media")), "temp")
    deleted_files = 0
    freed_bytes = 0
    if os.path.isdir(temp_dir):
        for fn in os.listdir(temp_dir):
            fp = os.path.join(temp_dir, fn)
            if os.path.isfile(fp):
                try:
                    sz = os.path.getsize(fp)
                    os.remove(fp)
                    deleted_files += 1
                    freed_bytes += sz
                except OSError:
                    pass

    return {
        "success": True,
        "deleted_temp_files": deleted_files,
        "freed_bytes": freed_bytes,
        "cleared_model_cooldowns": cleared_cooldowns,
        "message": f"Đã xóa {deleted_files} tệp tạm ({round(freed_bytes / 1024, 1)} KB) và đặt lại {cleared_cooldowns} cooldown model LLM.",
    }




# ============================================================
# === v3.3: DESKTOP / SINGLE-PORT SPA STATIC SERVING ===
# ============================================================

def _resolve_frontend_dist_dir() -> Optional[str]:
    """Tìm thư mục frontend/dist (hỗ trợ cả chạy dev và đóng gói PyInstaller .exe)."""
    candidates = []
    env_dist = (os.getenv("AURAAI_FRONTEND_DIST") or "").strip()
    if env_dist:
        candidates.append(env_dist)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "frontend", "dist"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend", "dist"))
    for c in candidates:
        if c and os.path.isfile(os.path.join(c, "index.html")):
            return os.path.abspath(c)
    return None


def _is_spa_serving_enabled() -> bool:
    """Bật phục vụ giao diện React build sẵn trong cùng 1 cổng (Desktop / Production single-port)."""
    return os.getenv("AURAAI_SERVE_FRONTEND", "").strip() == "1" or bool(getattr(sys, "frozen", False))


@app.get("/")
def serve_root_or_spa():
    """Phục vụ ứng dụng React SPA khi chạy chế độ Desktop / Single-Port; trả metadata JSON ở chế độ API thuần."""
    if _is_spa_serving_enabled():
        dist_dir = _resolve_frontend_dist_dir()
        if dist_dir:
            return FileResponse(os.path.join(dist_dir, "index.html"))
    return {
        "service": "AuraAI Marketing Engine API",
        "version": "3.3.0",
        "docs": "/docs",
        "public_blog": "/public/blog",
    }


@app.get("/{spa_path:path}")
def serve_spa_assets_and_fallback(spa_path: str):
    """Phục vụ file tĩnh trong frontend/dist và fallback SPA cho React Router khi bật AURAAI_SERVE_FRONTEND=1."""
    clean = (spa_path or "").replace("\\", "/").lstrip("/")
    if not _is_spa_serving_enabled() or clean in ("api", "media", "public") or clean.startswith(("api/", "media/", "public/")):
        raise HTTPException(status_code=404, detail="Not Found")

    # Chặn tuyệt đối các tệp ẩn (.env, .git, .jwt_secret...) và path traversal
    if clean and any(part in ("..", ".") or part.startswith(".") for part in clean.split("/")):
        raise HTTPException(status_code=404, detail="Not Found")

    dist_dir = _resolve_frontend_dist_dir()
    if not dist_dir:
        raise HTTPException(status_code=404, detail="Chưa tìm thấy frontend/dist. Hãy chạy npm run build.")

    if clean:
        candidate = os.path.abspath(os.path.join(dist_dir, clean))
        try:
            if os.path.commonpath([dist_dir, candidate]) == dist_dir and os.path.isfile(candidate):
                cache_hdr = "public, max-age=31536000, immutable" if clean.startswith("assets/") else "no-cache"
                return FileResponse(candidate, headers={"Cache-Control": cache_hdr})
        except ValueError:
            pass

    return FileResponse(os.path.join(dist_dir, "index.html"), headers={"Cache-Control": "no-cache"})


if __name__ == "__main__":
    import uvicorn
    print("Starting Aura Marketing AI API Server on port 8000...")
    uvicorn.run("api_server:app", host="0.0.0.0", port=8000, reload=True)

