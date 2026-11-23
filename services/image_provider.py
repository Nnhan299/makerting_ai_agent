"""
services/image_provider.py — Kiến trúc đa tầng cho AI Image Generator (AuraAI v3.1).

Bao gồm:
- BaseImageProvider (Lớp trừu tượng)
- GeminiImageProvider (Adapter thật gọi Google AI Studio REST API: gemini-3.1-flash-image / gemini-2.5-flash-image)
- OpenAIImageProvider (Adapter thật gọi OpenAI Images API: gpt-image-1 / dall-e-3)
- CompositeImageAdapter (Quy trình composite bảo toàn 100% bao bì & nhãn mác sản phẩm thật;
  dùng AI tạo bối cảnh khi provider sẵn sàng, hoặc fallback Studio Pillow minh bạch ai_generated=False)
- GraphicPosterAdapter (Poster đồ họa Pillow có gắn nhãn minh bạch ai_generated=False)
- ImageGenerationManager (Điều phối provider, retry/backoff, concurrency limit, cancel job, status)

LƯU Ý QUY TẮC A3.8: Không chứa Mock/Stub ở production path. MockImageProvider nằm riêng trong tests/mock_image_provider.py.
"""

import os
import io
import time
import math
import base64
import hashlib
import logging
import threading
from abc import ABC, abstractmethod
from collections import deque
from typing import Dict, Any, List, Optional, Tuple, Union
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

logger = logging.getLogger("ImageProvider")

MEDIA_ROOT = os.getenv("MEDIA_DIR", "media")
GENERATED_IMAGES_DIR = os.path.join(MEDIA_ROOT, "generated_images")
PRODUCTS_DIR = os.path.join(MEDIA_ROOT, "products")
os.makedirs(GENERATED_IMAGES_DIR, exist_ok=True)
os.makedirs(PRODUCTS_DIR, exist_ok=True)


# ===================================================================
# EXCEPTIONS CHUẨN HÓA (MINH BẠCH CẤU HÌNH / QUOTA / HỦY JOB)
# ===================================================================

class ImageProviderError(Exception):
    """Lỗi chung từ Image Provider."""
    def __init__(self, message: str, code: str = "PROVIDER_ERROR", provider: str = "unknown", http_status: int = 502):
        super().__init__(message)
        self.message = message
        self.code = code
        self.provider = provider
        self.http_status = http_status


class ProviderNotConfiguredError(ImageProviderError):
    """Chưa cấu hình biến môi trường API Key cho provider."""
    def __init__(self, provider: str, env_var: str, message: Optional[str] = None):
        msg = message or f"Chưa cấu hình biến môi trường {env_var} cho provider {provider}."
        super().__init__(msg, code="NOT_CONFIGURED", provider=provider, http_status=503)
        self.env_var = env_var


class ProviderQuotaError(ImageProviderError):
    """Provider trả về HTTP 429 (hết quota / Free Tier limit=0)."""
    def __init__(self, provider: str, message: str, is_free_tier_zero: bool = False, retry_after: Optional[int] = None):
        super().__init__(message, code="QUOTA_EXCEEDED_429", provider=provider, http_status=429)
        self.is_free_tier_zero = is_free_tier_zero
        self.retry_after = retry_after


class JobCancelledError(ImageProviderError):
    """Tác vụ sinh ảnh đã bị hủy theo yêu cầu người dùng."""
    def __init__(self, job_id: Optional[int] = None):
        super().__init__(f"Tác vụ sinh ảnh #{job_id} đã được hủy.", code="JOB_CANCELLED", provider="manager", http_status=499)


# ===================================================================
# DANH MỤC ĐA NGÀNH, PHONG CÁCH, MỤC TIÊU, GÓC CHỤP, NHÂN VẬT
# ===================================================================

ASPECT_RATIO_MAP: Dict[str, Tuple[int, int]] = {
    "1:1": (1080, 1080),    # Vuông (Facebook / Instagram Feed)
    "4:5": (1080, 1350),    # Instagram Portrait
    "3:4": (1080, 1440),    # E-commerce Catalog / Shopee / Lazada
    "9:16": (1080, 1920),   # TikTok / Reels / Story
    "16:9": (1920, 1080),   # YouTube Banner / Landscape Ad
}

INDUSTRY_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "cosmetics",
        "name": "Mỹ phẩm & Chăm sóc da",
        "default_setting": "Bục đá travertine sáng, giọt sương mai và ánh nắng xuyên rèm",
        "default_style": "skincare_glow",
        "compliance_note": "Không dùng cam kết tuyệt đối 100%, không dùng ngôn ngữ điều trị y tế; ảnh Before/After bắt buộc có dữ liệu thật."
    },
    {
        "id": "fashion",
        "name": "Thời trang & Dệt may",
        "default_setting": "Không gian studio editorial tối giản với ánh sáng tự nhiên sắc nét",
        "default_style": "fashion_lookbook",
        "compliance_note": "Đảm bảo quyền sử dụng hình ảnh người mẫu tham chiếu nếu có."
    },
    {
        "id": "electronics",
        "name": "Điện tử & Công nghệ",
        "default_setting": "Mặt bàn nhám dark metallic, ánh sáng rim-light xanh/vàng sắc nét",
        "default_style": "tech_showcase",
        "compliance_note": "Thông số kỹ thuật hiển thị (nếu bật text) phải đúng sự thật và có tài liệu kiểm chứng."
    },
    {
        "id": "fnb",
        "name": "Ẩm thực & Đồ uống (F&B)",
        "default_setting": "Bàn gỗ ấm áp, ánh sáng cửa sổ tự nhiên, nguyên liệu tươi bày trí tinh tế",
        "default_style": "food_styling_appetizing",
        "compliance_note": "Hình ảnh món ăn/đồ uống phản ánh trung thực khẩu phần thực tế."
    },
    {
        "id": "general",
        "name": "Đa ngành / Tiêu dùng tổng hợp",
        "default_setting": "Bục bệ studio tối giản, ánh sáng khuếch tán mềm mại",
        "default_style": "studio_minimal",
        "compliance_note": "Tuân thủ Luật Quảng cáo Việt Nam: tránh từ so sánh nhất thiếu chứng cứ."
    },
]

IMAGE_OBJECTIVES: List[Dict[str, str]] = [
    {"id": "product_showcase", "name": "Giới thiệu sản phẩm", "prompt_hint": "clean hero product focus, crisp commercial appeal"},
    {"id": "brand_awareness", "name": "Nhận diện thương hiệu", "prompt_hint": "iconic editorial brand aesthetic, memorable visual mood"},
    {"id": "conversion", "name": "Chuyển đổi (Conversion)", "prompt_hint": "high-trust commercial photography, clear focal point, clean negative space"},
    {"id": "launch", "name": "Ra mắt sản phẩm mới", "prompt_hint": "dramatic unveiling studio lighting, premium debut atmosphere"},
    {"id": "promotion", "name": "Khuyến mãi / Ưu đãi", "prompt_hint": "vibrant energetic composition with clean corner negative space"},
    {"id": "engagement", "name": "Tương tác mạng xã hội", "prompt_hint": "relatable scroll-stopping social visual, authentic natural lighting"},
    {"id": "education", "name": "Giáo dục khách hàng", "prompt_hint": "clear informative layout, ingredient/feature visual storytelling"},
    {"id": "retargeting", "name": "Retargeting / Nhắc nhớ", "prompt_hint": "close-up confidence-building product texture and quality details"},
    {"id": "viral", "name": "Lan truyền (Viral)", "prompt_hint": "bold eye-catching creative art direction, unexpected visual contrast"},
]

STYLE_PRESETS: Dict[str, Dict[str, Any]] = {
    # --- Nhóm Product Photography (Chung đa ngành) ---
    "studio_minimal": {
        "name": "Product Studio Tối giản",
        "group": "Product Photography",
        "industries": ["all"],
        "description": "Nền bục bệ tối giản, ánh sáng studio mềm mại, tôn vinh hình khối sản phẩm",
        "colors": [(248, 249, 250), (226, 232, 240), (203, 213, 225)],
        "lighting": "soft_diffused",
        "prompt_keywords": "minimalist studio podium, soft diffused key light, subtle architectural shadows, clean neutral tone",
    },
    "material_surface": {
        "name": "Vật liệu Tự nhiên (Đá/Gỗ/Kính)",
        "group": "Product Photography",
        "industries": ["all"],
        "description": "Bề mặt đá travertine, gỗ ấm hoặc kính mờ tạo chiều sâu sang trọng",
        "colors": [(245, 240, 232), (225, 214, 199), (196, 181, 163)],
        "lighting": "directional_warm",
        "prompt_keywords": "textured travertine stone plinth, natural matte surface, warm directional studio sunlight",
    },
    # --- Nhóm Lifestyle (Chung đa ngành) ---
    "lifestyle_nature": {
        "name": "Lifestyle Thiên nhiên & Botanical",
        "group": "Lifestyle",
        "industries": ["all"],
        "description": "Bối cảnh ánh nắng qua rèm, bóng lá nhiệt đới, tone màu organic ấm áp",
        "colors": [(240, 245, 235), (218, 232, 214), (180, 204, 175)],
        "lighting": "natural_golden_hour",
        "prompt_keywords": "dappled sunlight through botanical leaves, warm organic golden hour atmosphere, airy lifestyle setting",
    },
    "lifestyle_home": {
        "name": "Lifestyle Đời thường Tinh tế",
        "group": "Lifestyle",
        "industries": ["all"],
        "description": "Không gian bàn trang điểm / phòng khách sáng tự nhiên, gần gũi thực tế",
        "colors": [(250, 246, 240), (236, 226, 214), (216, 200, 184)],
        "lighting": "window_daylight",
        "prompt_keywords": "sunlit modern interior tabletop, soft window daylight, authentic lived-in luxury aesthetic",
    },
    # --- Nhóm Social Creative (Chung đa ngành) ---
    "social_punchy": {
        "name": "Social Creative TikTok / IG Native",
        "group": "Social Creative",
        "industries": ["all"],
        "description": "Màu sắc nổi bật, tương phản hiện đại, thu hút mắt khi lướt feed",
        "colors": [(237, 233, 254), (196, 181, 253), (139, 92, 246)],
        "lighting": "punchy_vibrant",
        "prompt_keywords": "vibrant modern social media creative backdrop, crisp color blocking, energetic studio lighting",
    },
    "ugc_authentic": {
        "name": "UGC / Influencer Đời thực",
        "group": "Social Creative",
        "industries": ["all"],
        "description": "Ánh sáng tự nhiên chân thực kiểu chụp review thực tế, tăng độ tin cậy",
        "colors": [(246, 244, 240), (232, 228, 222), (212, 206, 198)],
        "lighting": "natural_ambient",
        "prompt_keywords": "authentic candid UGC product photography, natural indoor daylight, unforced editorial realism",
    },
    # --- Nhóm Creative Advertising (Chung đa ngành) ---
    "luxury_dark": {
        "name": "Luxury Cinematic Tối sang",
        "group": "Creative Advertising",
        "industries": ["all"],
        "description": "Nền tối huyền bí, viền sáng rim-light vàng gold kim loại cao cấp",
        "colors": [(15, 23, 42), (30, 41, 59), (51, 65, 85)],
        "accent": (212, 175, 55),
        "lighting": "cinematic_rim",
        "prompt_keywords": "dark obsidian luxury studio, dramatic golden rim lighting, moody high-end commercial reflection",
    },
    "creative_conceptual": {
        "name": "Creative Conceptual Nghệ thuật",
        "group": "Creative Advertising",
        "industries": ["all"],
        "description": "Bố cục ý tưởng thị giác ấn tượng, khối hình học, ánh sáng điện ảnh",
        "colors": [(224, 231, 255), (165, 180, 252), (99, 102, 241)],
        "lighting": "sculpted_editorial",
        "prompt_keywords": "conceptual advertising art direction, sculptural geometric podiums, dramatic editorial color harmony",
    },
    # --- Preset chuyên biệt: Mỹ phẩm & Chăm sóc da ---
    "skincare_glow": {
        "name": "Beauty Editorial Thủy tinh Glow",
        "group": "Preset Mỹ phẩm",
        "industries": ["cosmetics"],
        "description": "Gợn sóng nước trong vắt, giọt sương mai, phản chiếu thủy tinh căng mọng",
        "colors": [(240, 249, 255), (224, 242, 254), (186, 230, 253)],
        "lighting": "water_caustics_soft",
        "prompt_keywords": "crystal clear water ripples, glass caustic reflections, luminous clean beauty editorial backdrop",
    },
    "clean_beauty": {
        "name": "Clean Beauty Dược mỹ phẩm",
        "group": "Preset Mỹ phẩm",
        "industries": ["cosmetics"],
        "description": "Tối giản y khoa tinh khiết, sắc trắng bạc hà / xanh dịu, cảm giác an toàn da liễu",
        "colors": [(242, 251, 249), (218, 243, 238), (187, 232, 224)],
        "lighting": "clinical_pure",
        "prompt_keywords": "clean dermatological skincare studio, crisp pure white and soft aqua glass surfaces, pristine hygienic light",
    },
    "skincare_routine": {
        "name": "Skincare Routine Bàn gương sáng",
        "group": "Preset Mỹ phẩm",
        "industries": ["cosmetics"],
        "description": "Góc chăm sóc da buổi sáng với đá cẩm thạch, khăn linen và ánh nắng nhẹ",
        "colors": [(253, 248, 245), (244, 231, 222), (232, 210, 198)],
        "lighting": "morning_soft",
        "prompt_keywords": "serene morning bathroom marble vanity, soft linen texture, warm pastel sunlight",
    },
    "texture_macro": {
        "name": "Ingredient / Texture / Swatch Cận cảnh",
        "group": "Preset Mỹ phẩm",
        "industries": ["cosmetics"],
        "description": "Cận cảnh chất gel / kem / serum sánh mịn cùng vệt swatch và nguyên liệu",
        "colors": [(255, 247, 237), (254, 237, 213), (253, 218, 178)],
        "lighting": "macro_studio",
        "prompt_keywords": "macro cosmetic serum texture smear and glistening droplets, creamy luxury studio lighting",
    },
    "before_after_verified": {
        "name": "Before / After (Chỉ dùng dữ liệu thật)",
        "group": "Preset Mỹ phẩm",
        "industries": ["cosmetics"],
        "description": "BẮT BUỘC tải ảnh & tài liệu kiểm chứng thật; nghiêm cấm tạo ảnh trước-sau giả bằng AI",
        "colors": [(248, 250, 252), (226, 232, 240), (203, 213, 225)],
        "lighting": "neutral_documentary",
        "requires_real_data_upload": True,
        "prompt_keywords": "neutral clinical documentary layout backdrop, balanced even lighting",
    },
    # --- Preset chuyên biệt: Thời trang ---
    "fashion_lookbook": {
        "name": "Fashion Lookbook Editorial",
        "group": "Preset Thời trang",
        "industries": ["fashion"],
        "description": "Phông nền tạp chí thời trang hiện đại, độ tương phản thanh lịch",
        "colors": [(244, 244, 245), (228, 228, 231), (161, 161, 170)],
        "lighting": "editorial_strobe",
        "prompt_keywords": "high-fashion magazine lookbook cyclorama backdrop, soft sculptural strobe lighting",
    },
    # --- Preset chuyên biệt: Điện tử & Công nghệ ---
    "tech_showcase": {
        "name": "Tech Flagship Dark Metallic",
        "group": "Preset Điện tử",
        "industries": ["electronics"],
        "description": "Không gian kim loại mờ dark-tech, ánh sáng cạnh sắc nét chuẩn flagship",
        "colors": [(15, 23, 42), (30, 58, 138), (15, 23, 42)],
        "accent": (56, 189, 248),
        "lighting": "precision_rim",
        "prompt_keywords": "sleek brushed dark anodized aluminum studio stage, crisp cyan and silver precision rim lighting",
    },
    # --- Preset chuyên biệt: Ẩm thực (F&B) ---
    "food_styling_appetizing": {
        "name": "Food Styling Tự nhiên Hấp dẫn",
        "group": "Preset Ẩm thực",
        "industries": ["fnb"],
        "description": "Mặt gỗ thủ công, ánh sáng nghiêng làm nổi bật độ tươi ngon món ăn/đồ uống",
        "colors": [(254, 243, 199), (245, 208, 154), (217, 155, 98)],
        "lighting": "warm_side_light",
        "prompt_keywords": "artisanal wooden dining table, warm directional side sunlight, appetizing culinary editorial backdrop",
    },
}

CHARACTER_OPTIONS: List[Dict[str, str]] = [
    {"id": "none", "name": "Không người (Chỉ sản phẩm)", "prompt_hint": "no people, product-only still life"},
    {"id": "hands", "name": "Bàn tay tương tác sản phẩm", "prompt_hint": "natural graceful hands presenting the product"},
    {"id": "model", "name": "Người mẫu thương mại", "prompt_hint": "commercial editorial model interacting naturally with product"},
    {"id": "kol", "name": "KOL / Creator review", "prompt_hint": "relatable content creator lifestyle frame"},
    {"id": "customer", "name": "Khách hàng trải nghiệm", "prompt_hint": "authentic everyday customer lifestyle scene"},
]

COMPOSITION_OPTIONS: List[Dict[str, str]] = [
    {"id": "close_up", "name": "Cận cảnh (Close-up)", "prompt_hint": "close-up hero framing"},
    {"id": "medium", "name": "Trung cảnh (Medium shot)", "prompt_hint": "balanced medium shot framing"},
    {"id": "wide", "name": "Toàn cảnh bối cảnh (Wide)", "prompt_hint": "wide environmental lifestyle shot"},
    {"id": "top_down", "name": "Từ trên xuống (Top-down)", "prompt_hint": "90-degree overhead top-down angle"},
    {"id": "flat_lay", "name": "Flat Lay sắp đặt", "prompt_hint": "curated editorial flat lay arrangement"},
    {"id": "macro", "name": "Siêu cận chất liệu (Macro)", "prompt_hint": "extreme macro detail photography, shallow depth of field"},
    {"id": "rule_of_thirds", "name": "Quy tắc 1/3 (Rule of Thirds)", "prompt_hint": "rule of thirds asymmetrical balance"},
    {"id": "negative_space", "name": "Chừa khoảng trống (Negative Space)", "prompt_hint": "generous clean negative space for campaign layout"},
]


def get_dimensions(aspect_ratio: str) -> Tuple[int, int]:
    return ASPECT_RATIO_MAP.get(aspect_ratio, (1080, 1080))


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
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


def build_commercial_prompt(options: Dict[str, Any], backdrop_only: bool = False) -> Tuple[str, str]:
    """
    Tổng hợp toàn bộ lựa chọn Cơ bản + Nâng cao thành prompt ảnh thương mại chuẩn.
    Nếu user đã tự chỉnh sửa prompt ở Bước 2 (`custom_prompt` / `prompt`), ưu tiên sử dụng prompt đó.
    """
    custom_prompt = (options.get("prompt") or options.get("custom_prompt") or "").strip()
    custom_neg = (options.get("negative_prompt") or "").strip()

    style_ids: List[str] = []
    if isinstance(options.get("style_presets"), list) and options["style_presets"]:
        style_ids = [s for s in options["style_presets"] if s in STYLE_PRESETS]
    if not style_ids:
        style_ids = [options.get("style_preset") or "studio_minimal"]

    style_phrases = [STYLE_PRESETS[s]["prompt_keywords"] for s in style_ids if s in STYLE_PRESETS]
    style_desc = "; ".join(style_phrases) if style_phrases else "minimalist commercial studio lighting"

    product_name = options.get("product_name") or "commercial product"
    brand_name = options.get("brand_name") or ""
    industry = options.get("industry") or options.get("category") or "general"
    setting = (options.get("setting") or "").strip()
    objective_id = options.get("objective") or "product_showcase"
    obj_hint = next((o["prompt_hint"] for o in IMAGE_OBJECTIVES if o["id"] == objective_id), "hero commercial photography")

    comp_id = options.get("composition") or "close_up"
    comp_hint = next((c["prompt_hint"] for c in COMPOSITION_OPTIONS if c["id"] == comp_id), "balanced studio framing")

    char_id = options.get("character") or "none"
    char_hint = next((c["prompt_hint"] for c in CHARACTER_OPTIONS if c["id"] == char_id), "no people")
    char_details = (options.get("character_details") or "").strip()
    if char_id != "none" and char_details:
        char_hint = f"{char_hint} ({char_details})"

    aspect_ratio = options.get("aspect_ratio") or "1:1"
    seed_index = int(options.get("seed_index", 0))
    variation_angles = [
        "front-center hero perspective with gentle side glow",
        "slight 15-degree dynamic perspective with soft backlit rim",
        "airy editorial framing with organic diffused shadows",
        "rich studio depth of field with subtle reflective highlight",
    ]
    var_hint = variation_angles[seed_index % len(variation_angles)]

    if backdrop_only:
        base = (
            f"Empty commercial photography studio backdrop and podium stage for {industry} product ({product_name}). "
            f"Style: {style_desc}. "
            + (f"Setting: {setting}. " if setting else "")
            + f"Composition: {comp_hint}, {var_hint}. "
            f"Empty center podium surface ready for product compositing, NO bottles, NO products, NO text, NO logos, NO watermark. "
            f"Photorealistic 8k commercial photography, aspect ratio {aspect_ratio}."
        )
        if custom_prompt:
            base = f"{custom_prompt}. IMPORTANT: Keep the center podium completely EMPTY without drawing any product bottle or text so the real product can be composited cleanly. Variation: {var_hint}."
    else:
        if custom_prompt:
            base = f"{custom_prompt}. Variation: {var_hint}. Aspect ratio {aspect_ratio}. No text or watermark."
        else:
            brand_part = f"by {brand_name} " if brand_name else ""
            base = (
                f"High-end commercial advertising photograph of {product_name} {brand_part}({industry}). "
                f"Objective: {obj_hint}. "
                f"Style & Lighting: {style_desc}. "
                + (f"Setting: {setting}. " if setting else "")
                + f"Composition: {comp_hint}, {var_hint}. "
                f"Subject/Character: {char_hint}. "
                f"Ultra-sharp photorealistic commercial quality, aspect ratio {aspect_ratio}, clean image with NO embedded text."
            )

    default_neg = (
        "blurry, low quality, distorted label, misspelled text, watermark, signature, "
        "fake before-after, deformed hands, artificial plastic sheen, noisy artifacts"
    )
    neg_prompt = custom_neg or default_neg
    return base, neg_prompt


def _encode_image_b64(file_path: str, max_side: int = 1024) -> Tuple[str, str]:
    """Đọc ảnh local, resize nhẹ nếu cần và mã hóa base64 PNG để gửi tới provider."""
    with Image.open(file_path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii"), "image/png"


def extract_product_cutout(prod_img: Image.Image) -> Image.Image:
    """
    Tách nền thông minh đa tầng cho ảnh sản phẩm thật mà KHÔNG làm biến dạng bất kỳ pixel nào
    bên trong bao bì / nhãn mác sản phẩm:
    - Tầng 1: Nếu ảnh đã có kênh alpha (PNG trong suốt): giữ nguyên 100% pixel và alpha.
    - Tầng 2: Nếu cài đặt `rembg` (U2-Net / BiRefNet cục bộ) và không ở TESTING=1:
      dùng ML segmentation tách nền cả bối cảnh phức tạp, giữ nguyên 100% RGB gốc vùng tiền cảnh.
    - Tầng 3 (Fallback nâng cao không cần GPU): lấy mẫu toàn bộ chu vi 4 cạnh với ngưỡng
      thích ứng MAD (xử lý được nền studio có bóng nhẹ/gradient tới std <= 48) + BFS flood-fill.
    """
    rgba = prod_img.convert("RGBA")
    arr = np.array(rgba)
    alpha = arr[:, :, 3]

    # Tầng 1: Ảnh đã có vùng trong suốt đáng kể (>2% pixel alpha < 250) -> giữ nguyên cutout gốc
    transparent_ratio = float(np.mean(alpha < 250))
    if transparent_ratio > 0.02:
        return rgba

    h, w, _ = arr.shape
    if h < 8 or w < 8:
        return rgba

    # Tầng 2: Thử ML segmentation (`rembg`) nếu môi trường có cài đặt
    if os.getenv("TESTING") != "1" and os.getenv("DISABLE_REMBG") != "1":
        try:
            from rembg import remove as rembg_remove  # type: ignore
            buf_in = io.BytesIO()
            rgba.save(buf_in, format="PNG")
            out_bytes = rembg_remove(buf_in.getvalue())
            ml_img = Image.open(io.BytesIO(out_bytes)).convert("RGBA")
            ml_arr = np.array(ml_img)
            ml_alpha = ml_arr[:, :, 3]
            fg_ratio = float(np.mean(ml_alpha > 200))
            if 0.03 <= fg_ratio <= 0.94:
                # Bảo toàn 100% RGB gốc trên vùng tiền cảnh (chỉ lấy alpha mask từ ML)
                combined = arr.copy()
                combined[:, :, 3] = np.where(ml_alpha > 200, 255, ml_alpha)
                out_ml = Image.fromarray(combined, mode="RGBA")
                bbox = out_ml.getbbox()
                return out_ml.crop(bbox) if bbox else out_ml
        except Exception:
            pass

    # Tầng 3: Lấy mẫu toàn bộ chu vi 4 cạnh (border sampling + ngưỡng thích ứng MAD)
    border_pixels = np.concatenate([
        arr[0, :, :3],
        arr[h - 1, :, :3],
        arr[:, 0, :3],
        arr[:, w - 1, :3],
    ], axis=0).astype(np.float32)

    border_std = float(np.mean(np.std(border_pixels, axis=0)))
    if border_std > 48.0:
        # Bối cảnh thực tế quá phức tạp và chưa cài rembg -> giữ nguyên ảnh gốc tránh cắt phạm bao bì
        return rgba

    bg_color = np.median(border_pixels, axis=0)
    border_dists = np.sqrt(np.sum((border_pixels - bg_color) ** 2, axis=1))
    mad_tol = float(np.percentile(border_dists, 80)) + 16.0
    threshold = max(34.0, min(58.0, mad_tol))

    rgb = arr[:, :, :3].astype(np.float32)
    dist = np.sqrt(np.sum((rgb - bg_color) ** 2, axis=2))
    bg_mask_candidate = dist < threshold

    # Flood-fill BFS từ 4 cạnh viền để KHÔNG bao giờ xóa màu trắng bên trong nhãn chai
    visited = np.zeros((h, w), dtype=bool)
    queue: deque = deque()

    for x in range(w):
        if bg_mask_candidate[0, x]:
            visited[0, x] = True
            queue.append((0, x))
        if bg_mask_candidate[h - 1, x] and not visited[h - 1, x]:
            visited[h - 1, x] = True
            queue.append((h - 1, x))
    for y in range(h):
        if bg_mask_candidate[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            queue.append((y, 0))
        if bg_mask_candidate[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            queue.append((y, w - 1))

    while queue:
        cy, cx = queue.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and bg_mask_candidate[ny, nx]:
                visited[ny, nx] = True
                queue.append((ny, nx))

    bg_ratio = float(np.mean(visited))
    if bg_ratio < 0.01 or bg_ratio > 0.92:
        return rgba

    new_arr = arr.copy()
    new_arr[visited, 3] = 0

    # Làm mịn nhẹ 1px ở đường biên alpha nhưng giữ vùng bên trong hoàn toàn opaque (255)
    alpha_img = Image.fromarray(new_arr[:, :, 3], mode="L").filter(ImageFilter.GaussianBlur(radius=0.8))
    inner_alpha = np.array(alpha_img)
    inner_alpha[~visited] = 255
    new_arr[:, :, 3] = inner_alpha

    out = Image.fromarray(new_arr, mode="RGBA")
    bbox = out.getbbox()
    return out.crop(bbox) if bbox else out


def _wrap_pillow_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 2) -> List[str]:
    """Tự động xuống dòng theo chiều rộng pixel thực tế cho văn bản tiếng Việt."""
    words = (text or "").strip().split()
    if not words:
        return []
    lines: List[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = f"{cur} {w}"
        bb = draw.textbbox((0, 0), cand, font=font)
        if (bb[2] - bb[0]) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines - 1:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines


def _render_text_overlays_pillow(
    canvas: Image.Image,
    badge_text: str = "",
    slogan_text: str = "",
    cta_text: str = "",
    brand_logo_path: Optional[str] = None,
    accent_rgba: Tuple[int, int, int, int] = (79, 70, 229, 235),
) -> Image.Image:
    """Chèn văn bản thương hiệu đa dòng (auto-wrap) + logo PNG tùy chọn bằng Pillow sắc nét tiếng Việt."""
    width, height = canvas.size
    text_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    t_draw = ImageDraw.Draw(text_layer)

    # Logo thương hiệu PNG góc trên bên phải (nếu người dùng cung cấp)
    if brand_logo_path and os.path.isfile(brand_logo_path):
        try:
            with Image.open(brand_logo_path) as logo_raw:
                logo_im = logo_raw.convert("RGBA")
                max_lw = int(width * 0.16)
                max_lh = int(height * 0.10)
                logo_im.thumbnail((max_lw, max_lh), Image.Resampling.LANCZOS)
                lx = width - logo_im.width - int(width * 0.05)
                ly = int(height * 0.045)
                text_layer.paste(logo_im, (lx, ly), logo_im)
        except Exception:
            pass

    if badge_text:
        font_badge = _load_font(max(22, int(width * 0.024)), bold=True)
        txt = badge_text.strip()[:60]
        max_bw = int(width * 0.65)
        b_lines = _wrap_pillow_lines(t_draw, txt, font_badge, max_bw, max_lines=1)
        if b_lines:
            line = b_lines[0]
            bbox = t_draw.textbbox((0, 0), line, font=font_badge)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            bx, by = int(width * 0.05), int(height * 0.045)
            pad_x, pad_y = 24, 12
            bw = min(tw + pad_x * 2, width - bx * 2)
            bh = th + pad_y * 2
            t_draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=bh // 2, fill=(15, 23, 42, 215))
            t_draw.text((bx + pad_x, by + pad_y - 2), line, fill=(255, 255, 255, 255), font=font_badge)

    if slogan_text:
        font_slogan = _load_font(max(26, int(width * 0.030)), bold=True)
        max_sw = int(width * 0.84)
        s_lines = _wrap_pillow_lines(t_draw, slogan_text.strip()[:120], font_slogan, max_sw, max_lines=2)
        if s_lines:
            line_h = int(max(26, int(width * 0.030)) * 1.28)
            box_h = len(s_lines) * line_h + 24
            widths = [t_draw.textbbox((0, 0), ln, font=font_slogan)[2] for ln in s_lines]
            box_w = min(max(widths) + 48, int(width * 0.90))
            sx = (width - box_w) // 2
            sy = int(height * (0.78 if cta_text else 0.83))
            t_draw.rounded_rectangle([sx, sy, sx + box_w, sy + box_h], radius=16, fill=(15, 23, 42, 195))
            for idx_l, ln in enumerate(s_lines):
                lw = t_draw.textbbox((0, 0), ln, font=font_slogan)[2]
                tx = (width - lw) // 2
                ty = sy + 12 + idx_l * line_h
                t_draw.text((tx + 1, ty + 1), ln, fill=(0, 0, 0, 140), font=font_slogan)
                t_draw.text((tx, ty), ln, fill=(255, 255, 255, 255), font=font_slogan)

    if cta_text:
        font_cta = _load_font(max(22, int(width * 0.022)), bold=True)
        txt = cta_text.strip()[:40]
        bbox = t_draw.textbbox((0, 0), txt, font=font_cta)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        cx = max(40, width - tw - int(width * 0.07))
        cy = int(height * 0.90)
        t_draw.rounded_rectangle([cx - 22, cy - 10, cx + tw + 22, cy + th + 14], radius=14, fill=accent_rgba)
        t_draw.text((cx, cy), txt, fill=(255, 255, 255, 255), font=font_cta)

    return Image.alpha_composite(canvas.convert("RGBA"), text_layer)


# ===================================================================
# 1. BASE IMAGE PROVIDER (Lớp trừu tượng)
# ===================================================================

class BaseImageProvider(ABC):
    """Lớp cơ sở trừu tượng cho tất cả Image Providers trong AuraAI v3.1."""

    provider_id: str = "base"
    cost_per_image_usd: float = 0.0

    def is_configured(self) -> bool:
        return True

    def get_status(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_id,
            "configured": self.is_configured(),
            "cost_per_image_usd": self.cost_per_image_usd,
        }

    @abstractmethod
    def generate(self, options: Dict[str, Any]) -> Dict[str, Any]:
        """Sinh 1 ảnh và trả về dict chuẩn hóa."""
        pass


# ===================================================================
# 2. GEMINI IMAGE PROVIDER (Adapter THẬT gọi Google AI Studio REST API)
# ===================================================================

class GeminiImageProvider(BaseImageProvider):
    """
    Adapter thật gọi Google Gemini Native Image Generation qua REST API v1beta.
    Hỗ trợ:
    - Model cấu hình qua GEMINI_IMAGE_MODEL (mặc định: gemini-3.1-flash-image)
    - Chuỗi fallback model: gemini-3.1-flash-image -> gemini-2.5-flash-image -> gemini-3-pro-image
    - Text-to-image và Image-to-image (truyền ảnh tham chiếu qua inlineData)
    - Exponential backoff retry, timeout, phát hiện chính xác lỗi HTTP 429 (kể cả Free Tier limit=0)
    """

    provider_id = "gemini_image"
    cost_per_image_usd = 0.039

    def __init__(self):
        self.timeout_sec = int(os.getenv("IMAGE_PROVIDER_TIMEOUT_SEC", "45"))
        self.max_retries = int(os.getenv("IMAGE_PROVIDER_MAX_RETRIES", "2"))

    def _get_api_key(self) -> str:
        return os.getenv("GEMINI_API_KEY", "").strip()

    def _get_model_chain(self) -> List[str]:
        primary = os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image").strip()
        defaults = ["gemini-3.1-flash-image", "gemini-2.5-flash-image", "gemini-3-pro-image"]
        chain = [primary] + [m for m in defaults if m != primary]
        return chain

    def is_configured(self) -> bool:
        return bool(self._get_api_key())

    def get_status(self) -> Dict[str, Any]:
        configured = self.is_configured()
        return {
            "provider": self.provider_id,
            "name": "Google Gemini Image (Imagen / Flash Image)",
            "configured": configured,
            "env_var": "GEMINI_API_KEY",
            "model": self._get_model_chain()[0],
            "cost_per_image_usd": self.cost_per_image_usd,
            "ai_generated": True,
            "note": (
                "Đã phát hiện GEMINI_API_KEY. Lưu ý: gói Free Tier Google AI Studio có hạn mức image generation = 0 (HTTP 429); "
                "cần bật Billing (Pay-as-you-go) tại aistudio.google.com để sinh ảnh AI thật."
                if configured
                else "Chưa cấu hình GEMINI_API_KEY trong file .env."
            ),
        }

    def generate(self, options: Dict[str, Any]) -> Dict[str, Any]:
        api_key = self._get_api_key()
        if not api_key:
            raise ProviderNotConfiguredError(
                provider=self.provider_id,
                env_var="GEMINI_API_KEY",
                message="Chưa cấu hình GEMINI_API_KEY. Vui lòng thiết lập biến môi trường GEMINI_API_KEY ở backend."
            )

        aspect_ratio = options.get("aspect_ratio", "1:1")
        width, height = get_dimensions(aspect_ratio)
        seed_index = int(options.get("seed_index", 0))
        post_id = options.get("post_id")
        backdrop_only = bool(options.get("backdrop_only", False))

        prompt, neg_prompt = build_commercial_prompt(options, backdrop_only=backdrop_only)
        full_prompt = f"{prompt}\nAvoid: {neg_prompt}"

        # Chuẩn bị parts (text + ảnh tham chiếu nếu có)
        parts: List[Dict[str, Any]] = []
        for ref_key, ref_label in [
            ("style_reference_path", "Style reference image (match lighting and color mood):"),
            ("layout_reference_path", "Layout composition reference image:"),
            ("model_reference_path", "Authorized model reference image:"),
        ]:
            ref_path = options.get(ref_key)
            if ref_path and os.path.exists(ref_path):
                b64, mime = _encode_image_b64(ref_path)
                parts.append({"text": ref_label})
                parts.append({"inlineData": {"mimeType": mime, "data": b64}})

        # Chế độ thử nghiệm AI vẽ lại sản phẩm (chỉ khi không ở backdrop_only)
        if not backdrop_only and options.get("creative_mode") == "ai_redraw_experimental":
            prod_path = options.get("product_image_path")
            if prod_path and os.path.exists(prod_path):
                b64, mime = _encode_image_b64(prod_path)
                parts.append({"text": "Product reference image (keep exact packaging, shape, brand name and label faithfully):"})
                parts.append({"inlineData": {"mimeType": mime, "data": b64}})

        parts.append({"text": full_prompt})

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "responseModalities": ["IMAGE", "TEXT"],
                "imageConfig": {"aspectRatio": aspect_ratio},
            },
        }

        t0 = time.time()
        last_err: Optional[Exception] = None

        for model_name in self._get_model_chain():
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            for attempt in range(self.max_retries + 1):
                try:
                    resp = requests.post(
                        url,
                        params={"key": api_key},
                        json=payload,
                        timeout=self.timeout_sec,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        cand_parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                        img_part = next((p for p in cand_parts if "inlineData" in p and p["inlineData"].get("data")), None)
                        if not img_part:
                            raise ImageProviderError(
                                f"Model {model_name} trả về HTTP 200 nhưng không có dữ liệu ảnh.",
                                code="EMPTY_IMAGE_RESPONSE",
                                provider=self.provider_id,
                            )

                        raw_bytes = base64.b64decode(img_part["inlineData"]["data"])
                        img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                        # Chuẩn hóa kích thước file đầu ra đúng 100% aspect ratio yêu cầu
                        if img.size != (width, height):
                            img = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)

                        # Chèn chữ bằng Pillow nếu bật (mặc định KHÔNG chèn)
                        if not backdrop_only and options.get("include_text"):
                            img = _render_text_overlays_pillow(
                                img,
                                badge_text=options.get("badge_text") or "",
                                slogan_text=options.get("slogan_text") or "",
                                cta_text=options.get("cta_text") or "",
                            ).convert("RGB")

                        ts = int(time.time() * 1000) % 10000000
                        pid_str = f"p{post_id}" if post_id else f"v{seed_index}"
                        filename = f"gemini_{pid_str}_{ts}_{seed_index}.png"
                        out_path = os.path.join(GENERATED_IMAGES_DIR, filename)
                        img.save(out_path, format="PNG", optimize=True)

                        duration_ms = int((time.time() - t0) * 1000)
                        return {
                            "success": True,
                            "image_url": f"/media/generated_images/{filename}",
                            "file_path": out_path,
                            "width": width,
                            "height": height,
                            "aspect_ratio": aspect_ratio,
                            "ai_generated": True,
                            "provider": self.provider_id,
                            "model": model_name,
                            "prompt_used": prompt,
                            "negative_prompt_used": neg_prompt,
                            "duration_ms": duration_ms,
                            "cost_estimate": self.cost_per_image_usd,
                            "metadata": {
                                "creative_mode": options.get("creative_mode", "ai_direct"),
                                "product_preserved": False,
                                "text_included": bool(options.get("include_text") and any([
                                    options.get("badge_text"), options.get("slogan_text"), options.get("cta_text")
                                ])),
                                "label": f"Ảnh AI ({model_name})",
                            },
                        }

                    elif resp.status_code == 429:
                        err_txt = resp.text[:400]
                        is_zero_limit = "limit: 0" in err_txt or "free_tier" in err_txt.lower()
                        last_err = ProviderQuotaError(
                            provider=self.provider_id,
                            message=(
                                f"Google Gemini Image ({model_name}) chạm giới hạn HTTP 429: "
                                + ("Gói Free Tier hiện có limit=0 cho sinh ảnh AI. Hãy bật Billing tại aistudio.google.com hoặc thêm OPENAI_API_KEY."
                                   if is_zero_limit else "Vượt hạn mức RPM/RPD tạm thời. Vui lòng thử lại sau ít phút.")
                            ),
                            is_free_tier_zero=is_zero_limit,
                        )
                        if is_zero_limit:
                            # Không retry vô ích nếu Free Tier limit=0; thử model kế tiếp
                            break
                        if attempt < self.max_retries:
                            time.sleep(min(2 ** (attempt + 1), 8))
                            continue
                        break

                    elif resp.status_code in (500, 502, 503, 504):
                        last_err = ImageProviderError(
                            f"Gemini Image ({model_name}) lỗi máy chủ HTTP {resp.status_code}.",
                            code=f"HTTP_{resp.status_code}",
                            provider=self.provider_id,
                            http_status=resp.status_code,
                        )
                        if attempt < self.max_retries:
                            time.sleep(min(2 ** attempt, 4))
                            continue
                        break
                    else:
                        last_err = ImageProviderError(
                            f"Gemini Image ({model_name}) trả về HTTP {resp.status_code}: {resp.text[:250]}",
                            code=f"HTTP_{resp.status_code}",
                            provider=self.provider_id,
                            http_status=resp.status_code,
                        )
                        break

                except requests.Timeout:
                    last_err = ImageProviderError(
                        f"Gemini Image ({model_name}) vượt quá timeout {self.timeout_sec}s.",
                        code="TIMEOUT",
                        provider=self.provider_id,
                        http_status=504,
                    )
                    if attempt < self.max_retries:
                        time.sleep(1.5)
                        continue
                    break
                except ImageProviderError as ipe:
                    last_err = ipe
                    break
                except Exception as exc:
                    last_err = ImageProviderError(
                        f"Lỗi kết nối Gemini Image ({model_name}): {exc}",
                        code="NETWORK_ERROR",
                        provider=self.provider_id,
                    )
                    break

        if last_err:
            raise last_err
        raise ImageProviderError("Không thể sinh ảnh từ Gemini Image Provider.", provider=self.provider_id)


# ===================================================================
# 3. OPENAI IMAGE PROVIDER (Adapter THẬT gọi OpenAI Images API)
# ===================================================================

class OpenAIImageProvider(BaseImageProvider):
    """
    Adapter thật gọi OpenAI Images API (gpt-image-1 / dall-e-3) qua OPENAI_API_KEY.
    Sẵn sàng chạy ngay khi người dùng bổ sung OPENAI_API_KEY vào .env.
    """

    provider_id = "openai_image"
    cost_per_image_usd = 0.04

    def __init__(self):
        self.timeout_sec = int(os.getenv("IMAGE_PROVIDER_TIMEOUT_SEC", "60"))
        self.max_retries = int(os.getenv("IMAGE_PROVIDER_MAX_RETRIES", "2"))

    def _get_api_key(self) -> str:
        return os.getenv("OPENAI_API_KEY", "").strip()

    def _get_model(self) -> str:
        return os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1").strip()

    def is_configured(self) -> bool:
        return bool(self._get_api_key())

    def get_status(self) -> Dict[str, Any]:
        configured = self.is_configured()
        return {
            "provider": self.provider_id,
            "name": "OpenAI Images (GPT-Image-1 / DALL-E 3)",
            "configured": configured,
            "env_var": "OPENAI_API_KEY",
            "model": self._get_model(),
            "cost_per_image_usd": self.cost_per_image_usd,
            "ai_generated": True,
            "note": (
                "Đã cấu hình OPENAI_API_KEY — sẵn sàng sinh ảnh thương mại."
                if configured
                else "Chưa cấu hình OPENAI_API_KEY trong file .env."
            ),
        }

    def generate(self, options: Dict[str, Any]) -> Dict[str, Any]:
        api_key = self._get_api_key()
        if not api_key:
            raise ProviderNotConfiguredError(
                provider=self.provider_id,
                env_var="OPENAI_API_KEY",
                message="Chưa cấu hình OPENAI_API_KEY trong file .env."
            )

        aspect_ratio = options.get("aspect_ratio", "1:1")
        width, height = get_dimensions(aspect_ratio)
        seed_index = int(options.get("seed_index", 0))
        post_id = options.get("post_id")
        backdrop_only = bool(options.get("backdrop_only", False))
        model_name = self._get_model()

        prompt, neg_prompt = build_commercial_prompt(options, backdrop_only=backdrop_only)
        full_prompt = f"{prompt} Exclude: {neg_prompt}"

        # Map tỷ lệ sang kích thước native OpenAI hỗ trợ
        size_map = {
            "1:1": "1024x1024",
            "4:5": "1024x1536" if model_name == "gpt-image-1" else "1024x1792",
            "3:4": "1024x1536" if model_name == "gpt-image-1" else "1024x1792",
            "9:16": "1024x1536" if model_name == "gpt-image-1" else "1024x1792",
            "16:9": "1536x1024" if model_name == "gpt-image-1" else "1792x1024",
        }
        payload: Dict[str, Any] = {
            "model": model_name,
            "prompt": full_prompt[:3800],
            "n": 1,
            "size": size_map.get(aspect_ratio, "1024x1024"),
        }
        if model_name != "gpt-image-1":
            payload["response_format"] = "b64_json"

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        t0 = time.time()
        last_err: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            try:
                resp = requests.post(
                    "https://api.openai.com/v1/images/generations",
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_sec,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    item = (data.get("data") or [{}])[0]
                    if item.get("b64_json"):
                        raw_bytes = base64.b64decode(item["b64_json"])
                    elif item.get("url"):
                        raw_bytes = requests.get(item["url"], timeout=30).content
                    else:
                        raise ImageProviderError("OpenAI trả về 200 nhưng không có dữ liệu ảnh.", provider=self.provider_id)

                    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                    if img.size != (width, height):
                        img = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)

                    if not backdrop_only and options.get("include_text"):
                        img = _render_text_overlays_pillow(
                            img,
                            badge_text=options.get("badge_text") or "",
                            slogan_text=options.get("slogan_text") or "",
                            cta_text=options.get("cta_text") or "",
                        ).convert("RGB")

                    ts = int(time.time() * 1000) % 10000000
                    pid_str = f"p{post_id}" if post_id else f"v{seed_index}"
                    filename = f"openai_{pid_str}_{ts}_{seed_index}.png"
                    out_path = os.path.join(GENERATED_IMAGES_DIR, filename)
                    img.save(out_path, format="PNG", optimize=True)

                    duration_ms = int((time.time() - t0) * 1000)
                    return {
                        "success": True,
                        "image_url": f"/media/generated_images/{filename}",
                        "file_path": out_path,
                        "width": width,
                        "height": height,
                        "aspect_ratio": aspect_ratio,
                        "ai_generated": True,
                        "provider": self.provider_id,
                        "model": model_name,
                        "prompt_used": prompt,
                        "negative_prompt_used": neg_prompt,
                        "duration_ms": duration_ms,
                        "cost_estimate": self.cost_per_image_usd,
                        "metadata": {
                            "creative_mode": options.get("creative_mode", "ai_direct"),
                            "product_preserved": False,
                            "text_included": bool(options.get("include_text") and any([
                                options.get("badge_text"), options.get("slogan_text"), options.get("cta_text")
                            ])),
                            "label": f"Ảnh AI ({model_name})",
                        },
                    }
                elif resp.status_code == 429:
                    last_err = ProviderQuotaError(
                        provider=self.provider_id,
                        message=f"OpenAI Images chạm giới hạn HTTP 429: {resp.text[:250]}",
                    )
                    if attempt < self.max_retries:
                        time.sleep(min(2 ** (attempt + 1), 8))
                        continue
                    break
                else:
                    last_err = ImageProviderError(
                        f"OpenAI Images trả về HTTP {resp.status_code}: {resp.text[:250]}",
                        code=f"HTTP_{resp.status_code}",
                        provider=self.provider_id,
                        http_status=resp.status_code,
                    )
                    break
            except requests.Timeout:
                last_err = ImageProviderError(
                    f"OpenAI Images vượt timeout {self.timeout_sec}s.",
                    code="TIMEOUT",
                    provider=self.provider_id,
                    http_status=504,
                )
                if attempt < self.max_retries:
                    time.sleep(1.5)
                    continue
                break
            except ImageProviderError as ipe:
                last_err = ipe
                break
            except Exception as exc:
                last_err = ImageProviderError(f"Lỗi kết nối OpenAI Images: {exc}", provider=self.provider_id)
                break

        raise last_err or ImageProviderError("OpenAI Image generation failed.", provider=self.provider_id)


# ===================================================================
# 3B. CLOUDFLARE WORKERS AI — FLUX.1 SCHNELL (MIỄN PHÍ 10.000 NEURONS/NGÀY)
# ===================================================================

class CloudflareFluxImageProvider(BaseImageProvider):
    """
    Adapter thật gọi Cloudflare Workers AI REST API với mô hình Black Forest Labs FLUX.1-schnell
    (`@cf/black-forest-labs/flux-1-schnell`).
    - Miễn phí 10.000 Neurons/ngày (reset 00:00 UTC), không cần thẻ tín dụng.
    - Cấu hình qua biến môi trường: CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN, CLOUDFLARE_IMAGE_MODEL.
    - Retry có backoff, timeout, xử lý 429, chuẩn hóa kích thước đầu ra đúng 100% aspect ratio.
    """

    provider_id = "cloudflare_flux"
    cost_per_image_usd = 0.0

    def __init__(self):
        self.timeout_sec = int(os.getenv("IMAGE_PROVIDER_TIMEOUT_SEC", "45"))
        self.max_retries = int(os.getenv("IMAGE_PROVIDER_MAX_RETRIES", "2"))

    def _get_credentials(self) -> Tuple[str, str]:
        acc = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or os.getenv("CF_ACCOUNT_ID") or "").strip()
        tok = (os.getenv("CLOUDFLARE_API_TOKEN") or os.getenv("CF_API_TOKEN") or "").strip()
        return acc, tok

    def _get_model(self) -> str:
        return os.getenv("CLOUDFLARE_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell").strip()

    def is_configured(self) -> bool:
        acc, tok = self._get_credentials()
        return bool(acc and tok)

    def get_status(self) -> Dict[str, Any]:
        configured = self.is_configured()
        return {
            "provider": self.provider_id,
            "name": "Cloudflare Workers AI (FLUX.1 Schnell • Miễn phí)",
            "configured": configured,
            "env_var": "CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN",
            "model": self._get_model(),
            "cost_per_image_usd": 0.0,
            "ai_generated": True,
            "note": (
                "Đã cấu hình Cloudflare Workers AI — Sẵn sàng sinh ảnh AI FLUX.1 miễn phí (10.000 Neurons/ngày)."
                if configured
                else "Chưa cấu hình CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN trong file .env."
            ),
        }

    def generate(self, options: Dict[str, Any]) -> Dict[str, Any]:
        acc, tok = self._get_credentials()
        if not acc or not tok:
            raise ProviderNotConfiguredError(
                provider=self.provider_id,
                env_var="CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN",
                message="Chưa cấu hình CLOUDFLARE_ACCOUNT_ID hoặc CLOUDFLARE_API_TOKEN trong file .env.",
            )

        aspect_ratio = options.get("aspect_ratio", "1:1")
        width, height = get_dimensions(aspect_ratio)
        seed_index = int(options.get("seed_index", 0))
        post_id = options.get("post_id")
        backdrop_only = bool(options.get("backdrop_only", False))
        model_name = self._get_model()

        prompt, neg_prompt = build_commercial_prompt(options, backdrop_only=backdrop_only)
        # FLUX.1-schnell hỗ trợ tối đa 2048 ký tự prompt và 4-8 steps
        flux_prompt = prompt[:1950]
        steps = max(4, min(int(os.getenv("CLOUDFLARE_FLUX_STEPS", "6")), 8))

        url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model_name}"
        headers = {
            "Authorization": f"Bearer {tok}",
            "Content-Type": "application/json",
        }
        # Schema Cloudflare @cf/black-forest-labs/flux-1-schnell chỉ nhận `prompt` và `steps` (không nhận `seed`)
        payload = {
            "prompt": flux_prompt,
            "steps": steps,
        }

        t0 = time.time()
        last_err: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            try:
                resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout_sec)
                if resp.status_code == 200:
                    ct = (resp.headers.get("Content-Type") or "").lower()
                    if "application/json" in ct:
                        data = resp.json()
                        if not data.get("success", True):
                            raise ImageProviderError(
                                f"Cloudflare Workers AI báo lỗi: {str(data.get('errors'))[:250]}",
                                provider=self.provider_id,
                            )
                        img_b64 = (data.get("result") or {}).get("image")
                        if not img_b64:
                            raise ImageProviderError("Cloudflare FLUX trả về HTTP 200 nhưng thiếu dữ liệu ảnh.", provider=self.provider_id)
                        raw_bytes = base64.b64decode(img_b64)
                    else:
                        raw_bytes = resp.content

                    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                    if img.size != (width, height):
                        img = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)

                    if not backdrop_only and options.get("include_text"):
                        img = _render_text_overlays_pillow(
                            img,
                            badge_text=options.get("badge_text") or "",
                            slogan_text=options.get("slogan_text") or "",
                            cta_text=options.get("cta_text") or "",
                        ).convert("RGB")

                    ts = int(time.time() * 1000) % 10000000
                    pid_str = f"p{post_id}" if post_id else f"v{seed_index}"
                    filename = f"flux_{pid_str}_{ts}_{seed_index}.png"
                    out_path = os.path.join(GENERATED_IMAGES_DIR, filename)
                    img.save(out_path, format="PNG", optimize=True)

                    duration_ms = int((time.time() - t0) * 1000)
                    return {
                        "success": True,
                        "image_url": f"/media/generated_images/{filename}",
                        "file_path": out_path,
                        "width": width,
                        "height": height,
                        "aspect_ratio": aspect_ratio,
                        "ai_generated": True,
                        "provider": self.provider_id,
                        "model": model_name,
                        "prompt_used": flux_prompt,
                        "negative_prompt_used": neg_prompt,
                        "duration_ms": duration_ms,
                        "cost_estimate": 0.0,
                        "metadata": {
                            "creative_mode": options.get("creative_mode", "ai_direct"),
                            "product_preserved": False,
                            "steps": steps,
                            "text_included": bool(options.get("include_text") and any([
                                options.get("badge_text"), options.get("slogan_text"), options.get("cta_text")
                            ])),
                            "label": f"Ảnh AI thật (Cloudflare FLUX.1)",
                        },
                    }
                elif resp.status_code == 429:
                    last_err = ProviderQuotaError(
                        provider=self.provider_id,
                        message=f"Cloudflare Workers AI chạm giới hạn ngày (10.000 Neurons/ngày — HTTP 429): {resp.text[:250]}",
                    )
                    if attempt < self.max_retries:
                        time.sleep(min(2 ** (attempt + 1), 6))
                        continue
                    break
                elif resp.status_code in (500, 502, 503, 504):
                    last_err = ImageProviderError(
                        f"Cloudflare Workers AI lỗi máy chủ HTTP {resp.status_code}.",
                        code=f"HTTP_{resp.status_code}",
                        provider=self.provider_id,
                        http_status=resp.status_code,
                    )
                    if attempt < self.max_retries:
                        time.sleep(min(2 ** attempt, 4))
                        continue
                    break
                else:
                    last_err = ImageProviderError(
                        f"Cloudflare Workers AI trả về HTTP {resp.status_code}: {resp.text[:250]}",
                        code=f"HTTP_{resp.status_code}",
                        provider=self.provider_id,
                        http_status=resp.status_code,
                    )
                    break
            except requests.Timeout:
                last_err = ImageProviderError(
                    f"Cloudflare Workers AI vượt timeout {self.timeout_sec}s.",
                    code="TIMEOUT",
                    provider=self.provider_id,
                    http_status=504,
                )
                if attempt < self.max_retries:
                    time.sleep(1.5)
                    continue
                break
            except ImageProviderError as ipe:
                last_err = ipe
                break
            except Exception as exc:
                last_err = ImageProviderError(f"Lỗi kết nối Cloudflare Workers AI: {exc}", provider=self.provider_id)
                break

        raise last_err or ImageProviderError("Cloudflare FLUX generation failed.", provider=self.provider_id)


# ===================================================================
# 4. COMPOSITE IMAGE ADAPTER (Bảo toàn 100% bao bì sản phẩm thật)
# ===================================================================

class CompositeImageAdapter(BaseImageProvider):
    """
    Quy trình thương mại Composite (Phase 1.2):
    1. Tách nền ảnh sản phẩm thật của người dùng bằng `extract_product_cutout()` (bảo toàn 100% pixel nhãn mác).
    2. Dựng bối cảnh:
       - Ưu tiên gọi AI Image Provider thật (`ai_backdrop_providers`: Cloudflare FLUX -> Gemini -> OpenAI)
         để tạo bối cảnh studio/lifestyle photorealistic không chứa sản phẩm giả -> `ai_generated = True`.
       - Nếu AI Provider chưa có key / lỗi 429 và `allow_local_fallback=True`:
         dựng bối cảnh studio đa tầng cục bộ bằng Pillow -> gắn nhãn MINH BẠCH `ai_generated = False`,
         `provider = "studio_composite_local"` kèm `fallback_reason` rõ ràng (KHÔNG giả làm ảnh AI!).
    3. Ghép sản phẩm gốc vào bối cảnh với bóng đổ tiếp xúc (contact shadow) tự nhiên.
    4. Chèn chữ bằng Pillow CHỈ KHI `include_text=True` (mặc định TẮT để ảnh sạch).
    """

    provider_id = "composite"
    cost_per_image_usd = 0.0

    def __init__(self, ai_backdrop_providers: Optional[List[BaseImageProvider]] = None):
        self.ai_backdrop_providers = ai_backdrop_providers if ai_backdrop_providers is not None else [
            CloudflareFluxImageProvider(),
            GeminiImageProvider(),
            OpenAIImageProvider(),
        ]

    def _build_local_studio_backdrop(self, width: int, height: int, style: Dict[str, Any], seed_index: int) -> Image.Image:
        """Dựng bối cảnh studio cục bộ bằng Pillow (chỉ dùng cho local fallback, luôn đánh dấu ai_generated=False)."""
        c_colors = style.get("colors", [(245, 245, 247), (225, 225, 230), (205, 210, 220)])
        # Biến thiên nhẹ góc sáng và sắc độ theo seed_index để các biến thể khác nhau rõ rệt
        c_top = c_colors[0]
        c_mid = c_colors[1] if len(c_colors) > 1 else c_colors[-1]
        c_bot = c_colors[-1]

        shift = ((seed_index % 4) - 1.5) * 6
        c_top_adj = tuple(max(0, min(255, int(c + shift))) for c in c_top)
        c_bot_adj = tuple(max(0, min(255, int(c - shift))) for c in c_bot)

        # Tạo gradient nhanh bằng NumPy
        y_ratio = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
        grad = np.zeros((height, width, 4), dtype=np.uint8)
        for ch in range(3):
            grad[:, :, ch] = np.clip(c_top_adj[ch] * (1.0 - y_ratio) + c_bot_adj[ch] * y_ratio, 0, 255).astype(np.uint8)
        grad[:, :, 3] = 255
        canvas = Image.fromarray(grad, mode="RGBA")

        # Ánh sáng studio khuếch tán (lệch nhẹ theo biến thể)
        glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow_layer)
        offset_x = int(width * 0.07 * ((seed_index % 3) - 1))
        glow_cx = width // 2 + offset_x
        glow_cy = int(height * 0.44)
        rx = int(width * 0.44)
        ry = int(height * 0.36)
        glow_draw.ellipse([glow_cx - rx, glow_cy - ry, glow_cx + rx, glow_cy + ry], fill=(255, 255, 255, 80))
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=65))
        canvas = Image.alpha_composite(canvas, glow_layer)

        # Bục bệ đặt sản phẩm (podium 2 lớp có độ dày)
        podium_y = int(height * 0.70)
        podium_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        p_draw = ImageDraw.Draw(podium_layer)
        pw = int(width * 0.42)
        ph = int(height * 0.075)
        # Thân bục
        p_draw.rectangle([width // 2 - pw, podium_y, width // 2 + pw, height], fill=(*c_bot_adj, 175))
        # Mặt trên bục
        p_draw.ellipse(
            [width // 2 - pw, podium_y - ph, width // 2 + pw, podium_y + ph],
            fill=(*c_mid, 215),
            outline=(255, 255, 255, 110),
            width=2,
        )
        canvas = Image.alpha_composite(canvas, podium_layer)
        return canvas

    def generate(self, options: Dict[str, Any]) -> Dict[str, Any]:
        t0 = time.time()
        product_image_path = options.get("product_image_path")
        aspect_ratio = options.get("aspect_ratio", "1:1")
        style_key = options.get("style_preset", "studio_minimal")
        include_text = bool(options.get("include_text", False))
        badge_text = (options.get("badge_text") or "").strip()
        slogan_text = (options.get("slogan_text") or "").strip()
        cta_text = (options.get("cta_text") or "").strip()
        post_id = options.get("post_id")
        seed_index = int(options.get("seed_index", 0))
        allow_local_fallback = bool(options.get("allow_local_fallback", False))
        force_local_studio = bool(options.get("force_local_studio", False))

        width, height = get_dimensions(aspect_ratio)
        style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["studio_minimal"])
        prompt_text, neg_prompt = build_commercial_prompt(options, backdrop_only=bool(product_image_path))

        # 1. Lấy bối cảnh: thử AI Provider thật trước (trừ khi user chủ động chọn local studio)
        canvas: Optional[Image.Image] = None
        ai_generated = False
        used_provider = "studio_composite_local"
        used_model = "pillow-studio-composite-v3.1"
        cost_estimate = 0.0
        fallback_reason: Optional[str] = None
        composite_mode = "local_studio_backdrop"

        if not force_local_studio:
            ai_errors: List[str] = []
            last_ai_exc: Optional[Exception] = None
            for ai_prov in self.ai_backdrop_providers:
                if not ai_prov.is_configured():
                    ai_errors.append(f"{ai_prov.provider_id}: chưa cấu hình")
                    continue
                try:
                    ai_opts = dict(options)
                    ai_opts["backdrop_only"] = bool(product_image_path)
                    ai_opts["include_text"] = False  # Text luôn ghép sau bằng Pillow để chính xác
                    ai_res = ai_prov.generate(ai_opts)
                    if ai_res.get("success") and ai_res.get("file_path") and os.path.exists(ai_res["file_path"]):
                        canvas = Image.open(ai_res["file_path"]).convert("RGBA")
                        if canvas.size != (width, height):
                            canvas = ImageOps.fit(canvas, (width, height), method=Image.Resampling.LANCZOS)
                        ai_generated = True
                        used_provider = f"{ai_res.get('provider', ai_prov.provider_id)}+composite" if product_image_path else ai_res.get("provider", ai_prov.provider_id)
                        used_model = ai_res.get("model", "ai-image")
                        cost_estimate = float(ai_res.get("cost_estimate", 0.0))
                        prompt_text = ai_res.get("prompt_used", prompt_text)
                        composite_mode = "ai_backdrop" if product_image_path else "ai_direct"
                        break
                except Exception as exc:
                    last_ai_exc = exc
                    ai_errors.append(f"{ai_prov.provider_id}: {exc}")
                    logger.warning(f"AI backdrop provider {ai_prov.provider_id} failed: {exc}")

            if canvas is None:
                fallback_reason = " | ".join(ai_errors) if ai_errors else "Chưa cấu hình provider sinh ảnh AI (GEMINI_API_KEY / OPENAI_API_KEY)."
                if not allow_local_fallback:
                    if isinstance(last_ai_exc, ImageProviderError):
                        raise last_ai_exc
                    raise ProviderNotConfiguredError(
                        provider="gemini_image/openai_image",
                        env_var="GEMINI_API_KEY (có Billing) hoặc OPENAI_API_KEY",
                        message=f"Không có AI Image Provider khả dụng ({fallback_reason}). Bật chế độ Studio Composite cục bộ (Pillow) nếu bạn chỉ muốn ghép sản phẩm lên nền studio cục bộ."
                    )

        # Fallback cục bộ bằng Pillow (CHỈ KHI được phép rõ ràng và gắn nhãn ai_generated=False)
        if canvas is None:
            canvas = self._build_local_studio_backdrop(width, height, style, seed_index)
            ai_generated = False
            used_provider = "studio_composite_local"
            used_model = "pillow-studio-composite-v3.1"
            composite_mode = "local_studio_backdrop"

        # 2. Ghép ảnh sản phẩm thật (nếu người dùng đã upload) — bảo toàn 100% pixel nhãn mác
        product_placed = False
        product_hash: Optional[str] = None
        product_bbox: Optional[List[int]] = None
        podium_y = int(height * 0.70)

        if product_image_path and os.path.exists(product_image_path):
            prod_raw = Image.open(product_image_path)
            prod_cutout = extract_product_cutout(prod_raw)

            # Scale giữ đúng tỷ lệ sản phẩm (chiếm tối đa 52% chiều cao, 58% chiều rộng)
            max_prod_h = int(height * 0.52)
            max_prod_w = int(width * 0.58)
            orig_w, orig_h = prod_cutout.size
            scale = min(max_prod_w / max(1, orig_w), max_prod_h / max(1, orig_h))
            new_w = max(10, int(orig_w * scale))
            new_h = max(10, int(orig_h * scale))
            prod_resized = prod_cutout.resize((new_w, new_h), Image.Resampling.LANCZOS)

            # Tính mã băm SHA-256 trên ảnh sản phẩm đã scale (trước khi dán vào canvas)
            product_hash = hashlib.sha256(prod_resized.convert("RGB").tobytes()).hexdigest()[:24]

            # Đặt ngay ngắn trên tâm bục
            pos_x = (width - new_w) // 2
            pos_y = max(int(height * 0.12), podium_y - int(new_h * 0.88))
            product_bbox = [pos_x, pos_y, pos_x + new_w, pos_y + new_h]

            # Bóng đổ tiếp xúc 2 lớp (contact shadow đậm sát đáy + ambient shadow mềm)
            shadow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            s_draw = ImageDraw.Draw(shadow_layer)
            sh_w = int(new_w * 0.82)
            sh_h = max(10, int(new_h * 0.08))
            sh_x1 = pos_x + (new_w - sh_w) // 2
            sh_y1 = pos_y + new_h - sh_h // 2
            s_draw.ellipse([sh_x1, sh_y1, sh_x1 + sh_w, sh_y1 + sh_h], fill=(15, 23, 42, 130))
            shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=14))
            canvas = Image.alpha_composite(canvas, shadow_layer)

            # Dán sản phẩm thật đè lên bóng đổ -> 100% pixel bên trong vùng opaque của sản phẩm không bị sửa
            canvas.paste(prod_resized, (pos_x, pos_y), prod_resized)
            product_placed = True

        # 3. Chèn chữ bằng Pillow CHỈ KHI người dùng chủ động bật `include_text`
        has_any_text = include_text and bool(badge_text or slogan_text or cta_text)
        if has_any_text:
            canvas = _render_text_overlays_pillow(
                canvas,
                badge_text=badge_text,
                slogan_text=slogan_text,
                cta_text=cta_text,
            )

        # 4. Lưu file PNG đầu ra
        ts = int(time.time() * 1000) % 10000000
        pid_str = f"p{post_id}" if post_id else f"v{seed_index}"
        prefix = "ai_comp" if ai_generated else "studio_comp"
        filename = f"{prefix}_{pid_str}_{ts}_{seed_index}.png"
        out_path = os.path.join(GENERATED_IMAGES_DIR, filename)

        final_rgb = canvas.convert("RGB")
        final_rgb.save(out_path, format="PNG", optimize=True)

        duration_ms = int((time.time() - t0) * 1000)
        label = (
            f"AI Composite ({used_model}) • Bảo toàn sản phẩm gốc"
            if (ai_generated and product_placed)
            else (
                f"Ảnh AI ({used_model})"
                if ai_generated
                else "Studio Composite cục bộ (Pillow — không phải ảnh AI)"
            )
        )

        return {
            "success": True,
            "image_url": f"/media/generated_images/{filename}",
            "file_path": out_path,
            "width": width,
            "height": height,
            "aspect_ratio": aspect_ratio,
            "ai_generated": ai_generated,
            "provider": used_provider,
            "model": used_model,
            "prompt_used": prompt_text,
            "negative_prompt_used": neg_prompt,
            "duration_ms": duration_ms,
            "cost_estimate": cost_estimate,
            "metadata": {
                "style_preset": style_key,
                "composite_mode": composite_mode,
                "product_preserved": product_placed,
                "product_bbox": product_bbox,
                "original_product_hash": product_hash,
                "text_included": has_any_text,
                "fallback_reason": fallback_reason,
                "label": label,
            },
        }


# ===================================================================
# 5. GRAPHIC POSTER ADAPTER (Poster đồ họa Pillow gắn nhãn minh bạch)
# ===================================================================

class GraphicPosterAdapter(BaseImageProvider):
    """Poster đồ họa Pillow typography tĩnh (gắn nhãn rõ ai_generated=False, không giả làm ảnh AI)."""

    provider_id = "pillow_graphic"
    cost_per_image_usd = 0.0

    def get_status(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_id,
            "name": "Poster Đồ Họa (Pillow — Không phải ảnh AI)",
            "configured": True,
            "cost_per_image_usd": 0.0,
            "ai_generated": False,
            "note": "Poster typography tĩnh sinh cục bộ bằng Pillow, gắn nhãn minh bạch là poster đồ họa.",
        }

    def generate(self, options: Dict[str, Any]) -> Dict[str, Any]:
        t0 = time.time()
        from services.image_generator import generate_post_visual
        title = options.get("title") or options.get("product_name") or "Chiến dịch truyền thông"
        product_name = options.get("product_name", "AuraAI Brand")
        channel = options.get("channel", "Facebook")
        stage = options.get("stage", "Launch")
        post_id = options.get("post_id")
        seed_index = int(options.get("seed_index", 0))
        aspect_ratio = options.get("aspect_ratio", "1:1")
        width, height = get_dimensions(aspect_ratio)

        url = generate_post_visual(
            title=title,
            product_name=product_name,
            channel=channel,
            stage=stage,
            post_id=post_id,
            seed_index=seed_index,
        )

        filename = os.path.basename(url)
        file_path = os.path.join(GENERATED_IMAGES_DIR, filename)

        # Nếu tỷ lệ yêu cầu khác 1:1, điều chỉnh file đúng kích thước yêu cầu
        if os.path.exists(file_path) and (width, height) != (1080, 1080):
            with Image.open(file_path) as im:
                fitted = ImageOps.fit(im.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)
                fitted.save(file_path, format="PNG", optimize=True)

        return {
            "success": True,
            "image_url": url,
            "file_path": file_path,
            "width": width,
            "height": height,
            "aspect_ratio": aspect_ratio,
            "ai_generated": False,
            "provider": self.provider_id,
            "model": "pillow-poster-v3.0",
            "prompt_used": f"Graphic Poster for {product_name} - {title}",
            "duration_ms": int((time.time() - t0) * 1000),
            "cost_estimate": 0.0,
            "metadata": {
                "product_preserved": False,
                "text_included": True,
                "label": "Poster đồ họa (Pillow — không phải ảnh AI)",
                "note": "Poster đồ họa typography tĩnh sinh bằng Pillow",
            },
        }


# ===================================================================
# 6. IMAGE GENERATION MANAGER (Router + Concurrency + Cancel + Status)
# ===================================================================

class ImageGenerationManager:
    """
    Điều phối Provider thật, kiểm soát job đồng thời (Semaphore), hỗ trợ hủy job,
    và báo cáo trạng thái cấu hình trung thực (KHÔNG dùng mock ở production).
    """

    def __init__(self, providers: Optional[Union[Dict[str, BaseImageProvider], List[BaseImageProvider]]] = None):
        self.max_concurrent = max(1, int(os.getenv("MAX_CONCURRENT_IMAGE_JOBS", "2")))
        self._semaphore = threading.Semaphore(self.max_concurrent)
        self._cancel_lock = threading.Lock()
        self._cancel_events: Dict[int, threading.Event] = {}

        if isinstance(providers, list):
            self.provider_chain = list(providers)
            self.providers = {getattr(p, "provider_id", f"p_{i}"): p for i, p in enumerate(providers)}
            self._custom_injected = True
        elif isinstance(providers, dict):
            self.providers = dict(providers)
            self.provider_chain = list(providers.values())
            self._custom_injected = True
        else:
            cf_flux = CloudflareFluxImageProvider()
            gemini = GeminiImageProvider()
            openai_prov = OpenAIImageProvider()
            composite = CompositeImageAdapter(ai_backdrop_providers=[cf_flux, gemini, openai_prov])
            graphic = GraphicPosterAdapter()
            self.providers = {
                "cloudflare_flux": cf_flux,
                "gemini_image": gemini,
                "openai_image": openai_prov,
                "composite": composite,
                "studio_composite_local": composite,
                "graphic": graphic,
                "pillow_graphic": graphic,
            }
            self.provider_chain = [cf_flux, gemini, openai_prov]
            self._custom_injected = False

    def register_job_cancel_token(self, job_id: int) -> threading.Event:
        with self._cancel_lock:
            ev = threading.Event()
            self._cancel_events[job_id] = ev
            return ev

    def cancel_job(self, job_id: int) -> bool:
        with self._cancel_lock:
            ev = self._cancel_events.get(job_id)
            if ev:
                ev.set()
                return True
            return False

    def release_job_cancel_token(self, job_id: int) -> None:
        with self._cancel_lock:
            self._cancel_events.pop(job_id, None)

    def get_providers_status(self) -> Dict[str, Any]:
        cf_flux = self.providers.get("cloudflare_flux") or CloudflareFluxImageProvider()
        gemini = self.providers.get("gemini_image") or GeminiImageProvider()
        openai_p = self.providers.get("openai_image") or OpenAIImageProvider()
        graphic = self.providers.get("graphic") or GraphicPosterAdapter()

        any_ai_configured = cf_flux.is_configured() or gemini.is_configured() or openai_p.is_configured()
        return {
            "any_ai_provider_configured": any_ai_configured,
            "recommended_active_provider": (
                "cloudflare_flux" if cf_flux.is_configured()
                else ("openai_image" if openai_p.is_configured() else ("gemini_image" if gemini.is_configured() else None))
            ),
            "max_concurrent_jobs": self.max_concurrent,
            "max_daily_jobs": int(os.getenv("MAX_DAILY_IMAGE_JOBS", "100")),
            "providers": [
                cf_flux.get_status(),
                gemini.get_status(),
                openai_p.get_status(),
                {
                    "provider": "studio_composite_local",
                    "name": "Studio Composite cục bộ (Pillow — Bảo toàn sản phẩm gốc)",
                    "configured": True,
                    "cost_per_image_usd": 0.0,
                    "ai_generated": False,
                    "note": "Ghép sản phẩm thật lên nền studio cục bộ bằng Pillow/NumPy. Luôn gắn nhãn ai_generated=False.",
                },
                graphic.get_status(),
            ],
            "missing_env_vars": [
                v for v, ok in [
                    ("CLOUDFLARE_ACCOUNT_ID/CLOUDFLARE_API_TOKEN", cf_flux.is_configured()),
                    ("GEMINI_API_KEY", gemini.is_configured()),
                    ("OPENAI_API_KEY", openai_p.is_configured()),
                ] if not ok
            ],
        }

    def estimate_cost_usd(self, provider_name: str, variants_count: int) -> float:
        count = max(1, min(int(variants_count), 4))
        if provider_name in ("graphic", "pillow_graphic", "studio_composite_local", "cloudflare_flux"):
            return 0.0
        if provider_name in ("auto", "composite", ""):
            cf = self.providers.get("cloudflare_flux")
            if cf and cf.is_configured():
                return 0.0
        prov = self.providers.get(provider_name)
        unit = getattr(prov, "cost_per_image_usd", 0.039) if prov else 0.039
        return round(unit * count, 4)

    def generate_image_variants(
        self,
        options: Dict[str, Any],
        variants_count: int = 1,
        provider_name: Optional[str] = None,
        job_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Sinh 1-4 biến thể ảnh theo provider được chọn, có giới hạn đồng thời (Semaphore)
        và kiểm tra hủy job giữa các biến thể.
        """
        count = max(1, min(int(variants_count), 4))
        acquired = self._semaphore.acquire(timeout=30)
        if not acquired:
            raise ImageProviderError(
                f"Hệ thống đang đạt giới hạn tối đa {self.max_concurrent} tác vụ sinh ảnh đồng thời. Vui lòng thử lại sau giây lát.",
                code="CONCURRENCY_LIMIT",
                provider="manager",
                http_status=429,
            )

        cancel_ev = self.register_job_cancel_token(job_id) if job_id is not None else None
        try:
            # Nếu test inject danh sách provider tùy chỉnh (ví dụ FailingProvider + MockImageProvider từ tests/)
            if self._custom_injected:
                last_err: Optional[Exception] = None
                for candidate in self.provider_chain:
                    try:
                        results = []
                        for idx in range(count):
                            if cancel_ev and cancel_ev.is_set():
                                raise JobCancelledError(job_id)
                            opt_copy = dict(options)
                            opt_copy["seed_index"] = idx
                            res = candidate.generate(opt_copy)
                            res["variant_index"] = idx
                            res["image_path"] = res.get("file_path")
                            results.append(res)
                        return results
                    except JobCancelledError:
                        raise
                    except Exception as exc:
                        logger.warning(f"Injected provider {type(candidate).__name__} failed: {exc}. Trying next...")
                        last_err = exc
                        continue
                raise last_err or ImageProviderError("All configured providers failed.")

            # Production routing minh bạch
            req_prov = (provider_name or "auto").strip().lower()
            has_product = bool(options.get("product_image_path"))
            creative_mode = options.get("creative_mode", "composite")

            # Trường hợp 1: Poster đồ họa Pillow
            if req_prov in ("graphic", "pillow_graphic") or creative_mode == "graphic_poster":
                chosen = self.providers["graphic"]
                return self._run_variants_on_provider(chosen, options, count, cancel_ev, job_id)

            # Trường hợp 2: Studio Composite cục bộ (Pillow, ai_generated=False)
            if req_prov == "studio_composite_local":
                opt_local = dict(options)
                opt_local["force_local_studio"] = True
                opt_local["allow_local_fallback"] = True
                chosen = self.providers["composite"]
                return self._run_variants_on_provider(chosen, opt_local, count, cancel_ev, job_id)

            # Trường hợp 3: Chỉ định cụ thể Cloudflare FLUX, Gemini hoặc OpenAI (không ghép composite hoặc chế độ redraw)
            if req_prov in ("cloudflare_flux", "gemini_image", "openai_image") and (not has_product or creative_mode == "ai_redraw_experimental"):
                chosen = self.providers[req_prov]
                return self._run_variants_on_provider(chosen, options, count, cancel_ev, job_id)

            # Trường hợp 4: Composite thương mại (có ảnh sản phẩm gốc -> ưu tiên AI tạo bối cảnh + ghép sản phẩm thật)
            if has_product and creative_mode != "ai_redraw_experimental":
                chosen = self.providers["composite"]
                return self._run_variants_on_provider(chosen, options, count, cancel_ev, job_id)

            # Trường hợp 5: Auto (không có ảnh sản phẩm -> thử AI providers theo chuỗi; chỉ fallback nếu allow_local_fallback=True)
            chosen = self.providers["composite"]
            return self._run_variants_on_provider(chosen, options, count, cancel_ev, job_id)

        finally:
            if job_id is not None:
                self.release_job_cancel_token(job_id)
            self._semaphore.release()

    def _run_variants_on_provider(
        self,
        provider: BaseImageProvider,
        options: Dict[str, Any],
        count: int,
        cancel_ev: Optional[threading.Event],
        job_id: Optional[int],
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for idx in range(count):
            if cancel_ev and cancel_ev.is_set():
                raise JobCancelledError(job_id)
            opt_copy = dict(options)
            opt_copy["seed_index"] = idx
            res = provider.generate(opt_copy)
            res["variant_index"] = idx
            res["image_path"] = res.get("file_path")
            results.append(res)
        return results


# Global singleton instance (KHÔNG chứa mock)
image_manager = ImageGenerationManager()
