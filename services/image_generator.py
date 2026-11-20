"""
services/image_generator.py — Tự động sinh ảnh Visual Poster cho bài viết Marketing (1080x1080 PNG).
Dùng Pillow với font tiếng Việt (Windows: Segoe UI / Arial; Linux/Docker: DejaVu Sans).
"""
import os
import time
import textwrap
from typing import Optional
from PIL import Image, ImageDraw, ImageFont

MEDIA_ROOT = os.getenv("MEDIA_DIR", "media")
GENERATED_IMAGES_DIR = os.path.join(MEDIA_ROOT, "generated_images")
os.makedirs(GENERATED_IMAGES_DIR, exist_ok=True)

# Bảng phối màu gradient theo giai đoạn phễu (Teaser / Launch / CTA)
STAGE_PALETTES = {
    "Teaser": [(30, 27, 75), (79, 70, 229), (165, 180, 252)],
    "Launch": [(17, 24, 39), (124, 58, 237), (236, 72, 153)],
    "CTA":    [(6, 78, 59),  (16, 185, 129), (110, 231, 183)],
}
EXTRA_PALETTES = [
    [(15, 23, 42), (37, 99, 235), (96, 165, 250)],
    [(49, 16, 47), (190, 24, 93), (244, 114, 182)],
    [(23, 37, 84), (14, 165, 233), (125, 211, 252)],
]


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def generate_post_visual(
    title: str,
    product_name: str = "AuraAI Brand",
    channel: str = "Facebook",
    stage: str = "Launch",
    post_id: Optional[int] = None,
    seed_index: int = 0,
) -> str:
    """
    Sinh ảnh poster vuông 1080x1080 mang nội dung và phong cách riêng của bài viết.
    Trả về đường dẫn URL tương đối `/media/generated_images/<filename>.png`.
    """
    width, height = 1080, 1080
    palette = STAGE_PALETTES.get(stage) if seed_index == 0 else EXTRA_PALETTES[seed_index % len(EXTRA_PALETTES)]
    if not palette:
        palette = EXTRA_PALETTES[seed_index % len(EXTRA_PALETTES)]
    c_top, c_bot, c_accent = palette

    img = Image.new("RGB", (width, height), c_top)
    draw = ImageDraw.Draw(img)

    # Gradient dọc mượt
    for y in range(height):
        ratio = y / height
        r = int(c_top[0] * (1 - ratio) + c_bot[0] * ratio)
        g = int(c_top[1] * (1 - ratio) + c_bot[1] * ratio)
        b = int(c_top[2] * (1 - ratio) + c_bot[2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Vòng tròn trang trí bán trong suốt mô phỏng ánh sáng studio
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    ov_draw.ellipse([620, -140, 1220, 460], fill=(*c_accent, 45))
    ov_draw.ellipse([-180, 680, 420, 1280], fill=(255, 255, 255, 28))
    ov_draw.rounded_rectangle([72, 72, width - 72, height - 72], radius=44, outline=(255, 255, 255, 55), width=3)
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    font_tag = _load_font(30, bold=True)
    font_brand = _load_font(40, bold=True)
    font_title = _load_font(62, bold=True)
    font_footer = _load_font(28, bold=False)

    # Top badge: Stage + Channel
    badge_text = f"{(stage or 'CAMPAIGN').upper()}  •  {(channel or 'SOCIAL').upper()}"
    draw.rounded_rectangle([110, 120, 560, 184], radius=28, fill=c_accent)
    draw.text((138, 134), badge_text, fill=(15, 23, 42), font=font_tag)

    # Product / Brand name
    brand_line = (product_name or "AuraAI Campaign").strip()[:42]
    draw.text((112, 230), brand_line, fill=(226, 232, 240), font=font_brand)

    # Đường gạch nhấn
    draw.rectangle([112, 298, 252, 306], fill=c_accent)

    # Main Title / Hook wrapped cleanly
    clean_title = (title or "Chiến dịch truyền thông thông minh").strip()
    if len(clean_title) > 120:
        clean_title = clean_title[:117] + "..."
    lines = textwrap.wrap(clean_title, width=22)[:5]

    y_text = 365
    for line in lines:
        draw.text((112, y_text), line, fill=(255, 255, 255), font=font_title)
        y_text += 88

    # Footer
    draw.line([(112, 910), (width - 112, 910)], fill=(255, 255, 255), width=1)
    draw.text((112, 940), "AuraAI Studio • Visual Generated for Campaign", fill=(203, 213, 225), font=font_footer)

    ts = int(time.time() * 1000) % 10000000
    pid_part = f"p{post_id}" if post_id else f"s{seed_index}"
    filename = f"visual_{pid_part}_{ts}.png"
    out_path = os.path.join(GENERATED_IMAGES_DIR, filename)
    img.save(out_path, format="PNG", optimize=True)
    return f"/media/generated_images/{filename}"
