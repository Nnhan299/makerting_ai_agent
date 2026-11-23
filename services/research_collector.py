"""
AuraAI v3.1 — Phase 3A: Grounded Research Collector (Thu thập dữ liệu có nguồn).
Tôn trọng tuyệt đối nguyên tắc trung thực, robots.txt, chống SSRF và lưu URL nguồn + thời điểm truy cập:
1. Đọc tài liệu người dùng tải lên: PDF (pypdf), Excel (.xlsx via openpyxl), CSV, Word (.docx), TXT/MD, ảnh.
2. Tải và trích xuất URL người dùng cung cấp:
   - Chặn SSRF (IP nội bộ, localhost, 169.254.*, 10.*, 172.16-31.*, 192.168.*, non-http/https).
   - Kiểm tra `robots.txt` qua `urllib.robotparser.RobotFileParser` trước khi tải.
3. Tra cứu web tự động có nguồn (khi người dùng bật `enable_web_search`):
   - Adapter 1: Google Gemini Search Grounding (`tools: [{"google_search": {}}]`) — trích xuất groundingChunks thật.
   - Adapter 2 (tùy chọn miễn phí nếu cấu hình): Tavily Search (`TAVILY_API_KEY`) / Brave Search (`BRAVE_SEARCH_API_KEY`).
   - Adapter 3 (miễn phí 100%, không cần key): Google News RSS (`news.google.com/rss/search`) — tin tức & báo cáo thị trường Việt Nam/quốc tế thật kèm nhà xuất bản, ngày đăng, URL.
   - Adapter 4 (miễn phí 100%, không cần key): Wikipedia API (`vi.wikipedia.org` / `en.wikipedia.org`) — kiến thức nền ngành hàng/thành phần kèm URL chuẩn.
Mọi nguồn đều lưu rõ `url`, `title`, `source_type`, `provider`, `accessed_at` (ISO 8601), `snippet`.
"""

import csv
import ipaddress
import json
import logging
import os
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("ResearchCollector")

USER_AGENT = "AuraAI-MarketResearch/3.1 (+https://auraai.local; respects-robots-txt)"


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def is_safe_public_url(url: str) -> Tuple[bool, str]:
    """Chặn SSRF: chỉ cho phép http/https trỏ ra địa chỉ công khai."""
    if not url or not isinstance(url, str):
        return False, "URL rỗng."
    url = url.strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False, f"Giao thức không được phép: {parsed.scheme}"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "URL thiếu hostname."
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local") or host.endswith(".internal"):
        return False, f"Từ chối truy cập host nội bộ: {host}"
    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            return False, f"Từ chối IP nội bộ/riêng tư: {host}"
    except ValueError:
        # Hostname tên miền — kiểm tra DNS nếu có thể
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
            for info in infos[:4]:
                addr = info[4][0]
                ip_obj = ipaddress.ip_address(addr)
                if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
                    return False, f"Tên miền {host} trỏ về IP nội bộ ({addr})."
        except Exception:
            # Không chặn nếu DNS tạm lỗi lúc offline; bước fetch sẽ báo lỗi mạng
            pass
    return True, "ok"


def check_robots_txt(url: str, timeout: float = 5.0) -> Tuple[bool, str]:
    """Kiểm tra robots.txt của domain trước khi tải trang. Tôn trọng quy tắc Disallow."""
    parsed = urllib.parse.urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    try:
        req = urllib.request.Request(robots_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status >= 400:
                return True, "robots_unavailable_allow"
            raw = resp.read(65536).decode("utf-8", errors="ignore")
        rp.parse(raw.splitlines())
        allowed = rp.can_fetch(USER_AGENT, url) and rp.can_fetch("*", url)
        return allowed, ("allowed" if allowed else "disallowed_by_robots_txt")
    except urllib.error.HTTPError as he:
        if he.code in (401, 403):
            return False, f"robots_http_{he.code}"
        return True, f"robots_http_{he.code}_allow"
    except Exception:
        return True, "robots_unreachable_allow"


def fetch_user_url(url: str, timeout: float = 10.0) -> Dict[str, Any]:
    """Tải nội dung sạch từ URL người dùng cung cấp sau khi kiểm tra SSRF và robots.txt."""
    accessed_at = _now_iso()
    safe, reason = is_safe_public_url(url)
    if not safe:
        return {
            "ok": False,
            "url": url,
            "accessed_at": accessed_at,
            "error": reason,
            "source_type": "user_url",
            "robots_allowed": False,
        }

    robots_ok, robots_note = check_robots_txt(url, timeout=min(5.0, timeout))
    if not robots_ok:
        return {
            "ok": False,
            "url": url,
            "accessed_at": accessed_at,
            "error": f"URL bị hạn chế thu thập theo robots.txt ({robots_note}).",
            "source_type": "user_url",
            "robots_allowed": False,
        }

    try:
        from bs4 import BeautifulSoup
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
                "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw_bytes = resp.read(512_000)
        text_raw = raw_bytes.decode("utf-8", errors="ignore")
        if "html" in ctype or "<html" in text_raw[:500].lower():
            soup = BeautifulSoup(text_raw, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "svg"]):
                tag.decompose()
            title = (soup.title.string.strip() if soup.title and soup.title.string else "") or url
            desc_tag = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
            meta_desc = desc_tag.get("content", "").strip() if desc_tag else ""
            chunks = [el.get_text(" ", strip=True) for el in soup.find_all(["h1", "h2", "h3", "p", "li", "td"]) if el.get_text(strip=True)]
            body = re.sub(r"\s{2,}", " ", "\n".join(chunks))[:5000]
            snippet = (meta_desc or body[:320]).strip()
        else:
            title = url
            body = text_raw[:5000]
            snippet = body[:320].strip()

        return {
            "ok": True,
            "url": url,
            "title": title[:200],
            "snippet": snippet[:400],
            "text": body,
            "accessed_at": accessed_at,
            "source_type": "user_url",
            "provider": "direct_url_fetch",
            "robots_allowed": True,
            "robots_note": robots_note,
        }
    except Exception as e:
        return {
            "ok": False,
            "url": url,
            "accessed_at": accessed_at,
            "error": f"Không thể tải nội dung từ URL: {str(e)[:180]}",
            "source_type": "user_url",
            "robots_allowed": True,
        }


def extract_uploaded_document(file_path: str, original_name: Optional[str] = None) -> Dict[str, Any]:
    """Trích xuất văn bản có cấu trúc từ file upload: PDF, Excel (.xlsx), CSV, DOCX, TXT/MD, Ảnh."""
    accessed_at = _now_iso()
    fname = original_name or os.path.basename(file_path)
    ext = os.path.splitext(fname)[1].lower()
    if not os.path.exists(file_path):
        return {"ok": False, "title": fname, "error": "File không tồn tại.", "accessed_at": accessed_at}

    extracted = ""
    doc_kind = "document"
    try:
        if ext == ".pdf":
            doc_kind = "pdf"
            import pypdf
            reader = pypdf.PdfReader(file_path)
            parts = []
            for idx, page in enumerate(reader.pages[:25], 1):
                t = (page.extract_text() or "").strip()
                if t:
                    parts.append(f"[Trang {idx}] {t}")
            extracted = "\n\n".join(parts)[:12000]
        elif ext in (".xlsx", ".xlsm"):
            doc_kind = "excel"
            import openpyxl
            wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
            lines = []
            for sheet_name in wb.sheetnames[:5]:
                ws = wb[sheet_name]
                lines.append(f"=== Sheet: {sheet_name} ===")
                row_count = 0
                for row in ws.iter_rows(values_only=True):
                    vals = [str(c).strip() for c in row if c is not None and str(c).strip()]
                    if vals:
                        lines.append(" | ".join(vals))
                        row_count += 1
                    if row_count >= 120:
                        break
            wb.close()
            extracted = "\n".join(lines)[:12000]
        elif ext == ".csv":
            doc_kind = "csv"
            lines = []
            with open(file_path, "r", encoding="utf-8-sig", errors="ignore", newline="") as f:
                reader = csv.reader(f)
                for idx, row in enumerate(reader):
                    if idx >= 150:
                        break
                    vals = [c.strip() for c in row if c.strip()]
                    if vals:
                        lines.append(" | ".join(vals))
            extracted = "\n".join(lines)[:12000]
        elif ext == ".docx":
            doc_kind = "docx"
            import docx
            d = docx.Document(file_path)
            parts = [p.text.strip() for p in d.paragraphs if p.text.strip()]
            for tbl in d.tables[:10]:
                for row in tbl.rows[:50]:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
            extracted = "\n".join(parts)[:12000]
        elif ext in (".txt", ".md", ".json"):
            doc_kind = "text"
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                extracted = f.read(12000)
        elif ext in (".png", ".jpg", ".jpeg", ".webp"):
            doc_kind = "image"
            from PIL import Image
            with Image.open(file_path) as im:
                w, h = im.size
                fmt = im.format or ext.upper().lstrip(".")
            ocr_text = ""
            ocr_status = "unavailable"
            api_key = os.getenv("GEMINI_API_KEY", "").strip()
            if api_key and not api_key.startswith("your_") and os.getenv("TESTING") != "1":
                try:
                    import google.generativeai as genai
                    genai.configure(api_key=api_key)
                    with Image.open(file_path) as im_ocr:
                        vision_model = genai.GenerativeModel(os.getenv("LLM_MODEL", "gemini-3.6-flash"))
                        resp = vision_model.generate_content(
                            [
                                "Hãy trích xuất chính xác toàn bộ văn bản, bảng số liệu, giá bán, thành phần và thông số nhìn thấy trong hình ảnh này bằng tiếng Việt. Chỉ ghi những gì thực sự hiển thị, không suy đoán.",
                                im_ocr,
                            ],
                            request_options={"timeout": 20},
                        )
                        ocr_text = (getattr(resp, "text", "") or "").strip()[:10000]
                        if ocr_text:
                            ocr_status = "ok"
                except Exception as exc_ocr:
                    logger.warning(f"OCR ảnh tài liệu ({fname}) thất bại: {exc_ocr}")
                    ocr_status = "error"

            if ocr_text:
                extracted = f"[OCR Vision từ {fname} ({w}x{h}px {fmt})]\n{ocr_text}"
            else:
                extracted = (
                    f"Hình ảnh đính kèm: {fname} ({w}x{h}px, định dạng {fmt}). "
                    f"[Chưa trích xuất được chữ trên ảnh — ocr_status={ocr_status}; cần cấu hình GEMINI_API_KEY để bật OCR Vision]."
                )
        else:
            return {
                "ok": False,
                "title": fname,
                "error": f"Định dạng tài liệu '{ext}' chưa được hỗ trợ.",
                "accessed_at": accessed_at,
            }

        return {
            "ok": True,
            "title": fname,
            "doc_kind": doc_kind,
            "file_path": file_path,
            "snippet": extracted[:360],
            "text": extracted,
            "char_count": len(extracted),
            "accessed_at": accessed_at,
            "source_type": "uploaded_document",
            "provider": f"file_upload_{doc_kind}",
        }
    except Exception as e:
        return {
            "ok": False,
            "title": fname,
            "error": f"Lỗi bóc tách tài liệu ({ext}): {str(e)[:180]}",
            "accessed_at": accessed_at,
        }


# ============================================================
# === WEB SEARCH ADAPTERS (GROUNDED, REAL URL + TIMESTAMP) ===
# ============================================================

def search_gemini_grounding(query: str, max_results: int = 5, timeout: float = 18.0) -> Dict[str, Any]:
    """
    Adapter 1: Google Gemini Google Search Grounding (chính thức).
    Trích xuất URL nguồn thật từ `groundingMetadata.groundingChunks`.
    """
    accessed_at = _now_iso()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or os.getenv("TESTING") == "1":
        return {
            "provider": "gemini_google_search",
            "ok": False,
            "sources": [],
            "reason": "Chưa cấu hình GEMINI_API_KEY hoặc đang ở chế độ test offline.",
            "accessed_at": accessed_at,
        }

    models_to_try = [
        os.getenv("GEMINI_GROUNDING_MODEL", "").strip() or "gemini-3.6-flash",
        "gemini-3.5-flash",
    ]
    models_to_try = list(dict.fromkeys([m for m in models_to_try if m]))

    last_err = ""
    for model in models_to_try:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{
                "parts": [{
                    "text": (
                        f"Tìm kiếm thông tin thị trường mới nhất, có số liệu đáng tin cậy cho truy vấn sau: {query}. "
                        "Tóm tắt ngắn gọn 4-6 gạch đầu dòng bằng tiếng Việt, chỉ dựa trên kết quả tìm kiếm thật."
                    )
                }]
            }],
            "tools": [{"google_search": {}}],
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            cand = (data.get("candidates") or [{}])[0]
            gm = cand.get("groundingMetadata") or {}
            chunks = gm.get("groundingChunks") or []
            summary_text = "".join(p.get("text", "") for p in ((cand.get("content") or {}).get("parts") or [])).strip()

            sources = []
            seen = set()
            for ch in chunks:
                web = ch.get("web") or {}
                uri = (web.get("uri") or "").strip()
                title = (web.get("title") or "").strip() or uri
                if uri and uri not in seen:
                    seen.add(uri)
                    sources.append({
                        "title": title[:200],
                        "url": uri,
                        "snippet": summary_text[:280],
                        "source_type": "web_search",
                        "provider": f"gemini_google_search ({model})",
                        "accessed_at": accessed_at,
                    })
                if len(sources) >= max_results:
                    break

            if sources:
                return {
                    "provider": "gemini_google_search",
                    "model": model,
                    "ok": True,
                    "summary": summary_text[:2000],
                    "sources": sources,
                    "accessed_at": accessed_at,
                }
            last_err = f"Model {model} phản hồi nhưng không trả về groundingChunks."
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="ignore")[:240]
            if he.code == 429:
                last_err = f"Gemini Google Search Grounding hết quota miễn phí (HTTP 429 trên {model})."
            else:
                last_err = f"HTTP {he.code} trên {model}: {err_body}"
        except Exception as e:
            last_err = str(e)[:180]

    return {
        "provider": "gemini_google_search",
        "ok": False,
        "sources": [],
        "reason": last_err or "Không gọi được Gemini Google Search Grounding.",
        "accessed_at": accessed_at,
    }


def search_tavily_optional(query: str, max_results: int = 5, timeout: float = 12.0) -> Dict[str, Any]:
    """Adapter 2A (tùy chọn): Tavily Search API (free tier 1.000 lượt/tháng khi có TAVILY_API_KEY)."""
    accessed_at = _now_iso()
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key or os.getenv("TESTING") == "1":
        return {"provider": "tavily", "ok": False, "sources": [], "reason": "Chưa cấu hình TAVILY_API_KEY.", "accessed_at": accessed_at}
    try:
        payload = {"api_key": api_key, "query": query, "max_results": max_results, "search_depth": "basic"}
        req = urllib.request.Request(
            "https://api.tavily.com/search",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        sources = []
        for item in (data.get("results") or [])[:max_results]:
            if item.get("url"):
                sources.append({
                    "title": (item.get("title") or item["url"])[:200],
                    "url": item["url"],
                    "snippet": (item.get("content") or "")[:360],
                    "source_type": "web_search",
                    "provider": "tavily",
                    "accessed_at": accessed_at,
                })
        return {"provider": "tavily", "ok": bool(sources), "sources": sources, "accessed_at": accessed_at}
    except Exception as e:
        return {"provider": "tavily", "ok": False, "sources": [], "reason": str(e)[:180], "accessed_at": accessed_at}


def search_google_news_rss(query: str, max_results: int = 6, lang: str = "vi", country: str = "VN", timeout: float = 12.0) -> Dict[str, Any]:
    """
    Adapter 3 (Miễn phí 100%, không cần API key): Google News RSS chính thức.
    Trả về tiêu đề báo chí, tên tờ báo/nguồn, ngày phát hành và URL bài viết thật.
    """
    accessed_at = _now_iso()
    if os.getenv("TESTING") == "1" and os.getenv("ALLOW_LIVE_WEB_IN_TEST") != "1":
        return {"provider": "google_news_rss", "ok": False, "sources": [], "reason": "Bỏ qua gọi mạng ngoài trong TESTING=1.", "accessed_at": accessed_at}

    try:
        q_enc = urllib.parse.quote(query.strip())
        ceid = f"{country}:{lang}"
        url = f"https://news.google.com/rss/search?q={q_enc}&hl={lang}&gl={country}&ceid={ceid}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        items = root.findall(".//item")
        sources = []
        for it in items[:max_results]:
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            pub_date = (it.findtext("pubDate") or "").strip()
            src_el = it.find("source")
            publisher = (src_el.text or "").strip() if src_el is not None and src_el.text else ""
            publisher_url = src_el.attrib.get("url", "") if src_el is not None else ""
            if link:
                snippet = f"[{publisher}] {title}" + (f" (Xuất bản: {pub_date})" if pub_date else "")
                sources.append({
                    "title": title[:220],
                    "url": link,
                    "publisher": publisher,
                    "publisher_url": publisher_url,
                    "published_at": pub_date,
                    "snippet": snippet[:380],
                    "source_type": "web_news",
                    "provider": "google_news_rss",
                    "accessed_at": accessed_at,
                })
        return {
            "provider": "google_news_rss",
            "ok": bool(sources),
            "sources": sources,
            "reason": "" if sources else f"Không có bài báo phù hợp cho truy vấn '{query}'.",
            "accessed_at": accessed_at,
        }
    except Exception as e:
        return {
            "provider": "google_news_rss",
            "ok": False,
            "sources": [],
            "reason": f"Lỗi Google News RSS: {str(e)[:180]}",
            "accessed_at": accessed_at,
        }


def search_wikipedia_api(query: str, max_results: int = 3, lang: str = "vi", timeout: float = 10.0) -> Dict[str, Any]:
    """
    Adapter 4 (Miễn phí 100%, không cần API key): Wikipedia Public API.
    Cung cấp kiến thức nền ngành hàng, khái niệm, hoạt chất kèm URL chuẩn.
    """
    accessed_at = _now_iso()
    if os.getenv("TESTING") == "1" and os.getenv("ALLOW_LIVE_WEB_IN_TEST") != "1":
        return {"provider": "wikipedia_api", "ok": False, "sources": [], "reason": "Bỏ qua gọi mạng ngoài trong TESTING=1.", "accessed_at": accessed_at}

    try:
        q_enc = urllib.parse.quote(query.strip())
        api_url = (
            f"https://{lang}.wikipedia.org/w/api.php"
            f"?action=query&list=search&srsearch={q_enc}&utf8=&format=json&srlimit={max_results}"
        )
        req = urllib.request.Request(api_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        hits = (data.get("query") or {}).get("search") or []
        sources = []
        for h in hits[:max_results]:
            title = (h.get("title") or "").strip()
            snippet_html = h.get("snippet") or ""
            snippet_clean = re.sub(r"<[^>]+>", "", snippet_html).strip()
            page_url = f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
            if title:
                sources.append({
                    "title": f"Wikipedia ({lang.upper()}): {title}",
                    "url": page_url,
                    "snippet": snippet_clean[:360],
                    "source_type": "web_reference",
                    "provider": f"wikipedia_{lang}",
                    "accessed_at": accessed_at,
                })
        return {"provider": f"wikipedia_{lang}", "ok": bool(sources), "sources": sources, "accessed_at": accessed_at}
    except Exception as e:
        return {"provider": f"wikipedia_{lang}", "ok": False, "sources": [], "reason": str(e)[:180], "accessed_at": accessed_at}


def get_search_providers_status() -> Dict[str, Any]:
    """Trả về trạng thái trung thực của tất cả nguồn tra cứu web cho giao diện."""
    return {
        "providers": [
            {
                "id": "gemini_google_search",
                "name": "Google Gemini Search Grounding",
                "configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
                "cost": "Theo quota Gemini API (Free Tier có thể bị giới hạn 429)",
                "env_var": "GEMINI_API_KEY",
            },
            {
                "id": "google_news_rss",
                "name": "Google News RSS (Báo chí & Thị trường VN/Quốc tế)",
                "configured": True,
                "cost": "Miễn phí 100% (không cần API key)",
                "env_var": None,
            },
            {
                "id": "wikipedia_api",
                "name": "Wikipedia Public API (Kiến thức nền ngành hàng)",
                "configured": True,
                "cost": "Miễn phí 100% (không cần API key)",
                "env_var": None,
            },
            {
                "id": "tavily",
                "name": "Tavily Web Search API (Tùy chọn)",
                "configured": bool(os.getenv("TAVILY_API_KEY", "").strip()),
                "cost": "Free tier 1.000 lượt/tháng",
                "env_var": "TAVILY_API_KEY",
            },
        ],
        "robots_txt_enforced": True,
        "ssrf_protection": True,
    }


def collect_market_sources(
    input_payload: Dict[str, Any],
    enable_web_search: bool = True,
    max_web_sources: int = 8,
    search_queries_override: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Điều phối thu thập toàn bộ dữ liệu có nguồn cho Phase 3A:
    1. Tài liệu đã upload (trong input_payload.uploaded_docs)
    2. URL người dùng cung cấp (website doanh nghiệp, link sản phẩm, URL tham khảo thị trường, website đối thủ)
    3. Tra cứu web tự động (Gemini Grounding -> Tavily -> Google News RSS + Wikipedia) nếu enable_web_search=True
    """
    sources: List[Dict[str, Any]] = []
    provider_trace: List[Dict[str, Any]] = []
    extracted_blocks: List[str] = []
    seen_urls = set()

    def _add_source(item: Dict[str, Any]):
        url = (item.get("url") or "").strip()
        if url and url in seen_urls:
            return
        if url:
            seen_urls.add(url)
        sources.append(item)

    # 1. Tài liệu upload từ người dùng
    for doc in (input_payload.get("uploaded_docs") or []):
        if not isinstance(doc, dict):
            continue
        snippet = (doc.get("snippet") or doc.get("text") or "")[:400]
        full_text = (doc.get("text") or snippet)[:4000]
        src = {
            "title": doc.get("title") or doc.get("filename") or "Tài liệu đính kèm",
            "url": doc.get("file_url") or "",
            "source_type": "uploaded_document",
            "provider": doc.get("provider") or "user_upload",
            "accessed_at": doc.get("accessed_at") or _now_iso(),
            "snippet": snippet,
        }
        _add_source(src)
        if full_text:
            extracted_blocks.append(f"[Tài liệu người dùng: {src['title']}]\n{full_text}")

    # 2. URL người dùng nhập (kiểm tra SSRF & robots.txt)
    candidate_urls: List[Tuple[str, str]] = []
    biz = input_payload.get("business") or {}
    prod = input_payload.get("product") or {}
    mkt = input_payload.get("market") or {}
    if biz.get("website"):
        candidate_urls.append(("Website doanh nghiệp", str(biz["website"]).strip()))
    if prod.get("product_url"):
        candidate_urls.append(("Link sản phẩm", str(prod["product_url"]).strip()))
    for u in (mkt.get("reference_urls") or []):
        if isinstance(u, str) and u.strip():
            candidate_urls.append(("URL tham khảo thị trường", u.strip()))
    for comp in (input_payload.get("competitors") or []):
        if isinstance(comp, dict) and comp.get("website"):
            candidate_urls.append((f"Website đối thủ {comp.get('name', '')}".strip(), str(comp["website"]).strip()))

    # Bỏ qua gọi mạng thật khi TESTING=1 trừ khi cho phép rõ
    allow_live = (os.getenv("TESTING") != "1") or (os.getenv("ALLOW_LIVE_WEB_IN_TEST") == "1")
    for label, u in candidate_urls[:6]:
        if not u.startswith(("http://", "https://")):
            continue
        if not allow_live:
            provider_trace.append({"provider": "direct_url_fetch", "url": u, "ok": False, "reason": "Bỏ qua fetch ngoài trong TESTING=1."})
            continue
        res = fetch_user_url(u)
        provider_trace.append({"provider": "direct_url_fetch", "label": label, "url": u, "ok": res.get("ok"), "reason": res.get("error", res.get("robots_note", ""))})
        if res.get("ok"):
            _add_source({
                "title": f"{label}: {res.get('title', u)}",
                "url": res["url"],
                "source_type": "user_url",
                "provider": "direct_url_fetch",
                "accessed_at": res["accessed_at"],
                "snippet": res.get("snippet", ""),
                "robots_allowed": True,
            })
            if res.get("text"):
                extracted_blocks.append(f"[Nội dung trích xuất từ {label} ({u})]\n{res['text'][:2500]}")

    # 3. Tra cứu web tự động (khi bật)
    web_search_used = False
    if enable_web_search:
        product_name = (prod.get("name") or "").strip()
        category = (prod.get("category") or biz.get("industry") or "").strip()
        region = (biz.get("target_market") or biz.get("region") or "Việt Nam").strip()
        queries = list(search_queries_override or [])
        if not queries:
            if product_name or category:
                queries.append(f"thị trường {category or product_name} {region} 2025 2026".strip())
            if product_name:
                queries.append(f"xu hướng {product_name} {region}".strip())
            # Nếu người dùng có nhập tên đối thủ, chỉ tìm thông tin cho đúng đối thủ họ nêu
            comp_names = [c.get("name", "").strip() for c in (input_payload.get("competitors") or []) if isinstance(c, dict) and c.get("name", "").strip()]
            if comp_names:
                queries.append(f"{comp_names[0]} {category or product_name} {region}".strip())

        queries = [q for q in queries if q][:3]
        web_sources_collected = 0

        for q in queries:
            if web_sources_collected >= max_web_sources:
                break

            # 3.1 Thử Gemini Google Search Grounding trước
            g_res = search_gemini_grounding(q, max_results=4)
            provider_trace.append({
                "provider": "gemini_google_search",
                "query": q,
                "ok": g_res.get("ok"),
                "count": len(g_res.get("sources") or []),
                "reason": g_res.get("reason", ""),
            })
            if g_res.get("ok"):
                web_search_used = True
                for s in g_res["sources"]:
                    _add_source(s)
                    web_sources_collected += 1
                if g_res.get("summary"):
                    extracted_blocks.append(f"[Gemini Search Grounding cho '{q}']\n{g_res['summary']}")

            # 3.2 Thử Tavily nếu người dùng có cấu hình TAVILY_API_KEY
            if os.getenv("TAVILY_API_KEY", "").strip() and web_sources_collected < max_web_sources:
                t_res = search_tavily_optional(q, max_results=3)
                provider_trace.append({
                    "provider": "tavily",
                    "query": q,
                    "ok": t_res.get("ok"),
                    "count": len(t_res.get("sources") or []),
                    "reason": t_res.get("reason", ""),
                })
                if t_res.get("ok"):
                    web_search_used = True
                    for s in t_res["sources"]:
                        _add_source(s)
                        web_sources_collected += 1
                        extracted_blocks.append(f"[Tavily: {s['title']} ({s['url']})]\n{s['snippet']}")

            # 3.3 Miễn phí 100%: Google News RSS (báo chí & thị trường Việt Nam/quốc tế)
            if web_sources_collected < max_web_sources:
                gn_res = search_google_news_rss(q, max_results=4)
                provider_trace.append({
                    "provider": "google_news_rss",
                    "query": q,
                    "ok": gn_res.get("ok"),
                    "count": len(gn_res.get("sources") or []),
                    "reason": gn_res.get("reason", ""),
                })
                if gn_res.get("ok"):
                    web_search_used = True
                    for s in gn_res["sources"]:
                        _add_source(s)
                        web_sources_collected += 1
                        extracted_blocks.append(f"[Tin thị trường - {s.get('publisher', 'News')} | {s.get('published_at', '')} | {s['url']}]\n{s['title']}")

        # 3.4 Bổ sung kiến thức nền từ Wikipedia API (1 truy vấn ngắn theo danh mục/sản phẩm)
        wiki_term = (category or product_name).strip()
        if wiki_term and web_sources_collected < max_web_sources:
            w_res = search_wikipedia_api(wiki_term, max_results=2, lang="vi")
            provider_trace.append({
                "provider": "wikipedia_vi",
                "query": wiki_term,
                "ok": w_res.get("ok"),
                "count": len(w_res.get("sources") or []),
                "reason": w_res.get("reason", ""),
            })
            if w_res.get("ok"):
                web_search_used = True
                for s in w_res["sources"]:
                    _add_source(s)
                    web_sources_collected += 1
                    extracted_blocks.append(f"[Wikipedia: {s['title']} ({s['url']})]\n{s['snippet']}")

    return {
        "sources": sources,
        "provider_trace": provider_trace,
        "web_search_used": web_search_used,
        "extracted_context": "\n\n".join(extracted_blocks)[:16000],
        "collected_at": _now_iso(),
    }
