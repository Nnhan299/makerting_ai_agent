"""
Cổng xuất bản Facebook Page & Reels (Facebook Publisher) - AuraAI v3.0.
Sử dụng httpx tương tác với Meta Graph API (v20.0+).
Hỗ trợ:
- `publish_text_or_photo`: Đăng bài viết kèm hình ảnh hoặc text lên Fanpage.
- `publish_reel`: Khởi tạo phiên upload video dọc và đăng Facebook Reels.
- `fetch_post_metrics`: Kéo chỉ số tương tác thật (likes, comments, shares) từ Graph API.
"""

import os
import time
import logging
from typing import Dict, Any, Optional
import httpx
from dotenv import load_dotenv
from services.publishers.website_publisher import detect_media_mime

load_dotenv()
logger = logging.getLogger("FacebookPublisher")

FB_API_BASE = "https://graph.facebook.com/v20.0"


def _get_fb_creds(page_id: Optional[str] = None, access_token: Optional[str] = None):
    pid = (page_id or os.getenv("FB_PAGE_ID", "")).strip()
    tok = (access_token or os.getenv("FB_PAGE_ACCESS_TOKEN", "")).strip()
    return pid, tok


def is_facebook_configured(page_id: Optional[str] = None, access_token: Optional[str] = None) -> bool:
    """Kiểm tra cấu hình Meta Graph API (đọc động từ env để nhận thay đổi từ AdminPortal ngay)."""
    pid, tok = _get_fb_creds(page_id, access_token)
    return bool(pid and tok and not tok.startswith("[") and not tok.startswith("your_"))


def test_facebook_connection(page_id: Optional[str] = None, access_token: Optional[str] = None) -> Dict[str, Any]:
    """Kiểm tra kết nối thật tới Meta Graph API và lấy tên Fanpage."""
    pid, tok = _get_fb_creds(page_id, access_token)
    if not is_facebook_configured(pid, tok):
        return {"ok": False, "channel": "facebook_page", "message": "Chưa cấu hình FB_PAGE_ID hoặc FB_PAGE_ACCESS_TOKEN."}
    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.get(f"{FB_API_BASE}/{pid}", params={"fields": "id,name,fan_count", "access_token": tok})
        data = r.json()
        if r.status_code == 200 and "id" in data:
            return {
                "ok": True,
                "channel": "facebook_page",
                "target_name": data.get("name") or pid,
                "fan_count": data.get("fan_count"),
                "message": f"Kết nối Fanpage '{data.get('name', pid)}' thành công (ID: {data.get('id')}).",
            }
        err = (data.get("error") or {}).get("message", r.text[:200])
        return {"ok": False, "channel": "facebook_page", "http_status": r.status_code, "message": f"Meta Graph API từ chối: {err}"}
    except Exception as exc:
        return {"ok": False, "channel": "facebook_page", "message": f"Lỗi kết nối Meta API: {exc}"}


def publish_text_or_photo(
    message: str,
    image_path: Optional[str] = None,
    page_id: Optional[str] = None,
    access_token: Optional[str] = None
) -> Dict[str, Any]:
    """
    Đăng bài viết hoặc ảnh lên Fanpage qua Meta Graph API.
    """
    pid, token = _get_fb_creds(page_id, access_token)

    # Chế độ chạy thử / Mock khi chưa có token thật
    if not pid or not token or os.getenv("TESTING") == "1" or token.startswith("[") or token.startswith("your_"):
        mock_id = f"fb_post_{int(time.time())}_{abs(hash(message)) % 10000}"
        logger.info(f"[SIMULATED] Xuất bản Facebook thành công: ID={mock_id}")
        return {
            "success": True,
            "platform": "facebook_page",
            "external_post_id": mock_id,
            "post_url": f"https://www.facebook.com/{pid or 'AuraAIPage'}/posts/{mock_id}",
            "mode": "simulated"
        }

    try:
        with httpx.Client(timeout=30.0) as client:
            if image_path and os.path.exists(image_path):
                # Đăng bài kèm ảnh qua endpoint /{page-id}/photos (nhận diện MIME thật PNG/JPG/WEBP)
                url = f"{FB_API_BASE}/{pid}/photos"
                img_mime = detect_media_mime(image_path)
                with open(image_path, "rb") as f:
                    files = {"source": (os.path.basename(image_path), f, img_mime)}
                    data = {"caption": message, "access_token": token}
                    resp = client.post(url, data=data, files=files)
            else:
                # Đăng bài text thông thường qua /{page-id}/feed
                url = f"{FB_API_BASE}/{pid}/feed"
                data = {"message": message, "access_token": token}
                resp = client.post(url, data=data)

            res_json = resp.json()
            if resp.status_code == 200 and "id" in res_json:
                ext_id = res_json["id"]
                return {
                    "success": True,
                    "platform": "facebook_page",
                    "external_post_id": ext_id,
                    "post_url": f"https://www.facebook.com/{ext_id}",
                    "mode": "live"
                }
            else:
                err_msg = res_json.get("error", {}).get("message", resp.text)
                logger.error(f"Lỗi Meta Graph API: {err_msg}")
                return {
                    "success": False,
                    "platform": "facebook_page",
                    "error": err_msg
                }
    except Exception as e:
        logger.error(f"Lỗi kết nối Facebook API: {e}")
        return {"success": False, "platform": "facebook_page", "error": str(e)}


def publish_reel(
    video_path: str,
    description: str,
    page_id: Optional[str] = None,
    access_token: Optional[str] = None
) -> Dict[str, Any]:
    """
    Xuất bản video dọc 9:16 lên Facebook Reels.
    Quy trình: 1. Khởi tạo session upload -> 2. Tải video lên -> 3. Công bố bài đăng.
    """
    pid, token = _get_fb_creds(page_id, access_token)

    if not pid or not token or os.getenv("TESTING") == "1" or token.startswith("[") or token.startswith("your_"):
        mock_id = f"fb_reel_{int(time.time())}"
        logger.info(f"[SIMULATED] Xuất bản Facebook Reel thành công: ID={mock_id}")
        return {
            "success": True,
            "platform": "facebook_reels",
            "external_post_id": mock_id,
            "post_url": f"https://www.facebook.com/reel/{mock_id}",
            "mode": "simulated"
        }

    try:
        with httpx.Client(timeout=120.0) as client:
            # Bước 1: Khởi tạo upload session
            init_url = f"{FB_API_BASE}/{pid}/video_reels"
            init_payload = {
                "upload_phase": "start",
                "access_token": token
            }
            init_res = client.post(init_url, data=init_payload).json()
            video_id = init_res.get("video_id")
            upload_url = init_res.get("upload_url")

            if not video_id or not upload_url:
                raise ValueError(f"Không nhận được upload session: {init_res}")

            # Bước 2: Upload file binary mp4
            file_size = os.path.getsize(video_path)
            with open(video_path, "rb") as f:
                headers = {
                    "Authorization": f"OAuth {token}",
                    "offset": "0",
                    "file_size": str(file_size)
                }
                client.post(upload_url, headers=headers, content=f.read())

            # Bước 3: Xuất bản Reel
            pub_payload = {
                "upload_phase": "finish",
                "access_token": token,
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": description
            }
            client.post(init_url, data=pub_payload)

            return {
                "success": True,
                "platform": "facebook_reels",
                "external_post_id": video_id,
                "post_url": f"https://www.facebook.com/reel/{video_id}",
                "mode": "live"
            }
    except Exception as e:
        logger.error(f"Lỗi đăng Facebook Reel: {e}")
        return {"success": False, "platform": "facebook_reels", "error": str(e)}


def fetch_post_metrics(
    external_post_id: str,
    access_token: Optional[str] = None
) -> Dict[str, Any]:
    """
    Lấy chỉ số tương tác thật (likes, comments, shares) từ Facebook Graph API.
    """
    _, token = _get_fb_creds(access_token=access_token)

    # Giả lập chỉ số thực tế nếu là mock id hoặc chưa cấu hình
    if not token or external_post_id.startswith("fb_post_") or external_post_id.startswith("fb_reel_") or token.startswith("["):
        # Sinh chỉ số mô phỏng tăng dần theo thời gian
        h = abs(hash(external_post_id))
        base_likes = (h % 350) + 45
        base_comments = (h % 65) + 8
        base_shares = (h % 25) + 3
        base_views = (h % 2500) + 500
        return {
            "likes": base_likes,
            "comments": base_comments,
            "shares": base_shares,
            "views": base_views,
            "mode": "simulated",
        }

    try:
        with httpx.Client(timeout=10.0) as client:
            url = f"{FB_API_BASE}/{external_post_id}?fields=reactions.summary(true),comments.summary(true),shares&access_token={token}"
            resp = client.get(url)
            data = resp.json()
            likes = data.get("reactions", {}).get("summary", {}).get("total_count", 0)
            comments = data.get("comments", {}).get("summary", {}).get("total_count", 0)
            shares = data.get("shares", {}).get("count", 0)
            return {
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "views": likes * 8 + comments * 15,  # Ước lượng khi chưa có quyền read_insights
                "views_estimated": True,
                "estimate_note": "views đang tạm ước lượng do chưa bật quyền Meta read_insights (post_impressions).",
                "mode": "live",
            }
    except Exception as e:
        logger.warning(f"Lỗi lấy metrics từ Facebook: {e}")
        return {"likes": 0, "comments": 0, "shares": 0, "views": 0, "mode": "error"}
