"""
services/video/short_video_producer.py — Động cơ sản xuất Video Ngắn đa cảnh (AuraAI v3.1 Phase 2A).

Nâng cấp toàn diện từ v3.0 (chữ tĩnh trên nền màu) lên quy trình sản xuất video thương mại thật:
1. Scene Manager: kịch bản 3–10 cảnh theo thời lượng (15/30/45/60/90s) và template đa ngành;
   mỗi cảnh có nội dung, lời thoại, `visual_prompt` độc lập, góc quay, chuyển động camera, chữ hiển thị, phụ đề, chuyển cảnh.
2. Không dựng video chỉ chữ trên nền màu khi ở chế độ dựng chuẩn (`require_real_media=True`);
   báo rõ cảnh thiếu hình để chọn từ Media Library, upload hoặc sinh bằng Phase 1 AI Image Generator.
3. Dựng bằng FFmpeg: ảnh thật + chuyển động Ken Burns (zoompan mượt) hoặc clip video upload/AI,
   chuyển cảnh `xfade`, burn phụ đề tiếng Việt TrueType trong vùng an toàn TikTok/Reels, logo, CTA cuối,
   mix voice-over (TTS đa adapter) + nhạc nền (BGM volume), xuất MP4 H.264 + AAC (9:16, 1:1, 4:5) và file `.srt` riêng.
4. Hỗ trợ render cache từng cảnh độc lập để **render lại riêng 1 cảnh** không làm hỏng các cảnh khác.
5. Giữ tương thích ngược 100% với hàm v3 `produce_short_video(post_id, script_scenes, base_text)`.
"""

import os
import re
import time
import math
import json
import shutil
import hashlib
import logging
import subprocess
from typing import List, Dict, Any, Optional, Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
import imageio_ffmpeg

from services.video.tts_provider import tts_manager, VOICE_CATALOG

logger = logging.getLogger("ShortVideoProducer")

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

_DEFAULT_MEDIA_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "media")
MEDIA_ROOT = os.path.abspath(os.getenv("MEDIA_DIR") or _DEFAULT_MEDIA_ROOT)
GENERATED_VIDEOS_DIR = os.path.join(MEDIA_ROOT, "generated_videos")
PROJECTS_DIR = os.path.join(GENERATED_VIDEOS_DIR, "projects")
BGM_DIR = os.path.join(MEDIA_ROOT, "bgm")
TEMP_DIR = os.path.join(MEDIA_ROOT, "temp")

for _d in (GENERATED_VIDEOS_DIR, PROJECTS_DIR, BGM_DIR, TEMP_DIR):
    os.makedirs(_d, exist_ok=True)


# ===================================================================
# DANH MỤC TỶ LỆ, TEMPLATE ĐA NGÀNH, CHUYỂN ĐỘNG & CHUYỂN CẢNH
# ===================================================================

VIDEO_ASPECT_RATIOS: Dict[str, Tuple[int, int]] = {
    "9:16": (1080, 1920),  # TikTok / Reels / YouTube Shorts (mặc định)
    "1:1":  (1080, 1080),  # Facebook / Instagram Feed
    "4:5":  (1080, 1350),  # Instagram Portrait
}

DURATION_PRESETS: List[int] = [15, 30, 45, 60, 90]

CAMERA_MOTIONS: List[Dict[str, str]] = [
    {"id": "zoom_in",   "name": "Phóng cận mượt (Ken Burns Zoom In)"},
    {"id": "zoom_out",  "name": "Thu rộng toàn cảnh (Ken Burns Zoom Out)"},
    {"id": "pan_left",  "name": "Lia máy sang trái (Pan Left)"},
    {"id": "pan_right", "name": "Lia máy sang phải (Pan Right)"},
    {"id": "zoom_pan",  "name": "Zoom nhẹ kết hợp lia chéo (Cinematic)"},
]

TRANSITIONS: List[Dict[str, str]] = [
    {"id": "fade",      "name": "Mờ chuyển mượt (Fade)", "ffmpeg": "fade"},
    {"id": "dissolve",  "name": "Hòa tan điện ảnh (Dissolve)", "ffmpeg": "dissolve"},
    {"id": "wipeleft",  "name": "Quét ngang trái (Wipe Left)", "ffmpeg": "wipeleft"},
    {"id": "slideleft", "name": "Trượt cảnh nhanh (Slide Left)", "ffmpeg": "slideleft"},
    {"id": "none",      "name": "Cắt dứt khoát (Hard Cut)", "ffmpeg": "none"},
]

VIDEO_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "tiktok_viral",
        "name": "TikTok Viral (Hook 1–3s, cắt nhanh)",
        "group": "TikTok / Reels",
        "industries": ["all"],
        "default_duration": 30,
        "recommended_scenes": 6,
        "default_transition": "slideleft",
        "pacing_hint": "fast hook in first 2-3 seconds, punchy quick cuts, scroll-stopping visual energy",
    },
    {
        "id": "product_ad",
        "name": "Product Ad Thương Mại (Chuẩn chuyển đổi)",
        "group": "Quảng cáo sản phẩm",
        "industries": ["all"],
        "default_duration": 30,
        "recommended_scenes": 6,
        "default_transition": "fade",
        "pacing_hint": "Hero Hook -> Pain Point -> Product Showcase -> Key Benefit -> Proof -> Strong CTA",
    },
    {
        "id": "ugc_review",
        "name": "UGC Review / Unboxing / Hướng dẫn",
        "group": "UGC & Trải nghiệm",
        "industries": ["all"],
        "default_duration": 30,
        "recommended_scenes": 6,
        "default_transition": "fade",
        "pacing_hint": "authentic creator storytelling, unboxing close-ups, practical usage demonstration",
    },
    {
        "id": "cinematic_commercial",
        "name": "Cinematic Commercial Cao cấp",
        "group": "Thương hiệu & Điện ảnh",
        "industries": ["all"],
        "default_duration": 30,
        "recommended_scenes": 5,
        "default_transition": "dissolve",
        "pacing_hint": "slow luxurious pacing, dramatic studio lighting, refined brand storytelling",
    },
    {
        "id": "skincare_routine",
        "name": "Skincare Routine 4–6 bước (Mỹ phẩm)",
        "group": "Preset Mỹ phẩm",
        "industries": ["cosmetics"],
        "default_duration": 30,
        "recommended_scenes": 6,
        "default_transition": "dissolve",
        "pacing_hint": "morning skincare routine, gentle texture close-up, hydration ritual, dermatological safety",
    },
    {
        "id": "tech_unboxing",
        "name": "Tech Showcase & Điểm nhấn Tính năng (Điện tử)",
        "group": "Preset Điện tử",
        "industries": ["electronics"],
        "default_duration": 30,
        "recommended_scenes": 6,
        "default_transition": "wipeleft",
        "pacing_hint": "sleek dark metallic reveal, key hardware highlights, daily workflow benefit",
    },
    {
        "id": "fnb_appetizing",
        "name": "F&B Menu & Cảm giác Tươi ngon (Ẩm thực)",
        "group": "Preset Ẩm thực",
        "industries": ["fnb"],
        "default_duration": 15,
        "recommended_scenes": 4,
        "default_transition": "fade",
        "pacing_hint": "appetizing macro food shots, fresh ingredients, cozy atmosphere, quick offer CTA",
    },
]


def get_ffmpeg_binary() -> str:
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def get_video_dimensions(aspect_ratio: str = "9:16") -> Tuple[int, int]:
    return VIDEO_ASPECT_RATIOS.get(aspect_ratio, (1080, 1920))


def get_subtitle_safe_zone(width: int, height: int, aspect_ratio: str = "9:16") -> Dict[str, int]:
    """
    Tính toán vùng an toàn phụ đề (Phase 2A.4):
    - Với 9:16 (TikTok / Reels / Shorts): chừa lề dưới >= 18% (tránh caption/thanh tiến trình)
      và lề phải >= 15% (tránh cụm nút Like/Comment/Share/Avatar bên phải).
    - Với 1:1 và 4:5: chừa lề dưới gọn gàng ~10-12%, cân giữa.
    """
    if aspect_ratio == "9:16" or height > width * 1.4:
        left = int(width * 0.06)          # ~65px
        right = int(width * 0.84)         # chừa 16% lề phải (~173px) cho icon TikTok/Reels
        top = int(height * 0.62)          # bắt đầu khu vực phụ đề
        bottom = int(height * 0.81)       # chừa 19% lề dưới (~365px) cho caption/nav bar
        return {
            "left": left,
            "right": right,
            "top": top,
            "bottom": bottom,
            "max_width": right - left,
            "margin_right_px": width - right,
            "margin_bottom_px": height - bottom,
            "font_size": max(40, int(width * 0.041)),  # ~44px rõ nét trên điện thoại
        }
    else:
        left = int(width * 0.07)
        right = int(width * 0.93)
        top = int(height * 0.74)
        bottom = int(height * 0.91)
        return {
            "left": left,
            "right": right,
            "top": top,
            "bottom": bottom,
            "max_width": right - left,
            "margin_right_px": width - right,
            "margin_bottom_px": height - bottom,
            "font_size": max(34, int(width * 0.036)),
        }


def _load_video_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


# ===================================================================
# BƯỚC 1: SCENE MANAGER & AI SCRIPT GENERATOR (3–10 CẢNH)
# ===================================================================

def _scene_count_for_duration(target_duration_sec: int, requested_scenes: Optional[int] = None) -> int:
    if requested_scenes is not None:
        return max(3, min(10, int(requested_scenes)))
    d = int(target_duration_sec or 30)
    if d <= 15:
        return 4
    if d <= 30:
        return 6
    if d <= 45:
        return 7
    if d <= 60:
        return 8
    return 10


def generate_video_script(
    post_title: str,
    post_content: str,
    product_name: str = "",
    channel: str = "TikTok",
    target_duration_sec: int = 15,
    template_id: str = "product_ad",
    industry: str = "general",
    scene_count: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Sinh kịch bản phân cảnh 3–10 cảnh (giữ preset 4 cảnh Hook → Vấn đề → Giải pháp → CTA cho 15s mặc định v3).
    Mỗi cảnh có đầy đủ trường Phase 2A.1:
    stage_label, visual_text, subtitle_text, voiceover_text, visual_prompt (mô tả hình ảnh độc lập),
    camera_angle, camera_motion, duration_sec, transition, sound_note.
    """
    n_scenes = _scene_count_for_duration(target_duration_sec, scene_count)
    tmpl = next((t for t in VIDEO_TEMPLATES if t["id"] == template_id), VIDEO_TEMPLATES[1])
    per_scene_dur = round(max(2.0, float(target_duration_sec) / n_scenes), 1)
    default_trans = tmpl.get("default_transition", "fade")
    motions = ["zoom_in", "pan_right", "zoom_out", "pan_left", "zoom_pan"]
    angles = ["close_up", "medium", "macro", "wide", "top_down"]

    raw_lines = [s.strip() for s in (post_content or "").replace("\n", ". ").split(".") if len(s.strip()) > 6]
    sentences = [s for s in raw_lines if not s.startswith("#")]
    prod = (product_name or post_title or "sản phẩm thương hiệu").strip()

    # Thử dùng LLM thật (Gemini 3.6 Flash via call_json) nếu không ở TESTING=1
    if os.getenv("TESTING", "0") != "1" and os.getenv("GEMINI_API_KEY", "").strip():
        try:
            from utils.llm_client import LLMClient
            llm = LLMClient(temperature=0.6, max_retries=1)
            if llm.is_configured:
                sys_prompt = (
                    "Bạn là Đạo diễn Kịch bản Video Ngắn đa ngành (TikTok/Reels/Shorts). "
                    "BẮT BUỘC tuân thủ Luật Quảng cáo: KHÔNG dùng 'cam kết 100%', 'trị dứt điểm', 'thần dược', 'số 1' thiếu bằng chứng. "
                    'Trả về JSON object dạng {"scenes": [...]} hợp lệ.'
                )
                user_prompt = (
                    f"Hãy viết kịch bản video ngắn dài {target_duration_sec} giây gồm ĐÚNG {n_scenes} phân cảnh.\n"
                    f"- Template: {tmpl['name']} ({tmpl['pacing_hint']})\n"
                    f"- Ngành: {industry} | Kênh: {channel} | Sản phẩm: {prod}\n"
                    f"- Tiêu đề bài viết: {post_title}\n"
                    f"- Nội dung gốc:\n{(post_content or '')[:1200]}\n\n"
                    f"Mỗi phần tử trong mảng `scenes` phải có đủ các khóa:\n"
                    '- "stage_label": tên giai đoạn ngắn (vd: "Hook (0-3s)", "Vấn đề", "Giải pháp", "Chi tiết sản phẩm", "Trải nghiệm thực tế", "CTA")\n'
                    '- "visual_text": tiêu đề ngắn hiển thị (tối đa 10 từ tiếng Việt)\n'
                    '- "subtitle_text": câu phụ đề đồng bộ (tối đa 16 từ tiếng Việt)\n'
                    '- "voiceover_text": lời thoại đọc tự nhiên (12-22 từ tiếng Việt)\n'
                    '- "visual_prompt": mô tả hình ảnh/bối cảnh ĐỘC LẬP bằng tiếng Anh cho AI tạo ảnh (40-60 từ, photorealistic, KHÔNG có chữ trên ảnh)\n'
                    '- "camera_angle": một trong ["close_up","medium","wide","top_down","macro"]\n'
                    '- "camera_motion": một trong ["zoom_in","zoom_out","pan_left","pan_right","zoom_pan"]\n'
                    f'- "duration_sec": số giây (tổng cộng các cảnh xấp xỉ {target_duration_sec}s)\n'
                    '- "transition": một trong ["fade","dissolve","wipeleft","slideleft","none"]\n'
                    '- "sound_note": gợi ý âm thanh/nhịp nhạc ngắn'
                )
                resp = llm.call_json(system_prompt=sys_prompt, user_prompt=user_prompt)
                raw_list = resp.get("scenes") if isinstance(resp, dict) else (resp if isinstance(resp, list) else None)
                if isinstance(raw_list, list) and len(raw_list) >= 3:
                    cleaned = []
                    for idx, sc in enumerate(raw_list[:10], 1):
                        vis_t = str(sc.get("visual_text") or sc.get("subtitle_text") or prod)[:110]
                        sub_t = str(sc.get("subtitle_text") or sc.get("voiceover_text") or vis_t)[:140]
                        vo_t = str(sc.get("voiceover_text") or sub_t)[:240]
                        dur = max(2.0, min(15.0, float(sc.get("duration_sec") or per_scene_dur)))
                        cleaned.append({
                            "scene_id": f"sc_{idx}",
                            "scene_index": idx,
                            "stage_label": str(sc.get("stage_label") or f"Cảnh {idx}"),
                            "visual_text": vis_t,
                            "subtitle_text": sub_t,
                            "voiceover_text": vo_t,
                            "visual_prompt": str(sc.get("visual_prompt") or f"Commercial photography scene {idx} for {prod}, {industry} aesthetic, clean studio lighting, no text")[:400],
                            "camera_angle": str(sc.get("camera_angle") or angles[(idx - 1) % len(angles)]),
                            "camera_motion": str(sc.get("camera_motion") or motions[(idx - 1) % len(motions)]),
                            "duration_sec": round(dur, 1),
                            "transition": str(sc.get("transition") or default_trans),
                            "sound_note": str(sc.get("sound_note") or "Nhạc nền nhẹ nhàng, giọng đọc rõ"),
                            "media_url": None,
                            "media_path": None,
                            "media_type": "image",
                        })
                    return cleaned
        except Exception as exc:
            logger.info(f"Fallback structured script generator: {exc}")

    # Deterministic structured fallback (3–10 cảnh, đảm bảo tổng thời lượng khớp target_duration_sec)
    stage_blueprints = [
        ("Hook (0-3s)", "Hero opening shot of {prod} on sunlit minimalist stone plinth, crisp morning glow, commercial photography, no text"),
        ("Vấn đề & Nỗi đau", "Relatable modern lifestyle scene illustrating daily challenge before using {prod}, soft natural daylight, editorial photography, no text"),
        ("Giải pháp nổi bật", "Clean commercial reveal of {prod} with luminous studio rim light and refined architectural background, ultra sharp, no text"),
        ("Chi tiết chất liệu", "Macro close-up texture and craftsmanship details related to {prod}, studio diffused lighting, shallow depth of field, no text"),
        ("Trải nghiệm thực tế", "Warm lifestyle scene showing seamless daily routine incorporating {prod}, organic golden hour light, authentic mood, no text"),
        ("Điểm khác biệt USP", "Editorial composition showcasing premium quality details of {prod} on travertine surface with subtle shadows, no text"),
        ("Bằng chứng & Tin cậy", "Clean minimalist studio flat-lay of {prod} with neat structured framing, clinical trustworthy aesthetic, no text"),
        ("Cách sử dụng", "Step-by-step bright interior tabletop setting featuring {prod} ready for use, airy window daylight, no text"),
        ("Ưu đãi nổi bật", "Vibrant energetic studio backdrop with elegant podium highlighting {prod}, clean negative space, no text"),
        ("Kêu gọi hành động (CTA)", "Iconic closing hero shot of {prod} centered on refined studio pedestal, warm inviting commercial lighting, no text"),
    ]

    # Luôn lấy Hook đầu tiên và CTA cuối cùng, chèn các cảnh giữa đủ n_scenes
    if n_scenes == 4:
        chosen_bp = [stage_blueprints[0], stage_blueprints[1], stage_blueprints[2], stage_blueprints[9]]
    else:
        mid_count = n_scenes - 2
        chosen_bp = [stage_blueprints[0]] + stage_blueprints[1:1 + mid_count] + [stage_blueprints[9]]

    # Chia đều thời lượng sao cho tổng CHÍNH XÁC bằng target_duration_sec
    base_dur = round(target_duration_sec / float(n_scenes), 1)
    durs = [base_dur] * n_scenes
    diff = round(target_duration_sec - sum(durs), 1)
    durs[-1] = round(max(2.0, durs[-1] + diff), 1)

    fallback_lines = [
        post_title or f"Khám phá {prod} thế hệ mới",
        sentences[0] if len(sentences) > 0 else f"Bạn đang tìm giải pháp tối ưu cho nhu cầu hàng ngày với {prod}?",
        sentences[1] if len(sentences) > 1 else f"{prod} được thiết kế chỉn chu để đồng hành cùng trải nghiệm thực tế.",
        sentences[2] if len(sentences) > 2 else "Tối ưu chất lượng từ từng chi tiết nhỏ, mang lại cảm giác yên tâm mỗi ngày.",
        sentences[3] if len(sentences) > 3 else "Dễ dàng kết hợp vào nhịp sống hiện đại, tiết kiệm thời gian.",
        sentences[-1] if len(sentences) > 4 else f"Trải nghiệm {prod} ngay hôm nay — nhấn xem chi tiết bên dưới!",
    ]

    scenes: List[Dict[str, Any]] = []
    for idx, (stage_lbl, vp_tpl) in enumerate(chosen_bp, 1):
        line_txt = fallback_lines[(idx - 1) % len(fallback_lines)]
        if idx == n_scenes:
            line_txt = f"Khám phá ngay {prod} — bấm xem chi tiết ở liên kết bên dưới!"
        scenes.append({
            "scene_id": f"sc_{idx}",
            "scene_index": idx,
            "stage_label": stage_lbl,
            "visual_text": line_txt[:75],
            "subtitle_text": line_txt[:115],
            "voiceover_text": line_txt[:200],
            "visual_prompt": vp_tpl.format(prod=prod),
            "camera_angle": angles[(idx - 1) % len(angles)],
            "camera_motion": motions[(idx - 1) % len(motions)],
            "duration_sec": durs[idx - 1],
            "transition": default_trans,
            "sound_note": "Nhịp nhạc nhẹ, âm lượng nền 18%",
            "media_url": None,
            "media_path": None,
            "media_type": "image",
        })
    return scenes


# ===================================================================
# PHỤ ĐỀ SRT & LỚP PHỦ AN TOÀN TIKTOK/REELS (PILLOW RGBA OVERLAY)
# ===================================================================

def format_srt_time(seconds: float) -> str:
    s_clamped = max(0.0, float(seconds))
    hrs = int(s_clamped // 3600)
    mins = int((s_clamped % 3600) // 60)
    secs = int(s_clamped % 60)
    millis = int(round((s_clamped - int(s_clamped)) * 1000))
    if millis >= 1000:
        secs += 1
        millis -= 1000
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def generate_srt_subtitles(scenes: List[Dict[str, Any]], output_srt_path: str) -> str:
    """Sinh file phụ đề SRT chuẩn đồng bộ chính xác theo thời lượng từng phân cảnh."""
    current_time = 0.0
    srt_blocks: List[str] = []

    for idx, sc in enumerate(scenes, 1):
        duration = max(0.5, float(sc.get("duration_sec", 3.5)))
        start_t = current_time
        end_t = current_time + duration
        current_time = end_t

        text = (
            sc.get("subtitle_text")
            or sc.get("visual_text")
            or sc.get("scene_text")
            or sc.get("voiceover_text")
            or f"Cảnh {idx}"
        ).strip()
        srt_blocks.append(f"{idx}\n{format_srt_time(start_t)} --> {format_srt_time(end_t)}\n{text}\n")

    with open(output_srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_blocks))
    return output_srt_path


def _wrap_text_pixels(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
    words = (text or "").strip().split()
    if not words:
        return []
    lines: List[str] = []
    curr: List[str] = []
    for w in words:
        trial = " ".join(curr + [w])
        bbox = draw.textbbox((0, 0), trial, font=font)
        if (bbox[2] - bbox[0]) <= max_width or not curr:
            curr.append(w)
        else:
            lines.append(" ".join(curr))
            curr = [w]
    if curr:
        lines.append(" ".join(curr))
    return lines[:3]


def create_safe_zone_overlay_png(
    output_png_path: str,
    width: int,
    height: int,
    aspect_ratio: str = "9:16",
    subtitle_text: str = "",
    stage_badge: str = "",
    brand_logo_path: Optional[str] = None,
    cta_banner_text: str = "",
) -> Dict[str, Any]:
    """
    Tạo lớp phủ RGBA trong suốt chứa:
    - Phụ đề tiếng Việt cỡ lớn sắc nét nằm TUYỆT ĐỐI trong vùng an toàn TikTok/Reels (`get_subtitle_safe_zone`).
    - Logo thương hiệu góc trên trái an toàn (nếu có).
    - Nút CTA cuối video (nếu truyền `cta_banner_text`).
    """
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    zone = get_subtitle_safe_zone(width, height, aspect_ratio)

    # 1. Logo thương hiệu ở góc trên trái (vùng an toàn dưới thanh trạng thái)
    if brand_logo_path and os.path.exists(brand_logo_path):
        try:
            logo = Image.open(brand_logo_path).convert("RGBA")
            logo.thumbnail((int(width * 0.16), int(height * 0.08)), Image.Resampling.LANCZOS)
            overlay.paste(logo, (zone["left"], int(height * 0.06)), logo)
        except Exception as e_logo:
            logger.warning(f"Không thể chèn logo: {e_logo}")

    # 2. Phụ đề nằm chặt trong safe zone (chừa lề phải & lề dưới tránh UI TikTok/Reels che)
    subtitle_box = None
    clean_sub = (subtitle_text or "").strip()
    if clean_sub:
        font_sub = _load_video_font(zone["font_size"], bold=True)
        pad_x, pad_y = 24, 16
        lines = _wrap_text_pixels(draw, clean_sub, font_sub, zone["max_width"] - pad_x * 2)
        if lines:
            line_h = int(zone["font_size"] * 1.32)
            max_lw = 0
            for ln in lines:
                bb = draw.textbbox((0, 0), ln, font=font_sub)
                max_lw = max(max_lw, bb[2] - bb[0])
            box_w = min(zone["max_width"], max_lw + pad_x * 2)
            box_h = len(lines) * line_h + pad_y * 2

            # Căn giữa trong phạm vi [zone.left .. zone.right] và neo sát đáy trên của safe zone
            x1 = zone["left"] + max(0, (zone["max_width"] - box_w) // 2)
            x2 = min(zone["right"], x1 + box_w)
            y2 = zone["bottom"]
            y1 = max(zone["top"], y2 - box_h)
            subtitle_box = [x1, y1, x2, y2]

            draw.rounded_rectangle([x1, y1, x2, y2], radius=22, fill=(10, 15, 28, 205), outline=(255, 255, 255, 55), width=2)
            cy = y1 + pad_y
            for ln in lines:
                bb = draw.textbbox((0, 0), ln, font=font_sub)
                lw = bb[2] - bb[0]
                tx = x1 + max(pad_x, (box_w - lw) // 2)
                # Bóng chữ nhẹ tăng độ đọc trên nền sáng
                draw.text((tx + 2, cy + 2), ln, fill=(0, 0, 0, 200), font=font_sub)
                draw.text((tx, cy), ln, fill=(255, 255, 255, 255), font=font_sub)
                cy += line_h

    # 3. CTA cuối (nằm phía trên phụ đề, vẫn trong safe zone)
    if cta_banner_text.strip():
        font_cta = _load_video_font(max(30, int(zone["font_size"] * 0.78)), bold=True)
        txt = cta_banner_text.strip()[:34]
        bb = draw.textbbox((0, 0), txt, font=font_cta)
        cw = min(zone["max_width"], (bb[2] - bb[0]) + 56)
        ch = (bb[3] - bb[1]) + 28
        cx1 = zone["left"] + max(0, (zone["max_width"] - cw) // 2)
        cy2 = (subtitle_box[1] - 18) if subtitle_box else (zone["bottom"] - 20)
        cy1 = max(int(height * 0.15), cy2 - ch)
        draw.rounded_rectangle([cx1, cy1, cx1 + cw, cy2], radius=ch // 2, fill=(79, 70, 229, 235))
        draw.text((cx1 + 28, cy1 + 12), txt, fill=(255, 255, 255, 255), font=font_cta)

    overlay.save(output_png_path, format="PNG")
    return {"overlay_path": output_png_path, "safe_zone": zone, "subtitle_box": subtitle_box}


# ===================================================================
# RENDER TỪNG CẢNH ĐỘC LẬP (KEN BURNS ZOOM/PAN + CLIP + PHỤ ĐỀ)
# ===================================================================

def _build_ken_burns_filter(motion: str, frames: int, width: int, height: int, fps: int = 30) -> str:
    """
    Tạo chuỗi filter FFmpeg `zoompan` mượt mà trên ảnh đã pre-scale 1.25x target
    để đảm bảo khung hình luôn có chuyển động thật (không đứng yên tĩnh).
    """
    f_total = max(15, int(frames))
    if motion == "zoom_out":
        z_expr = f"max(1.0,1.16-0.16*on/{f_total})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "pan_left":
        z_expr = "1.14"
        x_expr = f"(iw-iw/zoom)*(1-on/{f_total})"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "pan_right":
        z_expr = "1.14"
        x_expr = f"(iw-iw/zoom)*(on/{f_total})"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "zoom_pan":
        z_expr = f"min(1.16,1.02+0.14*on/{f_total})"
        x_expr = f"(iw-iw/zoom)*(0.2+0.6*on/{f_total})"
        y_expr = f"(ih-ih/zoom)*(0.3+0.4*on/{f_total})"
    else:  # zoom_in mặc định
        z_expr = f"min(1.18,1.0+0.16*on/{f_total})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    return f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={f_total}:s={width}x{height}:fps={fps}"


def render_single_scene_clip(
    scene: Dict[str, Any],
    output_mp4_path: str,
    aspect_ratio: str = "9:16",
    fps: int = 30,
    burn_subtitles: bool = True,
    brand_logo_path: Optional[str] = None,
    is_last_scene: bool = False,
    cta_text: str = "",
) -> Dict[str, Any]:
    """
    Render độc lập 1 cảnh thành clip MP4 chuẩn H.264 30fps có chuyển động Ken Burns (nếu nguồn là ảnh)
    hoặc trim/crop (nếu nguồn là clip video thật), kèm lớp phủ phụ đề trong vùng an toàn TikTok/Reels.
    """
    ff = get_ffmpeg_binary()
    width, height = get_video_dimensions(aspect_ratio)
    duration = max(1.0, float(scene.get("duration_sec", 4.0)))
    frames = int(round(duration * fps))
    media_path = scene.get("media_path") or scene.get("image_path")
    media_type = (scene.get("media_type") or "").lower()
    if not media_type and media_path:
        media_type = "video" if str(media_path).lower().endswith((".mp4", ".mov", ".webm", ".mkv")) else "image"

    if not media_path or not os.path.exists(str(media_path)):
        raise FileNotFoundError(f"Cảnh #{scene.get('scene_index', '?')} thiếu tệp hình/video nguồn: {media_path}")

    os.makedirs(os.path.dirname(output_mp4_path), exist_ok=True)
    overlay_png = output_mp4_path + ".overlay.png"

    sub_txt = (scene.get("subtitle_text") or scene.get("visual_text") or "") if burn_subtitles else ""
    ov_meta = create_safe_zone_overlay_png(
        output_png_path=overlay_png,
        width=width,
        height=height,
        aspect_ratio=aspect_ratio,
        subtitle_text=sub_txt,
        stage_badge=scene.get("stage_label") or "",
        brand_logo_path=brand_logo_path,
        cta_banner_text=cta_text if is_last_scene else "",
    )

    tmp_scaled_img = None
    try:
        if media_type == "video":
            # Nguồn là video clip thật (upload hoặc Phase 2B AI clip)
            filter_complex = (
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},fps={fps},setpts=PTS-STARTPTS[base];"
                f"[base][1:v]overlay=0:0:shortest=1[outv]"
            )
            cmd = [
                ff, "-y",
                "-stream_loop", "-1",
                "-i", str(media_path),
                "-loop", "1",
                "-i", overlay_png,
                "-filter_complex", filter_complex,
                "-map", "[outv]",
                "-t", f"{duration:.3f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-pix_fmt", "yuv420p", "-r", str(fps), "-an",
                output_mp4_path,
            ]
        else:
            # Nguồn là ảnh thật -> pre-scale 1.25x để Ken Burns zoompan mượt & nhanh
            tmp_scaled_img = output_mp4_path + ".src.jpg"
            src_w, src_h = int(width * 1.25), int(height * 1.25)
            with Image.open(media_path) as im:
                fitted = ImageOps.fit(im.convert("RGB"), (src_w, src_h), method=Image.Resampling.LANCZOS)
                fitted.save(tmp_scaled_img, format="JPEG", quality=94)

            motion = scene.get("camera_motion") or "zoom_in"
            kb_filter = _build_ken_burns_filter(motion, frames=frames, width=width, height=height, fps=fps)
            filter_complex = (
                f"[0:v]{kb_filter},format=rgba[base];"
                f"[base][1:v]overlay=0:0:format=auto,format=yuv420p[outv]"
            )
            cmd = [
                ff, "-y",
                "-i", tmp_scaled_img,
                "-i", overlay_png,
                "-filter_complex", filter_complex,
                "-map", "[outv]",
                "-t", f"{duration:.3f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-pix_fmt", "yuv420p", "-r", str(fps), "-an",
                output_mp4_path,
            ]

        ff_timeout = int(os.getenv("FFMPEG_TIMEOUT_SEC", "120"))
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=ff_timeout, creationflags=_NO_WINDOW)
        if proc.returncode != 0 or not os.path.exists(output_mp4_path):
            raise RuntimeError(f"FFmpeg scene render failed: {proc.stderr.decode(errors='ignore')[-400:]}")
    finally:
        for tmpf in (overlay_png, tmp_scaled_img):
            if tmpf and os.path.exists(tmpf):
                try:
                    os.remove(tmpf)
                except OSError:
                    pass

    return {
        "scene_id": scene.get("scene_id"),
        "clip_path": output_mp4_path,
        "duration_sec": duration,
        "safe_zone": ov_meta["safe_zone"],
        "subtitle_box": ov_meta["subtitle_box"],
        "file_size_bytes": os.path.getsize(output_mp4_path),
    }


# ===================================================================
# GHÉP TIMELINE HOÀN CHỈNH + MIX AUDIO + XUẤT SRT + RERENDER 1 CẢNH
# ===================================================================

def _stitch_scene_clips(
    clip_entries: List[Tuple[str, float, str]],
    output_video_only_path: str,
    transition_sec: float = 0.35,
    fps: int = 30,
) -> float:
    """
    Ghép các clip cảnh đã render bằng FFmpeg `xfade` (nếu có hiệu ứng chuyển cảnh)
    hoặc concat demuxer siêu nhanh (nếu chỉ có 1 cảnh hoặc transition == 'none').
    Trả về tổng thời lượng dự kiến của video sau ghép.
    """
    ff = get_ffmpeg_binary()
    if not clip_entries:
        raise ValueError("Không có clip cảnh nào để ghép.")

    if len(clip_entries) == 1:
        shutil.copyfile(clip_entries[0][0], output_video_only_path)
        return clip_entries[0][1]

    all_hard_cut = all((tr or "none") == "none" for _, _, tr in clip_entries[:-1])
    if all_hard_cut:
        list_path = output_video_only_path + ".concat.txt"
        with open(list_path, "w", encoding="utf-8") as f:
            for cp, _, _ in clip_entries:
                f.write(f"file '{cp.replace(chr(92), '/')}'\n")
        try:
            ff_timeout = int(os.getenv("FFMPEG_TIMEOUT_SEC", "120"))
            cmd = [ff, "-y", "-f", "concat", "-safe", "0", "-i", list_path, "-c", "copy", output_video_only_path]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=ff_timeout, creationflags=_NO_WINDOW)
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr.decode(errors="ignore")[-300:])
        finally:
            if os.path.exists(list_path):
                os.remove(list_path)
        return sum(d for _, d, _ in clip_entries)

    # Dùng FFmpeg xfade mượt giữa các cảnh
    valid_xfades = {"fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright", "circleopen"}
    cmd = [ff, "-y"]
    for cp, _, _ in clip_entries:
        cmd.extend(["-i", cp])

    filter_parts: List[str] = []
    # Chuẩn hóa timebase cho từng input trước xfade
    for i in range(len(clip_entries)):
        filter_parts.append(f"[{i}:v]settb=AVTB,fps={fps}[v{i}]")

    curr_label = "v0"
    curr_dur = clip_entries[0][1]
    for i in range(1, len(clip_entries)):
        tr_name = (clip_entries[i - 1][2] or "fade").lower()
        if tr_name not in valid_xfades:
            tr_name = "fade"
        tdur = min(transition_sec, max(0.15, min(curr_dur, clip_entries[i][1]) * 0.25))
        offset = max(0.1, curr_dur - tdur)
        next_label = f"xf{i}"
        filter_parts.append(
            f"[{curr_label}][v{i}]xfade=transition={tr_name}:duration={tdur:.3f}:offset={offset:.3f}[{next_label}]"
        )
        curr_label = next_label
        curr_dur = offset + clip_entries[i][1]

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", f"[{curr_label}]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-pix_fmt", "yuv420p", "-r", str(fps), "-an",
        output_video_only_path,
    ])
    ff_timeout = int(os.getenv("FFMPEG_TIMEOUT_SEC", "120"))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=ff_timeout, creationflags=_NO_WINDOW)
    if proc.returncode != 0 or not os.path.exists(output_video_only_path):
        logger.warning(f"xfade fallback to concat: {proc.stderr.decode(errors='ignore')[-250:]}")
        return _stitch_scene_clips([(c, d, "none") for c, d, _ in clip_entries], output_video_only_path, 0.0, fps)
    return curr_dur


def _mux_video_and_audio(
    video_only_path: str,
    final_mp4_path: str,
    target_duration_sec: float,
    voice_mp3_path: Optional[str] = None,
    bgm_path: Optional[str] = None,
    bgm_volume: float = 0.18,
) -> bool:
    """
    Ghép video H.264 với luồng audio AAC (Voiceover + Nhạc nền BGM có chỉnh âm lượng).
    Nếu không có cả voice lẫn BGM -> gắn luồng AAC im lặng chuẩn tương thích player và trả về False (has_real_audio=False).
    """
    ff = get_ffmpeg_binary()
    has_voice = bool(voice_mp3_path and os.path.exists(voice_mp3_path) and os.path.getsize(voice_mp3_path) > 100)
    has_bgm = bool(bgm_path and os.path.exists(bgm_path) and os.path.getsize(bgm_path) > 100)
    safe_bgm_vol = max(0.0, min(1.0, float(bgm_volume)))
    fade_out_start = max(0.2, target_duration_sec - 1.2)

    if has_voice and has_bgm:
        cmd = [
            ff, "-y",
            "-i", video_only_path,
            "-i", voice_mp3_path,
            "-stream_loop", "-1", "-i", bgm_path,
            "-filter_complex",
            f"[1:a]apad=whole_dur={target_duration_sec:.2f},volume=1.0[vo];"
            f"[2:a]volume={safe_bgm_vol:.2f},afade=t=out:st={fade_out_start:.2f}:d=1.0[bg];"
            f"[vo][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
            "-t", f"{target_duration_sec:.2f}",
            "-movflags", "+faststart",
            final_mp4_path,
        ]
    elif has_voice:
        cmd = [
            ff, "-y",
            "-i", video_only_path,
            "-i", voice_mp3_path,
            "-filter_complex", f"[1:a]apad=whole_dur={target_duration_sec:.2f}[aout]",
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
            "-t", f"{target_duration_sec:.2f}",
            "-movflags", "+faststart",
            final_mp4_path,
        ]
    elif has_bgm:
        cmd = [
            ff, "-y",
            "-i", video_only_path,
            "-stream_loop", "-1", "-i", bgm_path,
            "-filter_complex", f"[1:a]volume={safe_bgm_vol:.2f},afade=t=out:st={fade_out_start:.2f}:d=1.0[aout]",
            "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
            "-t", f"{target_duration_sec:.2f}",
            "-movflags", "+faststart",
            final_mp4_path,
        ]
    else:
        # Không có giọng đọc hay nhạc nền -> vẫn tạo track AAC im lặng chuẩn MP4, nhưng báo rõ has_real_audio=False
        cmd = [
            ff, "-y",
            "-i", video_only_path,
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
            "-t", f"{target_duration_sec:.2f}",
            "-movflags", "+faststart",
            final_mp4_path,
        ]

    ff_timeout = int(os.getenv("FFMPEG_TIMEOUT_SEC", "120"))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=ff_timeout, creationflags=_NO_WINDOW)
    if proc.returncode != 0 or not os.path.exists(final_mp4_path):
        raise RuntimeError(f"FFmpeg audio mux failed: {proc.stderr.decode(errors='ignore')[-350:]}")
    return has_voice or has_bgm


def assemble_video_project(
    project_key: str,
    scenes: List[Dict[str, Any]],
    aspect_ratio: str = "9:16",
    voice_id: str = "female_warm",
    voice_speed: float = 1.0,
    pause_between_scenes_sec: float = 0.25,
    enable_tts: bool = True,
    bgm_path: Optional[str] = None,
    bgm_volume: float = 0.18,
    burn_subtitles: bool = True,
    brand_logo_path: Optional[str] = None,
    cta_end_text: str = "",
    require_real_media: bool = True,
    rerender_only_scene_index: Optional[int] = None,
    tts_engine: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Dựng video hoàn chỉnh nhiều cảnh (Phase 2A):
    - Kiểm tra đủ hình/clip thật cho mọi cảnh khi `require_real_media=True` (không vẽ slide chữ trên nền màu).
    - Hỗ trợ `rerender_only_scene_index` (0-based): chỉ render lại đúng 1 cảnh, giữ nguyên file clip các cảnh khác!
    - Tự động tạo giọng đọc TTS (hoặc báo cảnh báo rõ nếu tất cả TTS thất bại).
    - Xuất MP4 H.264 + AAC và file SRT đồng bộ.
    """
    if not scenes:
        raise ValueError("Danh sách cảnh rỗng.")

    safe_key = re.sub(r"[^a-zA-Z0-9_-]", "_", str(project_key or f"proj_{int(time.time())}"))[:80]
    proj_dir = os.path.join(PROJECTS_DIR, safe_key)
    os.makedirs(proj_dir, exist_ok=True)

    # 1. Kiểm tra nguồn hình/clip thật cho mọi cảnh (Phase 2A.6)
    missing_indices: List[int] = []
    for idx, sc in enumerate(scenes):
        mp = sc.get("media_path") or sc.get("image_path")
        if not mp or not os.path.exists(str(mp)):
            missing_indices.append(idx + 1)

    if missing_indices and require_real_media:
        return {
            "success": False,
            "error_code": "MISSING_SCENE_MEDIA",
            "missing_scene_indices": missing_indices,
            "message": f"Các cảnh {missing_indices} chưa có ảnh hoặc clip thật. Vui lòng chọn từ Media Library, upload hoặc bấm 'Tạo ảnh AI' (Phase 1) trước khi dựng video.",
        }

    # 2. Tính bù thời lượng cho xfade để tổng thời lượng đầu ra khớp chính xác tổng duration_sec các cảnh
    transition_sec = 0.35
    clip_entries: List[Tuple[str, float, str]] = []
    rendered_scenes_meta: List[Dict[str, Any]] = []
    total_target_dur = sum(max(1.0, float(sc.get("duration_sec", 4.0))) for sc in scenes)

    for idx, sc in enumerate(scenes):
        sc_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(sc.get("scene_id") or f"sc_{idx + 1}"))
        clip_path = os.path.join(proj_dir, f"scene_{idx:02d}_{sc_id}.mp4")

        tr_after = (sc.get("transition") or "fade").lower()
        # Cộng bù 0.35s vào cảnh (trừ cảnh cuối) nếu có xfade để thời lượng thực sau ghép không bị hụt
        extra_pad = transition_sec if (idx < len(scenes) - 1 and tr_after != "none") else 0.0
        eff_dur = max(1.0, float(sc.get("duration_sec", 4.0))) + extra_pad

        should_render = True
        if rerender_only_scene_index is not None and idx != rerender_only_scene_index and os.path.exists(clip_path):
            should_render = False

        if should_render:
            sc_for_render = dict(sc)
            sc_for_render["duration_sec"] = eff_dur
            meta = render_single_scene_clip(
                scene=sc_for_render,
                output_mp4_path=clip_path,
                aspect_ratio=aspect_ratio,
                burn_subtitles=burn_subtitles,
                brand_logo_path=brand_logo_path,
                is_last_scene=(idx == len(scenes) - 1),
                cta_text=cta_end_text,
            )
            rendered_scenes_meta.append(meta)
        else:
            rendered_scenes_meta.append({
                "scene_id": sc_id,
                "clip_path": clip_path,
                "reused_cache": True,
                "duration_sec": eff_dur,
            })

        clip_entries.append((clip_path, eff_dur, tr_after))

    # 3. Ghép tất cả các cảnh
    video_only_path = os.path.join(proj_dir, "stitched_video.mp4")
    stitched_dur = _stitch_scene_clips(clip_entries, video_only_path, transition_sec=transition_sec)

    # 4. Tạo giọng đọc Voiceover (TTS đa adapter, báo rõ nếu thất bại)
    voice_mp3_path = os.path.join(proj_dir, "voiceover.mp3")
    has_voiceover = False
    tts_provider_used = None
    audio_warning = None

    full_vo_text = ". ".join(
        (sc.get("voiceover_text") or sc.get("subtitle_text") or sc.get("visual_text") or "").strip()
        for sc in scenes
        if (sc.get("voiceover_text") or sc.get("subtitle_text") or sc.get("visual_text") or "").strip()
    )

    if enable_tts and full_vo_text:
        active_tts = tts_engine or tts_manager
        tts_res = active_tts.synthesize(
            text=full_vo_text,
            output_mp3_path=voice_mp3_path,
            voice_id=voice_id,
            speed=voice_speed,
            pause_after_sec=pause_between_scenes_sec,
        )
        if tts_res.get("has_audio") and tts_res.get("audio_path"):
            has_voiceover = True
            tts_provider_used = tts_res.get("provider")
        else:
            has_voiceover = False
            voice_mp3_path = None
            audio_warning = tts_res.get("audio_warning") or "Video không có giọng đọc."
    else:
        voice_mp3_path = None
        if not enable_tts:
            audio_warning = "Người dùng đã tắt giọng đọc AI."
        else:
            audio_warning = "Video không có giọng đọc (chưa nhập lời thoại)."

    # 5. Xuất MP4 cuối cùng + File SRT riêng
    final_mp4_name = f"{safe_key}.mp4"
    final_srt_name = f"{safe_key}.srt"
    final_mp4_path = os.path.join(GENERATED_VIDEOS_DIR, final_mp4_name)
    final_srt_path = os.path.join(GENERATED_VIDEOS_DIR, final_srt_name)

    generate_srt_subtitles(scenes, final_srt_path)
    _mux_video_and_audio(
        video_only_path=video_only_path,
        final_mp4_path=final_mp4_path,
        target_duration_sec=total_target_dur,
        voice_mp3_path=voice_mp3_path,
        bgm_path=bgm_path,
        bgm_volume=bgm_volume,
    )

    width, height = get_video_dimensions(aspect_ratio)
    probe = probe_video_metadata(final_mp4_path)
    audio_status = (
        f"voiceover+{tts_provider_used}" + ("+bgm" if (bgm_path and os.path.exists(bgm_path)) else "")
        if has_voiceover
        else ("bgm_only" if (bgm_path and os.path.exists(bgm_path)) else "no_voiceover")
    )

    return {
        "success": True,
        "project_key": safe_key,
        "video_path": final_mp4_path,
        "video_url": f"/media/generated_videos/{final_mp4_name}",
        "srt_path": final_srt_path,
        "srt_url": f"/media/generated_videos/{final_srt_name}",
        "aspect_ratio": aspect_ratio,
        "resolution": f"{width}x{height}",
        "width": width,
        "height": height,
        "duration_sec": round(probe.get("duration_sec") or total_target_dur, 2),
        "file_size_bytes": os.path.getsize(final_mp4_path) if os.path.exists(final_mp4_path) else 0,
        "scenes_count": len(scenes),
        "has_voiceover": has_voiceover,
        "tts_provider": tts_provider_used,
        "audio_status": audio_status,
        "audio_warning": audio_warning,
        "safe_zone": get_subtitle_safe_zone(width, height, aspect_ratio),
        "scene_clips": rendered_scenes_meta,
        "probe": probe,
    }


# ===================================================================
# CÔNG CỤ ĐO KIỂM VIDEO THỰC (FFPROBE / FFMPEG METADATA + MOTION CHECK)
# ===================================================================

def probe_video_metadata(video_path: str) -> Dict[str, Any]:
    """
    Đọc metadata thật của file MP4 (dùng `ffprobe` nếu có trên PATH, hoặc parse `ffmpeg -hide_banner -i`).
    Trả về: width, height, video_codec, audio_codec, duration_sec, has_audio_stream.
    """
    ffprobe_exe = shutil.which("ffprobe")
    if ffprobe_exe:
        try:
            proc = subprocess.run(
                [ffprobe_exe, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", video_path],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30, creationflags=_NO_WINDOW,
            )
            if proc.returncode == 0:
                info = json.loads(proc.stdout)
                v_stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
                a_stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
                return {
                    "width": int(v_stream.get("width", 0)),
                    "height": int(v_stream.get("height", 0)),
                    "video_codec": v_stream.get("codec_name", ""),
                    "audio_codec": a_stream.get("codec_name", "") if a_stream else "",
                    "has_audio_stream": a_stream is not None,
                    "duration_sec": float((info.get("format") or {}).get("duration") or 0.0),
                    "tool": "ffprobe",
                }
        except Exception:
            pass

    # Parse chuẩn từ `ffmpeg -hide_banner -i` (luôn có sẵn trên Windows qua imageio_ffmpeg)
    ff = get_ffmpeg_binary()
    proc = subprocess.run([ff, "-hide_banner", "-i", video_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore", timeout=30, creationflags=_NO_WINDOW)
    stderr = proc.stderr or ""

    dur = 0.0
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if m_dur:
        dur = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))

    w, h, vcodec = 0, 0, ""
    m_vid = re.search(r"Stream #\d+:\d+.*Video:\s*(\w+)[^,]*,.*?(\d{3,4})x(\d{3,4})", stderr)
    if m_vid:
        vcodec = m_vid.group(1).lower()
        w = int(m_vid.group(2))
        h = int(m_vid.group(3))

    acodec = ""
    m_aud = re.search(r"Stream #\d+:\d+.*Audio:\s*(\w+)", stderr)
    if m_aud:
        acodec = m_aud.group(1).lower()

    return {
        "width": w,
        "height": h,
        "video_codec": vcodec,
        "audio_codec": acodec,
        "has_audio_stream": bool(acodec),
        "duration_sec": round(dur, 2),
        "tool": "ffmpeg_probe",
    }


def compute_video_motion_score(video_path: str, t1: float = 0.5, t2: float = 2.5) -> float:
    """
    Trích xuất 2 khung hình tại `t1` và `t2` từ file MP4 và tính sai biệt pixel trung bình (0–255).
    Nếu > 0.5 nghĩa là video thực sự có chuyển động (Ken Burns / clip), KHÔNG phải ảnh tĩnh đóng băng!
    """
    ff = get_ffmpeg_binary()
    f1 = video_path + ".frame1.png"
    f2 = video_path + ".frame2.png"
    try:
        subprocess.run([ff, "-y", "-ss", f"{t1:.2f}", "-i", video_path, "-vframes", "1", f1], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, creationflags=_NO_WINDOW)
        subprocess.run([ff, "-y", "-ss", f"{t2:.2f}", "-i", video_path, "-vframes", "1", f2], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, creationflags=_NO_WINDOW)
        if not (os.path.exists(f1) and os.path.exists(f2)):
            return 0.0
        a1 = np.array(Image.open(f1).convert("RGB"), dtype=np.float32)
        a2 = np.array(Image.open(f2).convert("RGB"), dtype=np.float32)
        if a1.shape != a2.shape:
            return 0.0
        return round(float(np.mean(np.abs(a1 - a2))), 3)
    finally:
        for p in (f1, f2):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


# ===================================================================
# HÀM TƯƠNG THÍCH NGƯỢC V3.0 (`produce_short_video`)
# ===================================================================

def _create_fallback_scene_slide(text: str, output_path: str, scene_index: int = 0) -> str:
    """Chỉ dùng cho hàm legacy `produce_short_video` v3 khi caller cũ không truyền ảnh."""
    palettes = [((15, 23, 42), (67, 56, 202)), ((17, 24, 39), (126, 34, 206)), ((6, 78, 59), (13, 148, 136))]
    c1, c2 = palettes[scene_index % len(palettes)]
    y_ratio = np.linspace(0.0, 1.0, 1920, dtype=np.float32)[:, None]
    arr = np.zeros((1920, 1080, 3), dtype=np.uint8)
    for ch in range(3):
        arr[:, :, ch] = np.clip(c1[ch] * (1 - y_ratio) + c2[ch] * y_ratio, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    img.save(output_path, "JPEG", quality=92)
    return output_path


def produce_short_video(
    post_id: int,
    script_scenes: Optional[List[Dict[str, Any]]] = None,
    base_text: str = "",
    aspect_ratio: str = "9:16",
    voice_id: str = "female_warm",
    voice_speed: float = 1.0,
    bgm_path: Optional[str] = None,
    bgm_volume: float = 0.18,
    require_real_media: bool = False,
) -> Dict[str, Any]:
    """
    [Tương thích ngược v3.0 + hỗ trợ v3.1]
    - Nếu các cảnh đã có ảnh/clip thật -> dựng bằng `assemble_video_project` (Ken Burns + phụ đề an toàn + TTS đa adapter).
    - Nếu gọi theo hợp đồng cũ không có ảnh và `require_real_media=False` -> dùng nền gradient tối giản kèm cảnh báo
      `used_fallback_backdrop: True` (không chặn các test cũ v3).
    """
    if not script_scenes:
        script_scenes = generate_video_script(post_title="", post_content=base_text, target_duration_sec=15)

    used_fallback = False
    prepared: List[Dict[str, Any]] = []
    for idx, sc in enumerate(script_scenes):
        sc_copy = dict(sc)
        sc_copy.setdefault("scene_id", f"sc_{idx + 1}")
        sc_copy.setdefault("scene_index", idx + 1)
        mp = sc_copy.get("media_path") or sc_copy.get("image_path")
        if (not mp or not os.path.exists(str(mp))) and not require_real_media:
            slide_p = os.path.join(TEMP_DIR, f"legacy_slide_{post_id}_{idx}.jpg")
            _create_fallback_scene_slide(sc_copy.get("visual_text") or "", slide_p, idx)
            sc_copy["media_path"] = slide_p
            sc_copy["media_type"] = "image"
            used_fallback = True
        prepared.append(sc_copy)

    res = assemble_video_project(
        project_key=str(post_id),
        scenes=prepared,
        aspect_ratio=aspect_ratio,
        voice_id=voice_id,
        voice_speed=voice_speed,
        enable_tts=(os.getenv("TESTING") != "1"),
        bgm_path=bgm_path,
        bgm_volume=bgm_volume,
        burn_subtitles=True,
        require_real_media=require_real_media,
    )
    res["post_id"] = post_id
    res["used_fallback_backdrop"] = used_fallback
    return res
