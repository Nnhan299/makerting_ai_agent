"""
services/publishers/website_publisher.py — Cổng xuất bản Website / Blog / CMS & MXH mở rộng (AuraAI v3.3).

Bao gồm:
1. WordPress REST API Publisher (`publish_to_wordpress`, `test_wordpress_connection`):
   - Tải ảnh đại diện lên `/wp-json/wp/v2/media` và tạo bài viết HTML chuẩn SEO tại `/wp-json/wp/v2/posts`.
2. Custom Website / CMS Webhook Publisher (`publish_to_webhook`, `test_webhook_connection`):
   - Gửi JSON có chữ ký HMAC-SHA256 (`X-AuraAI-Signature`) tới Website/CMS/n8n/Make; bảo vệ chống SSRF.
3. AuraAI Built-in Web Portal (`publish_to_aura_web`, `render_public_post_html`, `render_public_blog_html`):
   - Xuất bản trực tiếp thành trang Web HTML công khai ngay trên máy chủ AuraAI (`/public/posts/{id}`), chạy thật 100% không cần hosting ngoài.
4. Adapter mở rộng Instagram Graph API & TikTok Content Posting API (trung thực trạng thái cấu hình).
"""

import base64
import hashlib
import hmac
import html
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

import httpx

from services.research_collector import is_safe_public_url

logger = logging.getLogger("WebsitePublisher")


def detect_media_mime(file_path: str) -> str:
    """Nhận diện MIME thật theo magic bytes (fallback đuôi file)."""
    if file_path and os.path.isfile(file_path):
        try:
            with open(file_path, "rb") as f:
                head = f.read(16)
            if head.startswith(b"\x89PNG\r\n\x1a\n"):
                return "image/png"
            if head.startswith(b"\xff\xd8\xff"):
                return "image/jpeg"
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                return "image/webp"
            if head[4:8] == b"ftyp":
                return "video/mp4"
        except OSError:
            pass
    low = (file_path or "").lower()
    if low.endswith(".png"):
        return "image/png"
    if low.endswith(".webp"):
        return "image/webp"
    if low.endswith(".mp4"):
        return "video/mp4"
    return "image/jpeg"


def _format_content_as_html(content: str, hashtags: Optional[List[str]] = None) -> str:
    """Chuyển văn bản bài viết sang HTML an toàn (chống XSS)."""
    paragraphs = [p.strip() for p in (content or "").split("\n\n") if p.strip()]
    if not paragraphs:
        paragraphs = [p.strip() for p in (content or "").splitlines() if p.strip()]
    parts = [f"<p>{html.escape(p).replace(chr(10), '<br/>')}</p>" for p in paragraphs]
    tags = [str(t).strip() for t in (hashtags or []) if str(t).strip()]
    if tags:
        clean_tags = " ".join(
            f"<span class='aura-tag'>{html.escape(t if t.startswith('#') else '#' + t)}</span>"
            for t in tags
        )
        parts.append(f"<p class='aura-hashtags'>{clean_tags}</p>")
    return "\n".join(parts)


# ===================================================================
# 1. WORDPRESS REST API PUBLISHER
# ===================================================================

def _get_wp_creds(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    ov = overrides or {}
    return {
        "site_url": (ov.get("wp_site_url") or os.getenv("WP_SITE_URL", "")).strip().rstrip("/"),
        "username": (ov.get("wp_username") or os.getenv("WP_USERNAME", "")).strip(),
        "app_password": (ov.get("wp_app_password") or os.getenv("WP_APP_PASSWORD", "")).strip(),
        "status": (ov.get("wp_status") or os.getenv("WP_DEFAULT_STATUS", "publish")).strip() or "publish",
    }


def is_wordpress_configured(overrides: Optional[Dict[str, Any]] = None) -> bool:
    c = _get_wp_creds(overrides)
    return bool(c["site_url"].startswith(("http://", "https://")) and c["username"] and c["app_password"])


def test_wordpress_connection(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    c = _get_wp_creds(overrides)
    if not is_wordpress_configured(overrides):
        return {
            "ok": False,
            "channel": "wordpress",
            "message": "Chưa cấu hình đầy đủ WP_SITE_URL, WP_USERNAME và WP_APP_PASSWORD.",
        }
    if os.getenv("ALLOW_LOCAL_WEBHOOK") != "1":
        safe, reason = is_safe_public_url(c["site_url"])
        if not safe:
            return {"ok": False, "channel": "wordpress", "message": f"URL WordPress bị chặn bởi kiểm tra an toàn SSRF: {reason}"}

    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.get(
                f"{c['site_url']}/wp-json/wp/v2/users/me",
                auth=(c["username"], c["app_password"]),
            )
        if r.status_code == 200:
            data = r.json()
            return {
                "ok": True,
                "channel": "wordpress",
                "target_name": data.get("name") or c["username"],
                "site_url": c["site_url"],
                "message": f"Kết nối WordPress thành công với tài khoản '{data.get('name') or c['username']}' tại {c['site_url']}.",
            }
        return {
            "ok": False,
            "channel": "wordpress",
            "http_status": r.status_code,
            "message": f"WordPress từ chối kết nối (HTTP {r.status_code}): {r.text[:220]}",
        }
    except Exception as exc:
        return {"ok": False, "channel": "wordpress", "message": f"Lỗi kết nối WordPress: {exc}"}


def publish_to_wordpress(
    title: str,
    content: str,
    image_path: Optional[str] = None,
    hashtags: Optional[List[str]] = None,
    status: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Đăng bài viết kèm ảnh đại diện lên website WordPress qua REST API v2."""
    c = _get_wp_creds(overrides)
    if not is_wordpress_configured(overrides):
        return {
            "success": False,
            "platform": "wordpress",
            "mode": "unconfigured",
            "error": "Chưa cấu hình WP_SITE_URL, WP_USERNAME hoặc WP_APP_PASSWORD. Vào Quản trị -> Kênh Xuất Bản để thiết lập.",
        }

    if os.getenv("ALLOW_LOCAL_WEBHOOK") != "1" and os.getenv("TESTING") != "1":
        safe, reason = is_safe_public_url(c["site_url"])
        if not safe:
            return {"success": False, "platform": "wordpress", "mode": "blocked", "error": f"URL WordPress không hợp lệ: {reason}"}

    wp_status = (status or c["status"] or "publish").strip()
    if wp_status not in ("publish", "draft", "pending", "private"):
        wp_status = "publish"

    try:
        featured_media_id = None
        with httpx.Client(timeout=30.0) as client:
            if image_path and os.path.isfile(image_path):
                mime = detect_media_mime(image_path)
                fname = os.path.basename(image_path)
                with open(image_path, "rb") as f:
                    media_resp = client.post(
                        f"{c['site_url']}/wp-json/wp/v2/media",
                        auth=(c["username"], c["app_password"]),
                        headers={
                            "Content-Disposition": f'attachment; filename="{fname}"',
                            "Content-Type": mime,
                        },
                        content=f.read(),
                    )
                if media_resp.status_code in (200, 201):
                    featured_media_id = media_resp.json().get("id")
                else:
                    logger.warning(f"WordPress media upload returned {media_resp.status_code}: {media_resp.text[:200]}")

            payload: Dict[str, Any] = {
                "title": (title or "Bài viết từ AuraAI").strip()[:200],
                "content": _format_content_as_html(content, hashtags=hashtags),
                "status": wp_status,
            }
            if featured_media_id:
                payload["featured_media"] = featured_media_id

            post_resp = client.post(
                f"{c['site_url']}/wp-json/wp/v2/posts",
                auth=(c["username"], c["app_password"]),
                json=payload,
            )
            if post_resp.status_code in (200, 201):
                pdata = post_resp.json()
                ext_id = str(pdata.get("id") or f"wp_{int(time.time())}")
                post_url = pdata.get("link") or f"{c['site_url']}/?p={ext_id}"
                return {
                    "success": True,
                    "platform": "wordpress",
                    "external_post_id": ext_id,
                    "post_url": post_url,
                    "featured_media_id": featured_media_id,
                    "mode": "live",
                }
            return {
                "success": False,
                "platform": "wordpress",
                "mode": "error",
                "error": f"WordPress trả về HTTP {post_resp.status_code}: {post_resp.text[:250]}",
            }
    except Exception as exc:
        logger.error(f"Lỗi xuất bản WordPress: {exc}")
        return {"success": False, "platform": "wordpress", "mode": "error", "error": str(exc)}


# ===================================================================
# 2. CUSTOM WEBSITE / CMS WEBHOOK PUBLISHER (HMAC-SHA256)
# ===================================================================

def _get_webhook_cfg(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    ov = overrides or {}
    return {
        "url": (ov.get("webhook_publish_url") or os.getenv("WEBHOOK_PUBLISH_URL", "")).strip(),
        "secret": (ov.get("webhook_secret") or os.getenv("WEBHOOK_SECRET", "")).strip(),
    }


def is_webhook_configured(overrides: Optional[Dict[str, Any]] = None) -> bool:
    url = _get_webhook_cfg(overrides)["url"]
    return bool(url.startswith(("http://", "https://")))


def _sign_webhook_body(body_bytes: bytes, secret: str) -> str:
    if not secret:
        return ""
    digest = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_webhook_connection(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = _get_webhook_cfg(overrides)
    if not is_webhook_configured(overrides):
        return {
            "ok": False,
            "channel": "webhook",
            "message": "Chưa cấu hình WEBHOOK_PUBLISH_URL (Make / n8n / Zapier / API Website riêng).",
        }
    if os.getenv("ALLOW_LOCAL_WEBHOOK") != "1":
        safe, reason = is_safe_public_url(cfg["url"])
        if not safe:
            return {"ok": False, "channel": "webhook", "message": f"Webhook URL bị chặn SSRF: {reason}"}

    payload = {"event": "auraai.ping", "timestamp": int(time.time()), "source": "AuraAI v3.3"}
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "X-AuraAI-Event": "auraai.ping"}
    if cfg["secret"]:
        headers["X-AuraAI-Signature"] = _sign_webhook_body(raw, cfg["secret"])

    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(cfg["url"], content=raw, headers=headers)
        if 200 <= r.status_code < 300:
            return {
                "ok": True,
                "channel": "webhook",
                "http_status": r.status_code,
                "message": f"Webhook phản hồi thành công (HTTP {r.status_code}).",
            }
        return {
            "ok": False,
            "channel": "webhook",
            "http_status": r.status_code,
            "message": f"Webhook trả về HTTP {r.status_code}: {r.text[:200]}",
        }
    except Exception as exc:
        return {"ok": False, "channel": "webhook", "message": f"Lỗi gửi ping Webhook: {exc}"}


def publish_to_webhook(
    post_id: int,
    title: str,
    content: str,
    channel: str = "Website",
    hashtags: Optional[List[str]] = None,
    media_url: Optional[str] = None,
    image_path: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Gửi bài viết qua Webhook tới Website/CMS/n8n/Make kèm chữ ký HMAC-SHA256."""
    cfg = _get_webhook_cfg(overrides)
    if not is_webhook_configured(overrides):
        return {
            "success": False,
            "platform": "webhook",
            "mode": "unconfigured",
            "error": "Chưa cấu hình WEBHOOK_PUBLISH_URL. Vào Quản trị -> Kênh Xuất Bản để thiết lập.",
        }
    if os.getenv("ALLOW_LOCAL_WEBHOOK") != "1" and os.getenv("TESTING") != "1":
        safe, reason = is_safe_public_url(cfg["url"])
        if not safe:
            return {"success": False, "platform": "webhook", "mode": "blocked", "error": f"Webhook URL bị chặn SSRF: {reason}"}

    payload: Dict[str, Any] = {
        "event": "post.published",
        "post_id": post_id,
        "title": title,
        "content": content,
        "html_content": _format_content_as_html(content, hashtags=hashtags),
        "hashtags": hashtags or [],
        "channel": channel,
        "media_url": media_url or "",
        "published_at": int(time.time()),
    }
    if image_path and os.path.isfile(image_path) and os.path.getsize(image_path) <= 4 * 1024 * 1024:
        try:
            with open(image_path, "rb") as f:
                payload["image_mime"] = detect_media_mime(image_path)
                payload["image_base64"] = base64.b64encode(f.read()).decode("ascii")
        except OSError:
            pass

    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "X-AuraAI-Event": "post.published"}
    if cfg["secret"]:
        headers["X-AuraAI-Signature"] = _sign_webhook_body(raw, cfg["secret"])

    try:
        with httpx.Client(timeout=20.0) as client:
            r = client.post(cfg["url"], content=raw, headers=headers)
        if 200 <= r.status_code < 300:
            resp_data = {}
            try:
                resp_data = r.json()
            except Exception:
                resp_data = {}
            ext_id = str(resp_data.get("id") or resp_data.get("post_id") or f"wh_{post_id}_{int(time.time())}")
            post_url = str(resp_data.get("url") or resp_data.get("post_url") or cfg["url"])
            return {
                "success": True,
                "platform": "webhook",
                "external_post_id": ext_id,
                "post_url": post_url,
                "mode": "live",
                "http_status": r.status_code,
            }
        return {
            "success": False,
            "platform": "webhook",
            "mode": "error",
            "error": f"Webhook trả về HTTP {r.status_code}: {r.text[:250]}",
        }
    except Exception as exc:
        logger.error(f"Lỗi xuất bản Webhook: {exc}")
        return {"success": False, "platform": "webhook", "mode": "error", "error": str(exc)}


# ===================================================================
# 3. AURAAI BUILT-IN PUBLIC WEB PORTAL (CHẠY LIVE 100% NGAY LẬP TỨC)
# ===================================================================

def publish_to_aura_web(post_id: int, title: str = "") -> Dict[str, Any]:
    """Xuất bản trực tiếp bài viết đã duyệt lên trang Web công khai tích hợp sẵn (/public/posts/{id})."""
    base = os.getenv("PUBLIC_WEB_BASE_URL", "").strip().rstrip("/")
    rel_url = f"/public/posts/{post_id}"
    full_url = f"{base}{rel_url}" if base else rel_url
    return {
        "success": True,
        "platform": "aura_web",
        "external_post_id": f"aura_web_{post_id}",
        "post_url": full_url,
        "mode": "live",
    }


def render_public_post_html(post: Dict[str, Any], campaign_name: str = "", video_url: str = "") -> str:
    """Render trang HTML công khai hoàn chỉnh chuẩn SEO / OpenGraph cho 1 bài viết đã xuất bản."""
    title = html.escape(str(post.get("title") or f"Bài viết #{post.get('id')}"))
    content = str(post.get("content") or "")
    channel = html.escape(str(post.get("channel") or "Website"))
    stage = html.escape(str(post.get("stage") or "Launch"))
    pub_date = html.escape(str(post.get("scheduled_date") or ""))
    camp_label = html.escape(str(campaign_name or "AuraAI Campaign"))
    media_url = str(post.get("media_url") or "").strip()
    hashtags = post.get("hashtags") or []
    if isinstance(hashtags, str):
        try:
            hashtags = json.loads(hashtags)
        except Exception:
            hashtags = [t.strip() for t in hashtags.split() if t.strip()]

    body_html = _format_content_as_html(content, hashtags=hashtags)
    media_block = ""
    if video_url:
        safe_v = html.escape(video_url)
        media_block = f'<div class="media-wrap"><video controls playsinline src="{safe_v}"></video></div>'
    elif media_url:
        safe_m = html.escape(media_url)
        media_block = f'<div class="media-wrap"><img src="{safe_m}" alt="{title}" /></div>'

    og_desc = html.escape(content[:160].replace("\n", " "))
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} — {camp_label}</title>
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{og_desc}" />
  <style>
    body {{ font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; margin: 0; background: #f8fafc; color: #0f172a; line-height: 1.7; }}
    header {{ background: #ffffff; border-bottom: 1px solid #e2e8f0; padding: 14px 24px; display: flex; justify-content: space-between; align-items: center; }}
    header a {{ text-decoration: none; font-weight: 800; color: #4f46e5; font-size: 16px; }}
    main {{ max-width: 780px; margin: 32px auto; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 18px; padding: 32px; box-shadow: 0 4px 20px rgba(15,23,42,0.04); }}
    .meta {{ display: flex; flex-wrap: wrap; gap: 8px; font-size: 12px; color: #475569; margin-bottom: 14px; }}
    .badge {{ background: #eef2ff; color: #4338ca; padding: 3px 10px; border-radius: 999px; font-weight: 700; }}
    h1 {{ font-size: 28px; line-height: 1.3; margin: 0 0 20px; color: #0f172a; }}
    .media-wrap {{ margin: 0 0 24px; border-radius: 14px; overflow: hidden; background: #0f172a; text-align: center; }}
    .media-wrap img, .media-wrap video {{ max-width: 100%; max-height: 560px; display: block; margin: 0 auto; }}
    article p {{ margin: 0 0 14px; font-size: 16px; color: #1e293b; }}
    .aura-hashtags {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }}
    .aura-tag {{ background: #f1f5f9; color: #334155; padding: 4px 10px; border-radius: 8px; font-size: 13px; font-weight: 600; }}
    footer {{ text-align: center; color: #94a3b8; font-size: 12px; padding: 24px; }}
  </style>
</head>
<body>
  <header>
    <a href="/public/blog">✦ AuraAI Web Portal</a>
    <span style="font-size:12px;color:#64748b;">Chiến dịch: {camp_label}</span>
  </header>
  <main>
    <div class="meta">
      <span class="badge">{channel}</span>
      <span class="badge">{stage}</span>
      <span>Ngày: {pub_date or 'Đã xuất bản'}</span>
    </div>
    <h1>{title}</h1>
    {media_block}
    <article>{body_html}</article>
  </main>
  <footer>Xuất bản trực tiếp bởi AuraAI Marketing Engine • Trang web nội dung công khai</footer>
</body>
</html>"""


def render_public_blog_html(posts: List[Dict[str, Any]]) -> str:
    """Render trang danh sách các bài viết đã xuất bản công khai trên AuraAI Web Portal."""
    cards = []
    for p in posts:
        pid = p.get("id")
        t = html.escape(str(p.get("title") or f"Bài viết #{pid}"))
        excerpt = html.escape(str(p.get("content") or "")[:180])
        ch = html.escape(str(p.get("channel") or "Website"))
        dt = html.escape(str(p.get("scheduled_date") or ""))
        img = str(p.get("media_url") or "").strip()
        thumb = f'<img src="{html.escape(img)}" alt="{t}" />' if img else '<div class="no-img">AuraAI Post</div>'
        cards.append(
            f'<a class="card" href="/public/posts/{pid}">'
            f'<div class="thumb">{thumb}</div>'
            f'<div class="body"><div class="meta">{ch} • {dt}</div><h3>{t}</h3><p>{excerpt}...</p></div>'
            f'</a>'
        )
    grid_html = "\n".join(cards) if cards else '<p style="color:#64748b;">Chưa có bài viết nào ở trạng thái Published / Approved.</p>'
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AuraAI Web Portal — Tin tức &amp; Bài viết Chiến dịch</title>
  <style>
    body {{ font-family: 'Segoe UI', system-ui, sans-serif; margin: 0; background: #f8fafc; color: #0f172a; }}
    header {{ background: #ffffff; border-bottom: 1px solid #e2e8f0; padding: 18px 28px; display: flex; justify-content: space-between; align-items: center; }}
    main {{ max-width: 1080px; margin: 28px auto; padding: 0 20px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 20px; }}
    .card {{ text-decoration: none; color: inherit; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; display: flex; flex-direction: column; transition: transform .15s; }}
    .card:hover {{ transform: translateY(-2px); box-shadow: 0 8px 24px rgba(15,23,42,.07); }}
    .thumb {{ height: 180px; background: #0f172a; overflow: hidden; display: flex; align-items: center; justify-content: center; }}
    .thumb img {{ width: 100%; height: 100%; object-fit: cover; }}
    .no-img {{ color: #94a3b8; font-weight: 700; font-size: 13px; }}
    .body {{ padding: 16px; }}
    .meta {{ font-size: 11px; color: #4f46e5; font-weight: 700; text-transform: uppercase; margin-bottom: 6px; }}
    h3 {{ margin: 0 0 8px; font-size: 16px; line-height: 1.35; }}
    p {{ margin: 0; font-size: 13px; color: #475569; line-height: 1.5; }}
  </style>
</head>
<body>
  <header>
    <strong style="color:#4f46e5;font-size:18px;">✦ AuraAI Web Portal</strong>
    <span style="font-size:12px;color:#64748b;">Trang tổng hợp bài viết xuất bản công khai ({len(posts)} bài)</span>
  </header>
  <main>
    <div class="grid">{grid_html}</div>
  </main>
</body>
</html>"""


# ===================================================================
# 4. INSTAGRAM & TIKTOK EXTENSIONS (MINH BẠCH CẤU HÌNH)
# ===================================================================

def publish_to_instagram(caption: str, public_image_url: str = "") -> Dict[str, Any]:
    """Adapter Meta Instagram Graph API (yêu cầu IG_USER_ID, FB_PAGE_ACCESS_TOKEN và URL ảnh HTTPS công khai)."""
    ig_uid = os.getenv("IG_USER_ID", "").strip()
    token = os.getenv("FB_PAGE_ACCESS_TOKEN", "").strip()
    if not ig_uid or not token:
        return {
            "success": False,
            "platform": "instagram",
            "mode": "unconfigured",
            "error": "Chưa cấu hình IG_USER_ID và FB_PAGE_ACCESS_TOKEN trong .env để đăng Instagram Business.",
        }
    if not public_image_url.startswith("https://"):
        return {
            "success": False,
            "platform": "instagram",
            "mode": "requires_public_url",
            "error": "Instagram Graph API bắt buộc ảnh/video phải có URL HTTPS công khai (cấu hình PUBLIC_MEDIA_BASE_URL).",
        }
    try:
        with httpx.Client(timeout=30.0) as client:
            c_resp = client.post(
                f"https://graph.facebook.com/v20.0/{ig_uid}/media",
                data={"image_url": public_image_url, "caption": caption[:2200], "access_token": token},
            )
            c_json = c_resp.json()
            if c_resp.status_code != 200 or "id" not in c_json:
                return {"success": False, "platform": "instagram", "mode": "error", "error": str(c_json.get("error", c_resp.text))[:250]}
            creation_id = c_json["id"]
            p_resp = client.post(
                f"https://graph.facebook.com/v20.0/{ig_uid}/media_publish",
                data={"creation_id": creation_id, "access_token": token},
            )
            p_json = p_resp.json()
            if p_resp.status_code == 200 and "id" in p_json:
                return {
                    "success": True,
                    "platform": "instagram",
                    "external_post_id": str(p_json["id"]),
                    "post_url": f"https://www.instagram.com/",
                    "mode": "live",
                }
            return {"success": False, "platform": "instagram", "mode": "error", "error": str(p_json.get("error", p_resp.text))[:250]}
    except Exception as exc:
        return {"success": False, "platform": "instagram", "mode": "error", "error": str(exc)}


def publish_to_tiktok(title: str, video_path: str = "") -> Dict[str, Any]:
    """Adapter TikTok Content Posting API (yêu cầu TIKTOK_ACCESS_TOKEN với quyền video.upload/video.publish)."""
    tok = os.getenv("TIKTOK_ACCESS_TOKEN", "").strip()
    if not tok:
        return {
            "success": False,
            "platform": "tiktok",
            "mode": "unconfigured",
            "error": "Chưa cấu hình TIKTOK_ACCESS_TOKEN (TikTok Content Posting API). Hãy tải file MP4 từ Video Studio hoặc thêm token OAuth TikTok.",
        }
    if not video_path or not os.path.isfile(video_path):
        return {
            "success": False,
            "platform": "tiktok",
            "mode": "missing_video",
            "error": "Đăng TikTok yêu cầu tệp video MP4 đã dựng trong Video Studio.",
        }
    return {
        "success": False,
        "platform": "tiktok",
        "mode": "requires_app_review",
        "error": "TikTok Direct Post yêu cầu App Review chính thức trên developers.tiktok.com; vui lòng xuất bản qua chế độ Inbox Draft sau khi hoàn tất OAuth.",
    }
