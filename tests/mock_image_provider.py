"""
tests/mock_image_provider.py — Mock Image Provider DÀNH RIÊNG CHO KIỂM THỬ TỰ ĐỘNG.
Tuân thủ Quy tắc A3.8 & A3.18:
- Chỉ đặt trong thư mục tests/, KHÔNG bao giờ chạy trong production path.
- Không gọi mạng và không tốn phí API khi chạy bộ test tự động.
"""

import os
import time
from typing import Dict, Any
from PIL import Image, ImageDraw

from services.image_provider import (
    BaseImageProvider,
    GENERATED_IMAGES_DIR,
    get_dimensions,
    _load_font,
    _render_text_overlays_pillow,
)


class MockImageProvider(BaseImageProvider):
    """[TEST ONLY] Giả lập AI Image Provider cho kiểm thử tự động offline."""

    provider_id = "mock_test_provider"
    cost_per_image_usd = 0.0

    def is_configured(self) -> bool:
        return True

    def generate(self, options: Dict[str, Any]) -> Dict[str, Any]:
        aspect_ratio = options.get("aspect_ratio", "1:1")
        width, height = get_dimensions(aspect_ratio)
        seed_index = int(options.get("seed_index", 0))
        backdrop_only = bool(options.get("backdrop_only", False))

        # Nền màu tinh tế khác nhau theo seed_index (KHÔNG vẽ chữ khi backdrop_only hoặc include_text=False)
        palettes = [
            (236, 240, 248),
            (242, 238, 232),
            (232, 244, 240),
            (240, 234, 248),
        ]
        bg = palettes[seed_index % len(palettes)]
        img = Image.new("RGB", (width, height), color=bg)
        draw = ImageDraw.Draw(img)

        # Vẽ khối sáng trang trí sạch (không chèn chữ mặc định)
        draw.ellipse(
            [int(width * 0.15), int(height * 0.15), int(width * 0.85), int(height * 0.85)],
            fill=(min(255, bg[0] + 10), min(255, bg[1] + 10), min(255, bg[2] + 10)),
        )

        # Chỉ chèn chữ khi không phải backdrop_only VÀ include_text=True
        has_text = (not backdrop_only) and bool(options.get("include_text")) and any([
            options.get("badge_text"),
            options.get("slogan_text"),
            options.get("cta_text"),
        ])
        if has_text:
            img = _render_text_overlays_pillow(
                img,
                badge_text=options.get("badge_text") or "",
                slogan_text=options.get("slogan_text") or "",
                cta_text=options.get("cta_text") or "",
            ).convert("RGB")

        ts = int(time.time() * 1000) % 10000000
        filename = f"test_mock_{seed_index}_{ts}.png"
        out_path = os.path.join(GENERATED_IMAGES_DIR, filename)
        img.save(out_path, format="PNG")

        return {
            "success": True,
            "image_url": f"/media/generated_images/{filename}",
            "file_path": out_path,
            "width": width,
            "height": height,
            "aspect_ratio": aspect_ratio,
            "ai_generated": True,
            "provider": self.provider_id,
            "model": "mock-test-only",
            "prompt_used": options.get("prompt") or "Mock test prompt",
            "duration_ms": 5,
            "cost_estimate": 0.0,
            "metadata": {
                "test_mode": True,
                "product_preserved": False,
                "text_included": has_text,
                "label": "[TEST MOCK] AI Image",
            },
        }
