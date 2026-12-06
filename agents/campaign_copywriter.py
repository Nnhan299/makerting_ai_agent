"""
Agent 2: Real-World Vietnamese Social Media Copywriter (AuraAI v3.3.2).
Nâng cấp chuẩn bài quảng cáo thực tế trên MXH Việt Nam:
1. 5 phong cách copywriting thực chiến (`branding`, `seeding_review`, `trend_pov`, `hard_sell`, `minigame`)
   + chế độ mặc định `auto_mix` phối hợp đa dạng (ưu tiên Branding tối giản kiểu Katinat/Cocoon/Coolmate
   & Seeding/Review người dùng thật + POV bắt trend + Chốt đơn gọn gàng).
2. Xuất đủ bộ cấu trúc 1 bài Ads thật (`ad_meta`):
   - `headline` (dòng đậm dưới ảnh Facebook Ads)
   - `description` (mô tả phụ ngắn dưới headline)
   - `cta_button` (`Mua ngay`, `Gửi tin nhắn`, `Tìm hiểu thêm`, `Đặt ngay`, `Nhận ưu đãi`...)
   - `visual_text` (chữ nổi bật cực ngắn 3–7 từ để đặt lên ảnh/thumbnail)
   - `pinned_comment` (bình luận ghim sẵn giá / chỗ mua / link tự nhiên dưới bài)
   - `carousel_slides` (nội dung từng slide nếu là Instagram Carousel)
   - `is_sponsored`, `ad_style`, `ad_style_label`, `brand_display_name`
3. Cấm triệt để giọng "văn mẫu AI / sách giáo khoa" & chỉ dùng dữ liệu thật từ doanh nghiệp.
"""

import re
import json
import logging
import unicodedata
from typing import Dict, Any, Tuple, List, Optional
from datetime import datetime, timedelta

from agents.base_agent import BaseAgent
from utils.json_parser import validate_agent2_output
from services.vector_memory import search_brand_memory

logger = logging.getLogger("CampaignCopywriterAgent")

AD_STYLE_META: Dict[str, Dict[str, Any]] = {
    "auto_mix": {
        "id": "auto_mix",
        "label": "Đa dạng tự động",
        "short": "Đa dạng",
        "desc": "Tự phối hợp Branding tối giản + Review/Seeding thật + POV Trend + Chốt đơn gọn",
        "default_sponsored": False,
    },
    "branding": {
        "id": "branding",
        "label": "Branding tối giản",
        "short": "Branding",
        "desc": "Ngắn 3–6 dòng, tinh tế, bắt mood, ít chữ kiểu Katinat / Cocoon / Coolmate",
        "default_sponsored": True,
    },
    "seeding_review": {
        "id": "seeding_review",
        "label": "Review / Seeding thật",
        "short": "Review thật",
        "desc": "Giọng người mua kể lại tự nhiên (kiểu group review/TikTok), có ưu & lưu ý thật",
        "default_sponsored": False,
    },
    "trend_pov": {
        "id": "trend_pov",
        "label": "POV / Bắt trend",
        "short": "POV Trend",
        "desc": "Dí dỏm, bắt đúng khoảnh khắc đời thường, ngắn gọn, dễ tag bạn & share",
        "default_sponsored": False,
    },
    "hard_sell": {
        "id": "hard_sell",
        "label": "Ads chốt đơn",
        "short": "Chốt đơn",
        "desc": "Trực diện giá, combo, điểm bán, 3 bullet siêu ngắn, CTA rõ ràng",
        "default_sponsored": True,
    },
    "minigame": {
        "id": "minigame",
        "label": "Minigame / Tương tác",
        "short": "Tương tác",
        "desc": "Hỏi gu chọn A/B, tag đồng nghiệp/bạn thân, kéo bình luận tự nhiên",
        "default_sponsored": False,
    },
}

# Phối trộn mặc định ưu tiên: Branding + Seeding/Review + Đa dạng (theo lựa chọn người dùng)
DEFAULT_AUTO_MIX_SEQUENCE = [
    "branding",
    "seeding_review",
    "trend_pov",
    "branding",
    "hard_sell",
    "seeding_review",
    "minigame",
]

ALLOWED_CTA_BUTTONS = [
    "Mua ngay",
    "Gửi tin nhắn",
    "Tìm hiểu thêm",
    "Đặt ngay",
    "Nhận ưu đãi",
    "Xem thêm",
]


def get_ad_style_catalog() -> List[Dict[str, Any]]:
    return [dict(v) for v in AD_STYLE_META.values()]


ANGLE_PLANNER_SYSTEM_PROMPT = """Bạn là Creative Director tại agency quảng cáo social media hàng đầu Việt Nam (đứng sau các fanpage & kênh TikTok kiểu Katinat, Cocoon, Coolmate, Highlands, DHC).
Lập kế hoạch các góc nội dung ĐỜI THƯỜNG, NGẮN GỌN, CÓ CÁ TÍNH — đọc lên như bài fanpage/KOC thật đang chạy trên Facebook/TikTok Việt Nam, KHÔNG lý thuyết sách giáo khoa.
Mỗi góc phải có `ad_style` thuộc một trong 5 mã: `branding`, `seeding_review`, `trend_pov`, `hard_sell`, `minigame`.
BẮT BUỘC trả về DUY NHẤT 1 JSON object hợp lệ:
{
  "content_strategy_summary": "Tóm tắt chiến lược ngắn gọn 2-3 câu",
  "angles": [
    {
      "angle_name": "Tên góc ngắn gọn",
      "stage": "Teaser|Launch|CTA",
      "channel": "Facebook|TikTok|Instagram|YouTube|Website",
      "ad_style": "branding|seeding_review|trend_pov|hard_sell|minigame",
      "angle_type": "Tên kiểu bài viết",
      "key_message": "1 ý đinh duy nhất (không tham nhồi nhiều ý)",
      "hook_idea": "Câu mở đầu 1 dòng cực tự nhiên như người Việt nói chuyện/viết caption"
    }
  ]
}"""

SINGLE_POST_SYSTEM_PROMPT = """Bạn là Senior Social Copywriter tại Việt Nam — viết caption quảng cáo & bài fanpage ĐỌC LÊN NHƯ NGƯỜI THẬT VIẾT, người dùng lướt Facebook/TikTok thấy cuốn ngay, KHÔNG có mùi AI.

SO SÁNH ĐỂ THẤY RÕ CHUẨN VIẾT:
❌ CẤM KIỂU AI / SÁCH GIÁO KHOA:
"Cơn buồn ngủ ập đến giữa lúc deadline chưa xong... Đừng để bản thân phải chọn giữa sự tỉnh táo và cân nặng nữa, vì đã có X đồng hành cùng bạn. 🍵 Matcha Uji thật (1.2%): Giàu L-Theanine... đảm bảo tiêu chuẩn sạch... Nhắn tin ngay để nhận tư vấn chi tiết từ chuyên gia!"

✅ VIẾT CHUẨN QUẢNG CÁO MXH VIỆT NAM THẬT:
- Ngắn gọn, có nhịp ngắt, giàu cảm giác/hình ảnh, mỗi bài chỉ tập trung 1–2 ý đắt giá (đừng bê toàn bộ bảng thành phần % vào 1 caption!).
- Chữ dài/thông số chi tiết dồn gọn vào `pinned_comment` hoặc để `visual_text` gánh phần đập vào mắt.
- CẤM TUYỆT ĐỐI các cụm đặc trưng AI:
  "đồng hành cùng bạn", "đừng để bản thân phải chọn", "nâng tầm trải nghiệm", "giải pháp hiện hành",
  "tiêu chuẩn kỹ thuật tối ưu hóa", "tiêu chuẩn sạch", "trong kỷ nguyên số", "khám phá ngay",
  "bạn có biết", "chào mừng bạn đến với", "hãy cùng chúng tôi", "tận hưởng trọn vẹn",
  "chìa khóa vàng", "không thể bỏ qua", "thật tội lỗi", "tư vấn chi tiết từ chuyên gia" (trừ ngành B2B/y khoa).
- KHÔNG liệt kê % thành phần khô khan kiểu "Matcha (1.2%), Yuzu (3%)" — hãy chuyển thành cảm giác uống/dùng thật ("vị trà Uji dịu, thoáng chua thanh vỏ quýt Yuzu"), trừ khi chính góc bài là bóc bảng thành phần.
- KHÔNG gọi tên riêng của Persona giả định (như "như Minh Thư và Gia Huy") vào bài đăng!
- KHÔNG nhồi nhét tên thương hiệu khác từ Brand Rule nếu khác thương hiệu chiến dịch.

TRUNG THỰC & PHÁP LÝ (Luật Quảng cáo VN 75/2025/QH15 & NĐ 342/2025/NĐ-CP):
- CHỈ dùng giá bán, dung tích, điểm bán, sàn TMĐT, ưu đãi, số liệu có TRONG DỮ LIỆU THẬT. KHÔNG tự bịa tên sàn (như Lazada nếu brief không ghi), không tự bịa mã giảm giá hay % số người mua.
- Cấm từ tuyệt đối thiếu căn cứ ("số 1", "tốt nhất", "duy nhất", "cam kết 100%", "vĩnh viễn"), cấm gán công dụng thuốc chữa bệnh cho mỹ phẩm/thực phẩm ("trị dứt điểm", "chữa khỏi", "thần dược").

BẮT BUỘC CHỈ TRẢ VỀ ĐÚNG 01 BÀI VIẾT dưới dạng 1 JSON object phẳng (KHÔNG bọc trong key `posts`):
{
  "title": "Tiêu đề quản lý nội bộ ngắn gọn, trọn ý (<= 75 ký tự)",
  "hook": "Dòng mở đầu 1 câu ngắn, tự nhiên (dưới 110 ký tự, KHÔNG đặt #QuảngCáo ở đầu câu Hook)",
  "content": "CHỈ LÀ CAPTION ĐĂNG CÔNG KHAI (Primary Text) ngắn gọn, ngắt dòng bằng \\n\\n, dòng đầu là hook. TUYỆT ĐỐI KHÔNG chèn kịch bản quay video ([0-3s], Cận cảnh, Góc quay, Text:, Thoại:, Cảnh 1:), KHÔNG chèn Slide 1:, KHÔNG chèn dòng hashtag ở cuối!",
  "video_script": "CHỈ điền khi kênh là TikTok/Reels/YouTube Shorts (còn Facebook/Instagram/Website để chuỗi rỗng \"\"). Chứa kịch bản quay ngắn 4 cảnh [0–3s] -> [22–28s] gồm góc quay, text màn hình & thoại văn nói.",
  "headline": "Dòng tiêu đề đậm dưới ảnh Facebook Ads (28–55 ký tự, cực gọn & rõ giá trị)",
  "description": "Dòng mô tả phụ dưới headline (25–60 ký tự, VD giá/điểm bán thật)",
  "cta_button": "Mua ngay|Gửi tin nhắn|Tìm hiểu thêm|Đặt ngay|Nhận ưu đãi|Xem thêm",
  "visual_text": "Chữ nổi bật đặt trên ảnh/thumbnail (1–2 dòng, tổng <= 8 từ, viết IN HOA có dấu)",
  "pinned_comment": "1 bình luận ghim dưới bài ghi giá, chỗ mua/sàn thật hoặc ghi chú thêm cực tự nhiên",
  "carousel_slides": ["Slide 1: ...", "Slide 2: ...", "Slide 3: ...", "Slide 4: ..."],
  "is_sponsored": true,
  "stage": "Teaser|Launch|CTA",
  "channel": "Tên kênh",
  "format": "text_post|video_short|carousel|blog_post",
  "hashtags": ["#Tag1", "#Tag2", "#Tag3"]
}"""

AI_EDIT_SYSTEM_PROMPT = """Bạn là Senior Social Media Editor tại agency quảng cáo Việt Nam.
Nhiệm vụ của bạn là CHỈNH SỬA một bản thảo bài viết/quảng cáo ĐANG CÓ theo đúng `YÊU CẦU CHỈNH SỬA` của người dùng.

NGUYÊN TẮC BẮT BUỘC:
1. BÁM SÁT YÊU CẦU NGƯỜI DÙNG: Giữ lại những ý hay đang có ở bản hiện tại nếu người dùng không yêu cầu xóa; sửa chính xác phần người dùng nêu (rút ngắn, đổi giọng, đổi CTA, sửa giá/điểm bán theo dữ liệu thật, thêm cảm giác trải nghiệm, sửa lỗi tuân thủ...).
2. TÔN TRỌNG PHẠM VI (`scope`):
   - `caption`: chỉ sửa `hook`, `content`, `hashtags`, `title` — giữ nguyên `headline`, `description`, `cta_button`, `visual_text`, `pinned_comment`, `video_script` trừ khi lệnh nhắc đích danh.
   - `ad_kit`: chỉ sửa `headline`, `description`, `cta_button`, `visual_text`, `pinned_comment`, `is_sponsored` — giữ nguyên `hook`, `content`, `video_script`.
   - `video_script`: chỉ sửa `video_script` (và `visual_text` nếu cần) — giữ nguyên caption công khai `hook`, `content`.
   - `all`: đồng bộ chỉnh toàn bộ để ăn khớp nhau.
3. CHẤT LƯỢNG MXH THẬT: Tự nhiên như người Việt viết, KHÔNG dùng văn mẫu AI ("đồng hành cùng bạn", "nâng tầm trải nghiệm", "giải pháp hiện hành", "tư vấn chi tiết từ chuyên gia" cho F&B/bán lẻ), KHÔNG đặt `#QuảngCáo` ở đầu câu Hook, KHÔNG trộn `[0-3s]`/`Thoại:` vào `content`, KHÔNG tự bịa dữ liệu hoặc thương hiệu khác ngoài brief.
4. TUÂN THỦ LUẬT QUẢNG CÁO VN (75/2025/QH15 & NĐ 342/2025/NĐ-CP).

TRẢ VỀ DUY NHẤT 1 JSON OBJECT PHẲNG:
{
  "change_summary": "Tóm tắt ngắn gọn 1 câu những gì đã sửa theo yêu cầu",
  "title": "...",
  "hook": "...",
  "content": "Caption công khai (KHÔNG chứa [0-3s]/Thoại:/dòng hashtag cuối)",
  "video_script": "...",
  "headline": "...",
  "description": "...",
  "cta_button": "Mua ngay|Gửi tin nhắn|Tìm hiểu thêm|Đặt ngay|Nhận ưu đãi|Xem thêm",
  "visual_text": "...",
  "pinned_comment": "...",
  "carousel_slides": ["Slide 1: ...", "Slide 2: ..."],
  "is_sponsored": true,
  "hashtags": ["#Tag1", "#Tag2", "#Tag3"]
}"""

_GENERIC_BANNED_TAGS = {"#marketingai", "#auraai", "#ai", "#demo", "#test"}


def _strip_vietnamese_accents(text: str) -> str:
    if not text:
        return ""
    s = str(text).replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _to_hashtag(text: str, max_len: int = 24) -> str:
    ascii_txt = _strip_vietnamese_accents(text)
    words = re.findall(r"[A-Za-z0-9]+", ascii_txt)
    if not words:
        return ""
    camel = "".join(w[0].upper() + w[1:] if len(w) > 1 else w.upper() for w in words)
    camel = camel[:max_len]
    return f"#{camel}" if camel else ""


def _extract_hashtags_from_text(text: str) -> List[str]:
    if not text:
        return []
    found = re.findall(r"#[A-Za-z0-9_\u00C0-\u024F\u1E00-\u1EFF]+", str(text))
    cleaned = []
    for tag in found:
        norm = _strip_vietnamese_accents(tag[1:])
        norm = re.sub(r"[^A-Za-z0-9_]", "", norm)
        if norm and f"#{norm.lower()}" not in _GENERIC_BANNED_TAGS:
            cleaned.append(f"#{norm}")
    return cleaned


def _normalize_hashtags(
    raw_tags: Any,
    brief: Optional[Dict[str, Any]] = None,
    insights: Optional[Dict[str, Any]] = None,
    max_tags: int = 4,
) -> List[str]:
    brief = brief or {}
    insights = insights or {}
    candidates: List[str] = []

    if isinstance(raw_tags, list):
        for t in raw_tags:
            s = str(t or "").strip()
            if not s:
                continue
            if not s.startswith("#"):
                h = _to_hashtag(s)
            else:
                norm = re.sub(r"[^A-Za-z0-9_]", "", _strip_vietnamese_accents(s[1:]))
                h = f"#{norm}" if norm else ""
            if h:
                candidates.append(h)
    elif isinstance(raw_tags, str) and raw_tags.strip():
        candidates.extend(_extract_hashtags_from_text(raw_tags))

    for src in (brief.get("hashtags"), brief.get("cta"), insights.get("hashtags")):
        if isinstance(src, str) and "#" in src:
            for h in _extract_hashtags_from_text(src):
                if h.lower() not in {c.lower() for c in candidates}:
                    candidates.append(h)

    deduped: List[str] = []
    seen = set()
    for tag in candidates:
        low = tag.lower()
        if low in _GENERIC_BANNED_TAGS or low in seen or len(tag) < 3:
            continue
        seen.add(low)
        deduped.append(tag)

    if len(deduped) < 2:
        brand = insights.get("brand_name") or brief.get("brand_name") or ""
        prod = brief.get("product_name") or insights.get("product_name") or ""
        for fallback_src in (brand, " ".join(str(prod).split()[:3])):
            h = _to_hashtag(fallback_src, max_len=22)
            if h and h.lower() not in seen and h.lower() not in _GENERIC_BANNED_TAGS:
                seen.add(h.lower())
                deduped.append(h)

    return deduped[:max_tags] or ["#SanPhamMoi"]


def _truncate_title(text: str, max_len: int = 80) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-–—")
    return f"{cut}…" if cut else clean[:max_len]


def _infer_format(channel: str, angle_type: str = "") -> str:
    ch = (channel or "").lower()
    at = (angle_type or "").lower()
    if any(k in ch for k in ("tiktok", "youtube", "reels", "shorts")) or any(k in at for k in ("video", "script", "kịch bản")):
        return "video_short"
    if "instagram" in ch or "carousel" in at:
        return "carousel"
    if any(k in ch for k in ("website", "blog", "seo")):
        return "blog_post"
    return "text_post"


def _extract_single_post_dict(resp: Any) -> Optional[Dict[str, Any]]:
    if isinstance(resp, dict):
        if isinstance(resp.get("content"), str) and resp["content"].strip():
            return resp
        for key in ("post", "article", "data", "result"):
            sub = resp.get(key)
            if isinstance(sub, dict) and isinstance(sub.get("content"), str) and sub["content"].strip():
                return sub
        for list_key in ("posts", "articles", "items"):
            arr = resp.get(list_key)
            if isinstance(arr, list) and arr:
                for item in arr:
                    if isinstance(item, dict) and isinstance(item.get("content"), str) and item["content"].strip():
                        return item
    elif isinstance(resp, list):
        for item in resp:
            if isinstance(item, dict) and isinstance(item.get("content"), str) and item["content"].strip():
                return item
    return None


_SCRIPT_LINE_RE = re.compile(
    r"^\s*(?:[-•*]\s*)?(?:\[\s*\d+\s*[-–—]\s*\d+\s*s[^\]]*\]|(?:cảnh|scene)\s*\d+\s*[:\-|]|(?:kịch bản(?:\s+quay|\s+video)?|phân cảnh|góc quay|shot)\s*:)",
    re.IGNORECASE,
)


def _split_caption_and_video_script(content: str) -> Tuple[str, str]:
    """
    Tách sạch mọi đoạn kịch bản/prompt quay video (`[0-3s] ...`, `Cảnh 1: ...`, `Thoại: ...`)
    nếu LLM lỡ gộp vào `content`, trả về `(clean_caption, extracted_script)`.
    """
    raw = str(content or "").replace("\r\n", "\n").strip()
    if not raw:
        return "", ""
    paragraphs = re.split(r"\n{2,}", raw)
    cap_parts: List[str] = []
    script_parts: List[str] = []
    in_script = False
    for para in paragraphs:
        p = para.strip()
        if not p:
            continue
        first_line = p.splitlines()[0].strip()
        is_script_para = bool(_SCRIPT_LINE_RE.match(first_line)) or (
            re.search(r"\b(?:thoại|voiceover|text(?:\s+trên\s+màn\s+hình)?)\s*:", p, re.IGNORECASE)
            and re.search(r"(?:cận cảnh|góc quay|máy quay|quay\s+cảnh|\[\d+)", p, re.IGNORECASE)
        )
        if is_script_para:
            in_script = True
            script_parts.append(p)
        elif in_script and re.match(r"^\s*(?:thoại|text|hình|âm thanh|nhạc|voice)\s*:", first_line, re.IGNORECASE):
            script_parts.append(p)
        elif not in_script:
            cap_parts.append(p)
        else:
            # Nếu từng dòng trong 1 block chứa cả caption lẫn script
            script_parts.append(p)

    # Xử lý trường hợp script nối tiếp bằng 1 dấu xuống dòng trong cùng paragraph
    if not script_parts and "\n" in raw:
        lines = raw.splitlines()
        for idx, ln in enumerate(lines):
            if _SCRIPT_LINE_RE.match(ln.strip()):
                return "\n".join(lines[:idx]).strip(), "\n".join(lines[idx:]).strip()

    clean_cap = "\n\n".join(cap_parts).strip()
    # Bỏ #QuảngCáo / #QuangCao nếu LLM lỡ đặt ngay đầu câu Hook
    clean_cap = re.sub(r"^(?:#quảngcáo|#quangcao)\s*[:\-–—]?\s*\n*", "", clean_cap, flags=re.IGNORECASE).strip()
    return clean_cap, "\n\n".join(script_parts).strip()


def _filter_foreign_mandatory_keywords(mand_raw: Any, brand_name: str, product_name: str) -> str:
    """Loại bỏ từ khóa bắt buộc là tên thương hiệu mẫu/khác (VD: XYZ Cosmetics) khi chạy chiến dịch thương hiệu khác."""
    text = str(mand_raw or "").strip()
    if not text:
        return ""
    ctx_low = f"{brand_name} {product_name}".lower()
    kept = []
    for tok in re.split(r"[,;\n]+", text):
        w = tok.strip()
        if not w:
            continue
        wl = w.lower()
        # Bỏ các tên brand demo không thuộc chiến dịch hiện tại
        if wl in ("xyz cosmetics", "pureglow", "abc brand") and wl not in ctx_low and wl.split()[0] not in ctx_low:
            continue
        kept.append(w)
    return ", ".join(kept)


def _strip_trailing_hashtags_block(content: str) -> Tuple[str, List[str]]:
    text = (content or "").strip()
    if not text:
        return "", []
    lines = text.splitlines()
    extracted: List[str] = []
    while lines:
        last = lines[-1].strip()
        if not last:
            lines.pop()
            continue
        tokens = last.split()
        if tokens and all(tok.startswith("#") for tok in tokens):
            extracted = _extract_hashtags_from_text(last) + extracted
            lines.pop()
        else:
            break
    return "\n".join(lines).strip(), extracted


def _compact_val(val: Any, max_len: int = 380) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()[:max_len]
    if isinstance(val, list):
        parts = []
        for item in val[:5]:
            if isinstance(item, dict):
                desc = item.get("needs") or item.get("pain_points") or item.get("price") or item.get("statement") or item.get("weaknesses") or ""
                age = item.get("age_range") or ""
                role = item.get("occupation") or item.get("preferred_channels") or ""
                frag = " — ".join(x for x in (age, role, desc) if x)
                if not frag and item.get("title"):
                    frag = str(item["title"])
                if frag:
                    parts.append(frag)
            elif str(item).strip():
                parts.append(str(item).strip())
        return "; ".join(parts)[:max_len]
    if isinstance(val, dict):
        if val.get("summary"):
            return str(val["summary"]).strip()[:max_len]
        return json.dumps(val, ensure_ascii=False)[:max_len]
    return str(val).strip()[:max_len]


def _resolve_brand_display_name(brief: Dict[str, Any], insights: Optional[Dict[str, Any]] = None) -> str:
    insights = insights or {}
    raw = (
        insights.get("brand_name")
        or brief.get("brand_name")
        or ""
    ).strip()
    if raw:
        return raw
    camp_name = str(brief.get("name") or "").strip()
    if camp_name:
        cleaned = re.sub(r"^(chiến dịch|ra mắt|launch|campaign)\s+", "", camp_name, flags=re.IGNORECASE)
        cleaned = re.split(r"\s*[—–\-|:]\s*", cleaned)[0].strip()
        if cleaned:
            return cleaned[:38]
    return str(brief.get("product_name") or "Brand Page")[:38]


def _build_style_guide(ad_style: str) -> str:
    style = ad_style if ad_style in AD_STYLE_META and ad_style != "auto_mix" else "branding"

    if style == "branding":
        return (
            "PHONG CÁCH: BRANDING / FANPAGE HIỆN ĐẠI (kiểu Katinat / Cocoon / Coolmate / Highlands)\n"
            "- ĐỘ DÀI BẮT BUỘC: SIÊU GỌN **45–95 từ** (chỉ **3–6 dòng ngắn**!). Ít chữ, thoáng mắt, đọc hết trong 5 giây không cần bấm Xem thêm.\n"
            "- KHÔNG dùng bullet liệt kê dài, KHÔNG ghi % thành phần khô khan, tối đa 0–2 emoji cực tinh tế.\n"
            "- Giọng điệu: điềm đạm, hiện đại, gợi hình ảnh & cảm giác (mood), câu văn ngắn gãy gọn có khoảng lặng.\n"
            "- Thông tin giá / điểm bán / chi tiết chuyển xuống `headline`, `description` và `pinned_comment`.\n"
            "- `is_sponsored`: true (nếu Facebook/IG)."
        )
    if style == "seeding_review":
        return (
            "PHONG CÁCH: SEEDING / REVIEW NGƯỜI DÙNG THẬT (kiểu bài chia sẻ thật trong group review / TikTok cá nhân)\n"
            "- ĐỘ DÀI: **85–155 từ**, viết bằng **ngôi thứ nhất** ('Mình', 'Nay', 'Thật ra', 'Chấm điểm nhẹ...').\n"
            "- Kể 1 tình huống mua/thử rất đời thường → tả cảm nhận thật (mùi, vị, độ tiện, giá tiền) → **bắt buộc có 1 điểm lưu ý/trừ nhẹ chân thực** lấy từ hạn chế thật của sản phẩm (VD: phải uống lạnh mới ngon, HSD ngắn, vị thanh chứ không ngọt béo như trà sữa) để người đọc tin 100%.\n"
            "- TUYỆT ĐỐI KHÔNG viết giọng PR hô hào, KHÔNG có kiểu 'Mua ngay kẻo lỡ!'. Kết bài nhẹ nhàng kiểu 'Ai hay ... thì ghé thử xem hợp gu không'.\n"
            "- Emoji dùng rất ít (1–3 cái tự nhiên như người thường gõ điện thoại).\n"
            "- `is_sponsored`: false."
        )
    if style == "trend_pov":
        return (
            "PHONG CÁCH: POV / BẮT TREND ĐỜI THƯỜNG (dí dỏm, bắt đúng tâm lý Gen Z / dân văn phòng)\n"
            "- ĐỘ DÀI: **45–100 từ** (ngắn, gãy gọn, nhịp nhanh!).\n"
            "- Mở bài kiểu `POV: ...` hoặc 1 mẩu đối thoại ngắn 2–3 dòng cực duyên, tự nhiên, hơi hài hước nhưng văn minh.\n"
            "- Lồng sản phẩm như cú twist/cứu cánh ở dòng cuối — đọc xong muốn tag ngay đồng nghiệp/bạn thân.\n"
            "- `is_sponsored`: false."
        )
    if style == "minigame":
        return (
            "PHONG CÁCH: MINIGAME / KÉO TƯƠNG TÁC TỰ NHIÊN\n"
            "- ĐỘ DÀI: **45–90 từ** (3–5 dòng cực gọn).\n"
            "- Đặt kèo chọn gu A hay B / câu hỏi vui 1 giây trả lời được + rủ tag bạn bè/đồng nghiệp (không tự bịa giải thưởng tiền/quà nếu brief không ghi — chỉ đặt câu hỏi tương tác/bình chọn vui).\n"
            "- `is_sponsored`: false."
        )
    # hard_sell
    return (
        "PHONG CÁCH: ADS CHỐT ĐƠN TRỰC DIỆN (Facebook / TikTok Conversion Ad thật)\n"
        "- ĐỘ DÀI: **70–125 từ** — nhanh, rõ, đi thẳng vào giá trị & giá tiền.\n"
        "- Cấu trúc: 1 dòng Hook đánh trúng lợi ích/deal → 3 gạch đầu dòng **SIÊU NGẮN (mỗi dòng <= 10–12 chữ, KHÔNG viết cả đoạn trong bullet!)** → 1 dòng giá/combo + điểm bán thật → 1 dòng CTA gọn gàng.\n"
        "- Tối đa 3–4 emoji gọn sạch.\n"
        "- `is_sponsored`: true."
    )


def _build_channel_guide(channel: str, stage: str, ad_style: str) -> str:
    ch = (channel or "Facebook").lower()
    st = (stage or "Launch").lower()
    style_guide = _build_style_guide(ad_style)

    if "teaser" in st:
        stage_note = "GIAI ĐOẠN TEASER: Khơi gợi cảm giác / tình huống, gợi tò mò nhẹ, không ép mua."
    elif "cta" in st:
        stage_note = "GIAI ĐOẠN CTA: Nêu rõ giá/nơi mua thật (nếu có trong brief) và lý do thử ngay hôm nay."
    else:
        stage_note = "GIAI ĐOẠN LAUNCH: Làm rõ 1 điểm khác biệt dễ nhớ nhất của sản phẩm."

    if any(k in ch for k in ("tiktok", "reels", "youtube", "shorts")):
        ch_note = (
            f"KÊNH {channel.upper()} (TÁCH RIÊNG CAPTION & KỊCH BẢN QUAY):\n"
            "- Trường `content`: CHỈ viết **caption đăng công khai** (2–4 dòng ngắn gọn, tự nhiên, đọc được trên cả Facebook & TikTok — **TUYỆT ĐỐI KHÔNG** đưa `[0-3s]`, `Góc quay`, `Cận cảnh`, `Thoại:` vào `content`!).\n"
            "- Trường `video_script`: Viết riêng 4 cảnh quay ngắn (15–30s) để đội quay cầm thực hiện:\n"
            "  [0–3s] Góc quay + Text màn hình + Thoại văn nói ngắn\n"
            "  [3–10s] Tình huống thật + Thoại văn nói\n"
            "  [10–22s] Cận cảnh dùng thử / cảm nhận thật + Thoại\n"
            "  [22–28s] Chốt nhẹ / CTA tự nhiên"
        )
    elif "instagram" in ch:
        ch_note = (
            "KÊNH INSTAGRAM CAROUSEL:\n"
            "- `content`: Caption đăng công khai SIÊU NGẮN, tinh tế (35–80 từ, 3–5 dòng thoáng, KHÔNG ghi Slide 1/2/3 hay kịch bản quay vào `content`).\n"
            "- `video_script`: để chuỗi rỗng `\"\"`.\n"
            "- `carousel_slides`: BẮT BUỘC điền mảng đúng 4–5 chuỗi ngắn (`Slide 1: ...` → `Slide 5: ...`, mỗi slide <= 18 từ) để xem lướt từng ảnh."
        )
    elif any(k in ch for k in ("website", "blog", "seo")):
        ch_note = (
            "KÊNH WEBSITE / BLOG NGẮN:\n"
            "- `content`: Độ dài 200–320 từ, giọng gần gũi kiểu tạp chí lifestyle (Vietcetera / Kenh14 Life), chia 2–3 tiểu mục ngắn rõ ràng.\n"
            "- `video_script`: để chuỗi rỗng `\"\"`."
        )
    else:
        ch_note = (
            "KÊNH FACEBOOK FEED (CHỈ CAPTION THẬT — KHÔNG CHỨA KỊCH BẢN VIDEO):\n"
            "- `content` là Primary Text đăng Facebook công khai ngắn gọn, đọc tự nhiên như fanpage thật (**TUYỆT ĐỐI KHÔNG** chứa `[0-3s]`, `Cận cảnh`, `Thoại:` hay prompt quay video!).\n"
            "- `video_script`: để chuỗi rỗng `\"\"`.\n"
            "- `headline` & `description` điền chuẩn thanh preview dưới ảnh Facebook Ads.\n"
            "- `visual_text` cực ngắn (<= 8 từ) để đặt làm chữ nổi bật trên ảnh.\n"
            "- `pinned_comment` viết như comment thật của admin/người đăng ghim giá, chỗ mua, thông tin phụ."
        )

    return f"{style_guide}\n\n{ch_note}\n{stage_note}"


def _build_grounded_context(
    brief: Dict[str, Any],
    insights: Optional[Dict[str, Any]] = None,
    channel: str = "",
    brand_rule: Optional[Dict[str, Any]] = None,
) -> str:
    insights = insights or {}
    brand_rule = brand_rule or {}
    brand_name = _resolve_brand_display_name(brief, insights)
    lines = ["=== DỮ LIỆU THẬT CỦA SẢN PHẨM (CHỈ DÙNG THÔNG TIN CÓ Ở ĐÂY, KHÔNG TỰ BỊA) ==="]
    lines.append(f"- Thương hiệu hiển thị: {brand_name}")
    if brief.get("product_name") or insights.get("product_name"):
        lines.append(f"- Sản phẩm: {brief.get('product_name') or insights.get('product_name')}")
    if insights.get("industry"):
        lines.append(f"- Ngành hàng: {insights['industry']}")
    if insights.get("price"):
        lines.append(f"- Giá bán lẻ: {insights['price']}")
    if insights.get("target_market"):
        lines.append(f"- Điểm bán / khu vực thật: {insights['target_market']}")
    if insights.get("product_specs"):
        lines.append(f"- Thành phần / thông tin thật (diễn đạt lại tự nhiên, không chép nguyên si bảng % trừ khi bóc spec): {_compact_val(insights['product_specs'], 380)}")
    if insights.get("benefits"):
        lines.append(f"- Cảm nhận / công dụng thật: {_compact_val(insights['benefits'], 260)}")
    if insights.get("usp"):
        lines.append(f"- Điểm khác biệt chính (USP): {_compact_val(insights['usp'], 260)}")
    if insights.get("cons"):
        lines.append(f"- Hạn chế / lưu ý thật (rất hay khi viết Review thật): {_compact_val(insights['cons'], 200)}")

    aud = brief.get("target_audience") or insights.get("audience_summary") or ""
    if aud:
        lines.append(f"- Tệp khách hàng: {_compact_val(aud, 240)}")
    personas = insights.get("target_personas") or insights.get("target_persona")
    if personas:
        lines.append(f"- Insight đối tượng (KHÔNG gọi tên riêng persona vào bài): {_compact_val(personas, 280)}")
    if insights.get("pain_points"):
        lines.append(f"- Tình huống / nỗi đau thật: {_compact_val(insights['pain_points'], 260)}")
    if insights.get("barriers"):
        lines.append(f"- E ngại khi thử: {_compact_val(insights['barriers'], 180)}")
    if insights.get("competitors_summary"):
        lines.append(f"- Mức so sánh thị trường (không nêu tên bôi nhọ đối thủ): {_compact_val(insights['competitors_summary'], 240)}")
    if insights.get("source_doc_excerpt"):
        lines.append(f"- Ghi chú khảo sát nội bộ:\n{str(insights['source_doc_excerpt'])[:450]}")

    creative_bits = []
    if brief.get("big_idea"):
        creative_bits.append(f"Big Idea: {brief['big_idea']}")
    if brief.get("slogan"):
        creative_bits.append(f"Slogan: {brief['slogan']}")
    if brief.get("tone_of_voice") or brand_rule.get("tone_of_voice"):
        creative_bits.append(f"Tone: {brief.get('tone_of_voice') or brand_rule.get('tone_of_voice')}")
    if brief.get("cta"):
        creative_bits.append(f"CTA/Tag gợi ý: {brief['cta']}")
    if creative_bits:
        lines.append("- Định hướng sáng tạo: " + " | ".join(creative_bits))

    ch_plans = brief.get("channel_plans") or []
    if channel and isinstance(ch_plans, list):
        for cp in ch_plans:
            if isinstance(cp, dict) and str(cp.get("channel", "")).strip().lower() == channel.strip().lower():
                if cp.get("message"):
                    lines.append(f"- Thông điệp riêng kênh {channel}: {cp['message']}")
                break

    forb = brand_rule.get("forbidden_words") or brief.get("forbidden_words") or ""
    if forb:
        lines.append(f"- TỪ CẤM TUYỆT ĐỐI: {forb}")
    mand = _filter_foreign_mandatory_keywords(
        brand_rule.get("mandatory_keywords") or "",
        brand_name,
        str(brief.get("product_name") or insights.get("product_name") or ""),
    )
    if mand:
        lines.append(
            f"- Từ khóa quy chuẩn (CHỈ dùng nếu đúng thương hiệu '{brand_name}' & ngành hàng; "
            f"KHÔNG tự bịa quan hệ đối tác với thương hiệu khác): {mand}"
        )
    if brief.get("allowed_claims"):
        lines.append(f"- Claim được phép: {brief['allowed_claims']}")

    return "\n".join(lines)


def _normalize_ad_meta(
    item: Dict[str, Any],
    ad_style: str,
    brief: Dict[str, Any],
    insights: Optional[Dict[str, Any]] = None,
    channel: str = "Facebook",
) -> Dict[str, Any]:
    insights = insights or {}
    style_key = ad_style if ad_style in AD_STYLE_META and ad_style != "auto_mix" else "branding"
    style_info = AD_STYLE_META[style_key]
    brand_display = _resolve_brand_display_name(brief, insights)
    prod = str(brief.get("product_name") or insights.get("product_name") or brand_display).strip()
    price = _compact_val(insights.get("price"), 60)
    market = _compact_val(insights.get("target_market"), 70)

    cta_btn = str(item.get("cta_button") or "").strip()
    if cta_btn not in ALLOWED_CTA_BUTTONS:
        cta_btn = "Mua ngay" if style_key == "hard_sell" else ("Tìm hiểu thêm" if style_key == "branding" else "Gửi tin nhắn")

    raw_slides = item.get("carousel_slides")
    slides = [str(s).strip() for s in raw_slides if str(s).strip()][:6] if isinstance(raw_slides, list) else []

    headline = _truncate_title(item.get("headline") or f"{brand_display} — {prod}", 58)
    desc_fallback = " • ".join(x for x in (price, market.split("—")[-1].strip() if "—" in market else "") if x)
    description = _truncate_title(item.get("description") or desc_fallback or _compact_val(insights.get("usp"), 60), 68)
    visual_text = str(item.get("visual_text") or "").strip()[:80]
    if not visual_text:
        visual_text = f"{brand_display.upper()}\n{price.upper()}" if price else brand_display.upper()
    pinned_comment = str(item.get("pinned_comment") or "").strip()[:360]
    if not pinned_comment and (price or market):
        bits = []
        if price:
            bits.append(f"Giá tham khảo: {price}")
        if market:
            bits.append(f"Nơi mua: {market}")
        pinned_comment = "Ghim nhanh cho bạn nào cần nha: " + " | ".join(bits)

    is_sponsored = item.get("is_sponsored")
    if not isinstance(is_sponsored, bool):
        is_sponsored = bool(style_info["default_sponsored"]) and "tiktok" not in (channel or "").lower()

    raw_vscript = item.get("video_script")
    if isinstance(raw_vscript, list):
        video_script = "\n\n".join(str(x).strip() for x in raw_vscript if str(x).strip())
    else:
        video_script = str(raw_vscript or "").strip()

    return {
        "ad_style": style_key,
        "ad_style_label": style_info["label"],
        "ad_style_short": style_info["short"],
        "brand_display_name": brand_display,
        "headline": headline,
        "description": description,
        "cta_button": cta_btn,
        "visual_text": visual_text,
        "pinned_comment": pinned_comment,
        "video_script": video_script,
        "carousel_slides": slides,
        "is_sponsored": is_sponsored,
    }


def _clean_hook_text(hook_raw: Any, clean_content: str, fallback: str = "") -> str:
    hook = re.sub(r"^(?:#quảngcáo|#quangcao)\s*[:\-–—]?\s*", "", str(hook_raw or "").strip(), flags=re.IGNORECASE).strip()
    if not hook and clean_content:
        hook = clean_content.splitlines()[0].strip()
    return hook or str(fallback or "").strip()


def _assemble_post_from_llm_item(
    item: Dict[str, Any],
    base_post: Dict[str, Any],
    style_key: str,
    brief: Dict[str, Any],
    insights: Dict[str, Any],
    channel: str,
) -> Dict[str, Any]:
    """Chuẩn hóa kết quả JSON từ LLM thành object bài viết sạch (tách riêng caption vs video_script, giữ hashtags & ad_meta)."""
    item_copy = dict(item)
    raw_content = str(item_copy.get("content") or "").strip()
    clean_content, inline_tags = _strip_trailing_hashtags_block(raw_content)
    clean_content, leaked_script = _split_caption_and_video_script(clean_content)
    if leaked_script and not str(item_copy.get("video_script") or "").strip():
        item_copy["video_script"] = leaked_script

    hook_text = _clean_hook_text(item_copy.get("hook"), clean_content, base_post.get("hook", ""))
    if hook_text and not clean_content:
        clean_content = hook_text
    elif hook_text and clean_content and not clean_content.startswith(hook_text[:22]):
        clean_content = f"{hook_text}\n\n{clean_content}"

    raw_hashtags = item_copy.get("hashtags") or base_post.get("hashtags") or inline_tags
    if isinstance(raw_hashtags, list) and inline_tags:
        raw_hashtags = list(raw_hashtags) + inline_tags

    ad_meta = _normalize_ad_meta(item_copy, style_key, brief, insights, channel)
    prev_meta = base_post.get("ad_meta") if isinstance(base_post.get("ad_meta"), dict) else {}
    merged_meta = dict(prev_meta)
    merged_meta.update(ad_meta)

    return {
        "stage": str(item_copy.get("stage") or base_post.get("stage") or "Launch"),
        "channel": channel,
        "format": str(item_copy.get("format") or base_post.get("format") or _infer_format(channel)),
        "title": _truncate_title(item_copy.get("title") or base_post.get("title") or hook_text or str(brief.get("product_name", "Bài viết")), 75),
        "hook": hook_text,
        "content": clean_content or str(base_post.get("content") or ""),
        "hashtags": _normalize_hashtags(raw_hashtags, brief, insights, max_tags=4),
        "ad_meta": merged_meta,
        "post_kind": "paid_ad" if merged_meta.get("is_sponsored") else "organic",
        "scheduled_date": str(base_post.get("scheduled_date") or brief.get("start_date", "")),
    }


class CampaignCopywriterAgent(BaseAgent):
    def __init__(self, llm_client):
        super().__init__(
            name="Campaign Copywriter Agent",
            llm_client=llm_client,
            system_prompt_path="prompts/agent2_system.txt"
        )

    def _pick_style_for_index(self, ad_style: str, idx: int) -> str:
        st = (ad_style or "auto_mix").strip().lower()
        if st in AD_STYLE_META and st != "auto_mix":
            return st
        return DEFAULT_AUTO_MIX_SEQUENCE[idx % len(DEFAULT_AUTO_MIX_SEQUENCE)]

    def plan_content_angles(
        self,
        brief: Dict[str, Any],
        insights: Dict[str, Any],
        num_posts: int = 5,
        ad_style: str = "auto_mix",
    ) -> List[Dict[str, Any]]:
        """Bước 1: Lập kế hoạch góc bài viết đa dạng chuẩn MXH Việt Nam."""
        self.log(f"Đang lập kế hoạch góc nội dung ({ad_style}) cho {num_posts} bài viết...")
        channels_str = brief.get("channels", "Facebook")
        channels = [c.strip() for c in str(channels_str).split(",") if c.strip()] or ["Facebook"]
        grounded_ctx = _build_grounded_context(brief, insights)

        if ad_style and ad_style != "auto_mix" and ad_style in AD_STYLE_META:
            style_req = f"Tất cả {num_posts} bài đều dùng phong cách `ad_style`: \"{ad_style}\" ({AD_STYLE_META[ad_style]['desc']}), nhưng góc khai thác phải hoàn toàn khác nhau."
        else:
            seq = [DEFAULT_AUTO_MIX_SEQUENCE[i % len(DEFAULT_AUTO_MIX_SEQUENCE)] for i in range(num_posts)]
            style_req = (
                f"Phối trộn ĐA DẠNG phong cách (ưu tiên Branding tối giản & Review/Seeding người dùng thật), "
                f"gợi ý lần lượt cho {num_posts} bài: {', '.join(seq)}."
            )

        prompt = (
            f"{grounded_ctx}\n\n"
            f"- Các kênh phân phối cần trải đều: {', '.join(channels)}\n"
            f"- Trụ cột nội dung gợi ý: {_compact_val(insights.get('recommended_angles') or insights.get('communication_angles'), 320)}\n"
            f"- Yêu cầu phong cách: {style_req}\n\n"
            f"Hãy lên kế hoạch chính xác {num_posts} bài đăng hoàn toàn khác nhau qua phễu Teaser → Launch → CTA.\n"
            "Mỗi `hook_idea` là 1 câu ngắn, đời thường, có cá tính như bài quảng cáo/review/fanpage thật tại Việt Nam (không văn mẫu!).\n"
            "BẮT BUỘC trả về JSON:\n"
            "{\n"
            '  "content_strategy_summary": "...",\n'
            '  "angles": [\n'
            '    {"angle_name": "...", "stage": "Teaser|Launch|CTA", "channel": "...", "ad_style": "branding|seeding_review|trend_pov|hard_sell|minigame", "angle_type": "...", "key_message": "...", "hook_idea": "..."}\n'
            "  ]\n"
            "}"
        )

        try:
            resp = self.llm_client.generate(prompt=prompt, system_instruction=ANGLE_PLANNER_SYSTEM_PROMPT)
            if isinstance(resp, dict) and isinstance(resp.get("angles"), list) and len(resp["angles"]) >= 1:
                out_angles = resp["angles"][:num_posts]
                for i, a in enumerate(out_angles):
                    if isinstance(a, dict):
                        chosen = a.get("ad_style")
                        if ad_style and ad_style != "auto_mix" and ad_style in AD_STYLE_META:
                            a["ad_style"] = ad_style
                        elif chosen not in AD_STYLE_META or chosen == "auto_mix":
                            a["ad_style"] = self._pick_style_for_index("auto_mix", i)
                return out_angles
        except Exception as e:
            self.log(f"Lỗi khi lập kế hoạch angles bằng LLM: {e}, chuyển sang fallback chuẩn hóa.")

        stages = ["Teaser", "Launch", "Launch", "Launch", "CTA"]
        prod = brief.get("product_name") or "sản phẩm"
        usp = _compact_val(insights.get("usp"), 120) or f"trải nghiệm thực tế từ {prod}"
        fallback_angles = []
        for i in range(max(1, num_posts)):
            ch = channels[i % len(channels)]
            st_key = self._pick_style_for_index(ad_style, i)
            st_label = AD_STYLE_META[st_key]["label"]
            hooks_map = {
                "branding": f"Giữa một ngày bận rộn, đôi khi chỉ cần {prod} là đủ nhẹ lòng.",
                "seeding_review": f"Mới thử {prod} hôm nay, chia sẻ nhanh cảm nhận thật cho ai đang phân vân.",
                "trend_pov": f"POV: Đang phân vân không biết chọn gì thì vớ ngay {prod}.",
                "hard_sell": f"{prod} — gọn nhẹ, dễ dùng mỗi ngày, giá rõ ràng.",
                "minigame": f"Hỏi thật: team bạn chọn gu nào khi thử {prod}?",
            }
            fallback_angles.append({
                "angle_name": f"Góc {i+1}: {st_label}",
                "stage": stages[i % len(stages)],
                "channel": ch,
                "ad_style": st_key,
                "angle_type": st_label,
                "key_message": usp,
                "hook_idea": hooks_map.get(st_key, f"Một góc nhìn thực tế về {prod}"),
            })
        return fallback_angles

    def _build_offline_fallback_post(
        self,
        angle: Dict[str, Any],
        brief: Dict[str, Any],
        channel: str,
        scheduled_date: str,
        insights: Optional[Dict[str, Any]] = None,
        ad_style: str = "branding",
    ) -> Dict[str, Any]:
        """Fallback ngắn gọn tự nhiên bám dữ liệu thật (chỉ dùng khi offline/429/timeout)."""
        insights = insights or {}
        style_key = ad_style if ad_style in AD_STYLE_META and ad_style != "auto_mix" else "branding"
        brand = _resolve_brand_display_name(brief, insights)
        prod = brief.get("product_name") or insights.get("product_name") or brand
        stage = str(angle.get("stage") or "Launch")
        hook = str(angle.get("hook_idea") or f"Một lựa chọn nhẹ nhàng hơn với {prod}.").strip()
        usp = _compact_val(angle.get("key_message") or insights.get("usp"), 140)
        cons = _compact_val(insights.get("cons"), 110)
        price = _compact_val(insights.get("price"), 60)
        market = _compact_val(insights.get("target_market"), 90)

        ch_low = (channel or "").lower()
        video_script = ""
        if any(k in ch_low for k in ("tiktok", "reels", "youtube", "shorts")):
            video_script = "\n\n".join([
                f"[0–3s] Cận cảnh cầm {prod} ngoài đời thật.\nText: {brand.upper()}\nThoại: \"{hook}\"",
                f"[3–12s] Mở và dùng thử ngay tại chỗ.\nThoại: \"{usp or f'Dùng thử {prod} thấy khá gọn và dễ chịu.'}\"",
                f"[12–22s] Chia sẻ điểm thích nhất{f' (lưu ý: {cons})' if cons else ''}.\nThoại: \"{f'Giá khoảng {price}.' if price else 'Dùng hằng ngày rất tiện.'}\"",
                "[22–28s] Ai thử rồi comment cảm nhận bên dưới nha!",
            ])

        if style_key == "seeding_review":
            parts = [
                hook,
                f"Mình mới ghé mua thử {prod}{f' ({price})' if price else ''} vì thấy nhiều bạn nhắc. Ấn tượng đầu là {usp.lower() if usp else 'khá dễ dùng, gọn nhẹ'}.",
            ]
            if cons:
                parts.append(f"Điểm lưu ý nhỏ: {cons}.")
            parts.append("Cá nhân mình thấy đáng thử nếu bạn muốn đổi gió nhẹ nhàng hơn. Ai uống/dùng rồi cho mình xin thêm review nha!")
            content = "\n\n".join(parts)
        elif style_key == "trend_pov":
            content = "\n\n".join([
                hook,
                usp or f"Đổi sang {prod} cho nhẹ đầu hẳn.",
                f"Tag nhẹ đứa bạn hay ngồi cạnh để rủ thử chung{f' ({price})' if price else ''} 👇",
            ])
        elif style_key == "minigame":
            content = "\n\n".join([
                hook,
                f"Bên A: giữ thói quen cũ.\nBên B: đổi qua {prod} cho nhẹ nhàng hơn.",
                "Comment A hoặc B + tag 1 người bạn để xem team nào đông hơn nha 👇",
            ])
        elif style_key == "hard_sell":
            bullets = [f"• {usp[:80]}" if usp else f"• Trải nghiệm gọn nhẹ từ {brand}"]
            if price:
                bullets.append(f"• Giá: {price}")
            if market:
                bullets.append(f"• Có tại: {market[:65]}")
            content = "\n\n".join([hook, "\n".join(bullets), "Đặt thử ngay hôm nay 👇"])
        else:  # branding
            line2 = usp if usp else f"{prod} — tối giản cho nhịp sống hằng ngày."
            line3 = f"{price}. Có mặt tại {market}." if (price and market) else (f"{price}." if price else f"Trải nghiệm cùng {brand}.")
            content = "\n\n".join([hook, line2, line3])

        ad_meta = _normalize_ad_meta({"video_script": video_script}, style_key, brief, insights, channel)
        return {
            "stage": stage,
            "channel": channel,
            "format": _infer_format(channel, angle.get("angle_type", "")),
            "title": _truncate_title(hook, 75),
            "hook": hook,
            "content": content,
            "hashtags": _normalize_hashtags([], brief, insights, max_tags=4),
            "ad_meta": ad_meta,
            "post_kind": "paid_ad" if ad_meta.get("is_sponsored") else "organic",
            "scheduled_date": scheduled_date or brief.get("start_date", ""),
            "fallback_used": True,
        }

    def generate_single_post(
        self,
        angle: Dict[str, Any],
        brief: Dict[str, Any],
        channel: str,
        scheduled_date: str = "",
        brand_id: str = "default",
        few_shot_examples: Optional[List[Dict[str, Any]]] = None,
        insights: Optional[Dict[str, Any]] = None,
        brand_rule: Optional[Dict[str, Any]] = None,
        ad_style: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Bước 2: Sáng tạo 01 bài quảng cáo MXH thực tế kèm đầy đủ `ad_meta`."""
        insights = insights or brief.get("_insights") or {}
        brand_rule = brand_rule or brief.get("_brand_rule") or {}
        stage = str(angle.get("stage", "Launch"))
        raw_style = (ad_style or angle.get("ad_style") or "branding").strip().lower()
        style_key = raw_style if raw_style in AD_STYLE_META and raw_style != "auto_mix" else "branding"
        angle_type = str(angle.get("angle_type") or AD_STYLE_META[style_key]["label"])
        fmt = _infer_format(channel, angle_type)

        if few_shot_examples is None:
            try:
                human_edits = search_brand_memory(brand_id=brand_id, query=angle.get("key_message", ""), channel=channel, memory_type="human_edit", top_k=2)
                top_posts = search_brand_memory(brand_id=brand_id, query=angle.get("key_message", ""), channel=channel, memory_type="top_performing", top_k=1)
                few_shot_examples = human_edits + top_posts
            except Exception as e_rag:
                logger.debug(f"Không thể truy vấn memory RAG: {e_rag}")
                few_shot_examples = []

        few_shot_prompt = ""
        if few_shot_examples:
            few_shot_prompt = "\n=== MẪU VĂN PHONG THƯƠNG HIỆU ĐÃ DUYỆT ===\n"
            for idx, ex in enumerate(few_shot_examples[:2], 1):
                if ex.get("feedback_note"):
                    few_shot_prompt += f"- Ghi chú #{idx}: {ex['feedback_note']}\n"
                few_shot_prompt += f"{str(ex.get('improved_text') or '')[:320]}\n\n"

        grounded_ctx = _build_grounded_context(brief, insights, channel=channel, brand_rule=brand_rule)
        channel_guide = _build_channel_guide(channel, stage, style_key)
        custom_note = str(angle.get("custom_note") or "").strip()

        prompt = (
            f"Viết DUY NHẤT 01 bài đăng mạng xã hội THẬT (đăng chạy được ngay, không có mùi AI):\n\n"
            f"{grounded_ctx}\n\n"
            f"=== ĐỀ BÀI ===\n"
            f"- Kênh: {channel} | Giai đoạn: {stage} | Phong cách: {AD_STYLE_META[style_key]['label']} (`{style_key}`)\n"
            f"- Góc tiếp cận: {angle.get('angle_name') or angle_type}\n"
            f"- 1 ý đinh chính: {angle.get('key_message')}\n"
            f"- Gợi ý Hook (viết lại tự nhiên hơn nếu cần): {angle.get('hook_idea')}\n"
            f"{(f'- Ghi chú thêm từ người dùng: {custom_note}' + chr(10)) if custom_note else ''}\n"
            f"=== QUY CHUẨN PHONG CÁCH & KÊNH ===\n"
            f"{channel_guide}\n"
            f"{few_shot_prompt}\n"
            "NHẮC LẠI BẮT BUỘC:\n"
            "1. Tuân thủ ĐÚNG độ dài ngắn-gọn của phong cách ở trên — KHÔNG biến bài thành đoạn văn quảng cáo dài dòng kiểu AI.\n"
            "2. Không gọi tên riêng persona, không chèn tên sàn TMĐT ngoài brief, không liệt kê % thành phần khô khan.\n"
            "3. Điền ĐỦ `headline`, `description`, `cta_button`, `visual_text` (<= 8 từ in hoa đặt lên ảnh), `pinned_comment` (comment ghim giá/chỗ mua tự nhiên).\n"
            "4. Chỉ dùng 3–4 hashtag sạch liên quan thương hiệu/sản phẩm (KHÔNG dùng #MarketingAI hay #AuraAI).\n\n"
            "TRẢ VỀ DUY NHẤT 1 JSON OBJECT PHẲNG:\n"
            "{\n"
            '  "title": "...",\n'
            '  "hook": "...",\n'
            '  "content": "CHỈ caption đăng công khai (KHÔNG chứa [0-3s], Cận cảnh, Góc quay, Thoại:)",\n'
            '  "video_script": "Kịch bản quay video tách riêng (chỉ khi kênh TikTok/Reels/Shorts, còn lại để rỗng \\"\\")",\n'
            '  "headline": "...",\n'
            '  "description": "...",\n'
            '  "cta_button": "Mua ngay|Gửi tin nhắn|Tìm hiểu thêm|Đặt ngay|Nhận ưu đãi|Xem thêm",\n'
            '  "visual_text": "...",\n'
            '  "pinned_comment": "...",\n'
            '  "carousel_slides": ["Slide 1: ...", "Slide 2: ...", "Slide 3: ...", "Slide 4: ..."],\n'
            f'  "is_sponsored": {"true" if AD_STYLE_META[style_key]["default_sponsored"] else "false"},\n'
            f'  "stage": "{stage}",\n'
            f'  "channel": "{channel}",\n'
            f'  "format": "{fmt}",\n'
            '  "hashtags": ["#Tag1", "#Tag2", "#Tag3"]\n'
            "}"
        )

        try:
            resp = self.llm_client.generate(prompt=prompt, system_instruction=SINGLE_POST_SYSTEM_PROMPT)
            item = _extract_single_post_dict(resp)
            if item:
                base = {
                    "stage": stage,
                    "format": fmt,
                    "scheduled_date": scheduled_date or brief.get("start_date", ""),
                }
                return _assemble_post_from_llm_item(item, base, style_key, brief, insights, channel)
            logger.warning(f"LLM trả response không có trường content hợp lệ: {type(resp).__name__}")
        except Exception as e:
            logger.warning(f"Lỗi khi sinh post bằng LLM: {e}")

        return self._build_offline_fallback_post(angle, brief, channel, scheduled_date, insights=insights, ad_style=style_key)

    def revise_post(
        self,
        post: Dict[str, Any],
        violations: List[Dict[str, Any]],
        suggestions: str,
        brand_rule: Dict[str, Any],
        brief: Optional[Dict[str, Any]] = None,
        insights: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Bước 3: Viết lại bài viết dựa trên góp ý của Agent 03 trong Reflection Loop (giữ nguyên phong cách & ad_meta)."""
        self.log(f"Đang sửa đổi bài viết theo phản hồi của Brand Auditor ({len(violations)} lỗi)...")
        violations_text = ""
        for v in violations:
            if isinstance(v, dict):
                violations_text += (
                    f"- [{v.get('article_code', 'Rule')}] {v.get('offending_text', v.get('violation_type', 'Vi phạm'))} "
                    f"→ Gợi ý: {v.get('suggested_fix', v.get('suggestion', ''))}\n"
                )

        prev_meta = post.get("ad_meta") if isinstance(post.get("ad_meta"), dict) else {}
        style_key = prev_meta.get("ad_style") or "branding"
        channel = str(post.get("channel", "Facebook"))
        stage = str(post.get("stage", "Launch"))
        grounded_ctx = _build_grounded_context(brief or {}, insights or {}, channel=channel, brand_rule=brand_rule) if (brief or insights) else ""
        channel_guide = _build_channel_guide(channel, stage, style_key)

        prompt = (
            "Hãy VIẾT LẠI bài đăng sau để xử lý hết lỗi vi phạm & làm giọng văn TỰ NHIÊN, NGẮN GỌN hơn như người thật viết:\n\n"
            f"=== BÀI HIỆN TẠI ===\n"
            f"Kênh: {channel} | Giai đoạn: {stage} | Phong cách: {style_key}\n"
            f"Tiêu đề: {post.get('title')}\n"
            f"Nội dung:\n{post.get('content')}\n\n"
            f"=== LỖI / GÓP Ý CẦN SỬA ===\n{violations_text or '- Giảm mùi AI, viết gọn và đời thường hơn.'}\n"
            f"Góp ý chung: {suggestions}\n\n"
            f"{grounded_ctx}\n\n"
            f"{channel_guide}\n\n"
            "LƯU Ý: KHÔNG đặt #QuảngCáo ở đầu câu Hook (để ở mảng `hashtags`), KHÔNG nhét kịch bản quay video `[0-3s]`/`Thoại:` vào `content` (để riêng ở `video_script`), và KHÔNG tự bịa quan hệ đối tác với thương hiệu khác!\n"
            "TRẢ VỀ DUY NHẤT 1 JSON OBJECT PHẲNG gồm đầy đủ: title, hook, content, video_script, headline, description, cta_button, visual_text, pinned_comment, carousel_slides, is_sponsored, stage, channel, format, hashtags."
        )

        try:
            resp = self.llm_client.generate(prompt=prompt, system_instruction=SINGLE_POST_SYSTEM_PROMPT)
            item = _extract_single_post_dict(resp)
            if item:
                assembled = _assemble_post_from_llm_item(item, post, style_key, brief or {}, insights or {}, channel)
                revised = dict(post)
                revised.update(assembled)
                revised.pop("fallback_used", None)
                return revised
        except Exception as e:
            logger.warning(f"Lỗi khi viết lại post bằng LLM: {e}")

        clean_content = post.get("content", "")
        for v in violations:
            if not isinstance(v, dict):
                continue
            bad_word = v.get("offending_text") or v.get("violation_type")
            fix = v.get("suggested_fix") or "dễ chịu hằng ngày"
            if bad_word and bad_word in clean_content:
                clean_content = clean_content.replace(bad_word, fix)
        revised = dict(post)
        revised["content"] = clean_content
        return revised

    def edit_post_with_ai(
        self,
        current_draft: Dict[str, Any],
        instruction: str,
        scope: str = "all",
        ad_style: str = "keep",
        brief: Optional[Dict[str, Any]] = None,
        insights: Optional[Dict[str, Any]] = None,
        brand_rule: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Chỉnh sửa trực tiếp bản thảo đang có theo yêu cầu tự nhiên của người dùng."""
        brief = brief or {}
        insights = insights or {}
        brand_rule = brand_rule or {}
        prev_meta = dict(current_draft.get("ad_meta") or {})
        channel = str(current_draft.get("channel") or "Facebook")
        stage = str(current_draft.get("stage") or "Launch")

        cur_style = str(prev_meta.get("ad_style") or "branding").lower()
        target_style = ad_style.strip().lower() if ad_style and ad_style != "keep" else cur_style
        if target_style not in AD_STYLE_META or target_style == "auto_mix":
            target_style = "branding"

        valid_scope = scope if scope in ("all", "caption", "ad_kit", "video_script") else "all"
        grounded_ctx = _build_grounded_context(brief, insights, channel=channel, brand_rule=brand_rule)
        style_guide = _build_style_guide(target_style)

        draft_snapshot = {
            "title": current_draft.get("title") or "",
            "hook": current_draft.get("hook") or "",
            "content": current_draft.get("content") or "",
            "hashtags": current_draft.get("hashtags") or [],
            "headline": prev_meta.get("headline") or "",
            "description": prev_meta.get("description") or "",
            "cta_button": prev_meta.get("cta_button") or "Tìm hiểu thêm",
            "visual_text": prev_meta.get("visual_text") or "",
            "pinned_comment": prev_meta.get("pinned_comment") or "",
            "video_script": prev_meta.get("video_script") or "",
            "carousel_slides": prev_meta.get("carousel_slides") or [],
            "is_sponsored": bool(prev_meta.get("is_sponsored")),
        }

        prompt = (
            f"Hãy CHỈNH SỬA bản thảo hiện tại theo đúng yêu cầu dưới đây:\n\n"
            f"=== YÊU CẦU CHỈNH SỬA CỦA NGƯỜI DÙNG ===\n"
            f"- Lệnh sửa: {instruction.strip()}\n"
            f"- Phạm vi chỉnh sửa (`scope`): {valid_scope}\n"
            f"- Phong cách đích: {AD_STYLE_META[target_style]['label']} (`{target_style}`)\n\n"
            f"=== BẢN THẢO HIỆN TẠI (CẦN GIỮ Ý TỐT & SỬA ĐÚNG CHỖ YÊU CẦU) ===\n"
            f"{json.dumps(draft_snapshot, ensure_ascii=False, indent=2)}\n\n"
            f"{grounded_ctx}\n\n"
            f"=== CHUẨN PHONG CÁCH ĐÍCH ===\n{style_guide}\n\n"
            "TRẢ VỀ DUY NHẤT 1 JSON OBJECT PHẲNG gồm: change_summary, title, hook, content, video_script, headline, description, cta_button, visual_text, pinned_comment, carousel_slides, is_sponsored, hashtags."
        )

        try:
            resp = self.llm_client.generate(prompt=prompt, system_instruction=AI_EDIT_SYSTEM_PROMPT)
            item = _extract_single_post_dict(resp)
            # Khi scope == video_script, LLM có thể trả content giống cũ hoặc để trống và chỉ sửa video_script
            if not item and isinstance(resp, dict) and valid_scope == "video_script" and resp.get("video_script"):
                item = dict(resp)
                item["content"] = draft_snapshot["content"]
            if item:
                assembled = _assemble_post_from_llm_item(
                    item,
                    {**current_draft, "ad_meta": prev_meta, "hashtags": draft_snapshot["hashtags"]},
                    target_style,
                    brief,
                    insights,
                    channel,
                )
                edited_meta = dict(prev_meta)
                edited_meta.update(assembled.get("ad_meta") or {})
                if current_draft.get("ad_meta", {}).get("brand_display_name") and not item.get("brand_display_name"):
                    edited_meta["brand_display_name"] = current_draft["ad_meta"]["brand_display_name"]

                # Bảo toàn các trường ngoài phạm vi `scope` để tránh AI sửa lan tràn ngoài ý muốn
                if valid_scope == "caption":
                    for k in ("headline", "description", "cta_button", "visual_text", "pinned_comment", "video_script", "carousel_slides", "is_sponsored"):
                        if k in draft_snapshot:
                            edited_meta[k] = draft_snapshot[k]
                elif valid_scope == "ad_kit":
                    assembled["title"] = draft_snapshot["title"] or assembled["title"]
                    assembled["hook"] = draft_snapshot["hook"] or assembled["hook"]
                    assembled["content"] = draft_snapshot["content"] or assembled["content"]
                    assembled["hashtags"] = draft_snapshot["hashtags"] or assembled["hashtags"]
                    edited_meta["video_script"] = draft_snapshot["video_script"]
                elif valid_scope == "video_script":
                    assembled["title"] = draft_snapshot["title"] or assembled["title"]
                    assembled["hook"] = draft_snapshot["hook"] or assembled["hook"]
                    assembled["content"] = draft_snapshot["content"] or assembled["content"]
                    assembled["hashtags"] = draft_snapshot["hashtags"] or assembled["hashtags"]
                    for k in ("headline", "description", "cta_button", "visual_text", "pinned_comment", "carousel_slides", "is_sponsored"):
                        edited_meta[k] = draft_snapshot[k]

                assembled["ad_meta"] = edited_meta
                assembled["post_kind"] = "paid_ad" if edited_meta.get("is_sponsored") else "organic"
                change_summary = str((resp or {}).get("change_summary") or item.get("change_summary") or "").strip()
                if not change_summary:
                    change_summary = f"Đã chỉnh sửa theo yêu cầu: {instruction.strip()[:90]}"
                return {"post": assembled, "change_summary": change_summary, "fallback_used": False}
        except Exception as e:
            logger.warning(f"Lỗi khi AI chỉnh sửa bài viết: {e}")

        # Fallback offline an toàn (dùng khi TESTING=1 hoặc Gemini tạm gián đoạn)
        edited_cap, leaked_script = _split_caption_and_video_script(draft_snapshot["content"])
        instr_low = instruction.lower()
        notes = []
        if any(k in instr_low for k in ("ngắn", "rút gọn", "gọn")):
            paras = [p.strip() for p in re.split(r"\n{2,}", edited_cap) if p.strip()]
            if len(paras) > 3:
                edited_cap = "\n\n".join(paras[:3])
                notes.append("rút gọn còn 3 đoạn chính")
        for bad, rep in (("số 1", "được yêu thích"), ("tốt nhất", "chất lượng cao"), ("duy nhất", "nổi bật"), ("cam kết 100%", "hỗ trợ rõ rệt"), ("trị dứt điểm", "hỗ trợ làm dịu")):
            if bad in edited_cap.lower():
                edited_cap = re.sub(re.escape(bad), rep, edited_cap, flags=re.IGNORECASE)
                notes.append("thay thế cụm từ dễ vi phạm")
        hook_out = _clean_hook_text(draft_snapshot["hook"], edited_cap)
        fallback_meta = dict(prev_meta)
        fallback_meta["ad_style"] = target_style
        fallback_meta["ad_style_label"] = AD_STYLE_META[target_style]["label"]
        fallback_meta["ad_style_short"] = AD_STYLE_META[target_style]["short"]
        if leaked_script and not fallback_meta.get("video_script"):
            fallback_meta["video_script"] = leaked_script
        return {
            "post": {
                **current_draft,
                "stage": stage,
                "channel": channel,
                "title": draft_snapshot["title"],
                "hook": hook_out,
                "content": edited_cap or draft_snapshot["content"],
                "hashtags": _normalize_hashtags(draft_snapshot["hashtags"], brief, insights, max_tags=4),
                "ad_meta": fallback_meta,
                "post_kind": "paid_ad" if fallback_meta.get("is_sponsored") else "organic",
            },
            "change_summary": "Đã chuẩn hóa nhanh ngoại tuyến (" + (", ".join(notes) if notes else "tách sạch kịch bản & giữ bố cục gọn") + ").",
            "fallback_used": True,
        }

    def build_user_prompt(self, input_data: Dict[str, Any]) -> str:
        """Tương thích với base flow v2.4."""
        brief = input_data.get("brief", {})
        insights = input_data.get("insights", {})
        brand_rule = input_data.get("brand_rule", {})
        grounded_ctx = _build_grounded_context(brief, insights, brand_rule=brand_rule)
        return (
            f"{grounded_ctx}\n\n"
            f"- Các góc tiếp cận: {_compact_val(insights.get('communication_angles') or insights.get('recommended_angles'), 350)}\n"
            f"- Kênh phân phối: {brief.get('channels')}\n\n"
            "Viết danh sách bài đăng MXH Việt Nam thật (ngắn gọn, đời thường, phối hợp Branding tối giản + Review thật + POV + Chốt đơn).\n"
            "BẮT BUỘC trả về JSON có key 'posts' và 'content_strategy_summary'."
        )

    def execute(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        brief = input_data.get("brief", {})
        insights = input_data.get("insights", {})
        brand_rule = input_data.get("brand_rule", {})
        num_posts = input_data.get("num_posts", 5)
        ad_style = (input_data.get("ad_style") or brief.get("ad_style") or "auto_mix").strip().lower()

        self.log(f"Bắt đầu Per-Post Content Engine (style={ad_style}) cho chiến dịch: {brief.get('name')}")
        angles = self.plan_content_angles(brief, insights, num_posts=num_posts, ad_style=ad_style)
        self.log(f"Đã lập kế hoạch {len(angles)} góc bài viết thực chiến.")

        posts = []
        start_date_str = brief.get("start_date", "")
        try:
            start_dt = datetime.strptime(str(start_date_str)[:10], "%Y-%m-%d")
        except Exception:
            start_dt = datetime.now()

        for idx, angle in enumerate(angles):
            channel = str(angle.get("channel") or "Facebook").strip()
            row_style = angle.get("ad_style") or self._pick_style_for_index(ad_style, idx)
            post_date = (start_dt + timedelta(days=idx * 2)).strftime("%Y-%m-%d")
            self.log(f"Đang sinh bài {idx + 1}/{len(angles)} [{channel} • {row_style}]...")

            post = self.generate_single_post(
                angle=angle,
                brief=brief,
                channel=channel,
                scheduled_date=post_date,
                brand_id=str(brief.get("id", "default")),
                insights=insights,
                brand_rule=brand_rule,
                ad_style=row_style,
            )
            posts.append(post)

        ai_count = sum(1 for p in posts if not p.get("fallback_used"))
        output = {
            "content_strategy_summary": (
                f"Đã tạo {len(posts)} bài quảng cáo MXH chuẩn thực tế ({ai_count}/{len(posts)} sinh bằng AI, "
                f"chế độ: {AD_STYLE_META.get(ad_style, AD_STYLE_META['auto_mix'])['label']}), kèm đầy đủ Headline, nút CTA, Text trên ảnh & Comment ghim."
            ),
            "posts": posts,
        }

        valid, err = self.validate_output(output)
        if not valid:
            self.log(f"Cảnh báo validate output Agent 2: {err}")

        return output

    def validate_output(self, output: Dict[str, Any]) -> Tuple[bool, str]:
        return validate_agent2_output(output)
