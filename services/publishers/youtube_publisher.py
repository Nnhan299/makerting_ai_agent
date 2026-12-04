"""
Cổng xuất bản YouTube Shorts (YouTube Publisher) - AuraAI v3.0.
Sử dụng YouTube Data API v3 (google-api-python-client).
Hỗ trợ:
- `upload_short`: Tự động gắn tag #Shorts, tải video dọc 9:16 và xuất bản.
- `fetch_video_metrics`: Kéo chỉ số xem, thích, bình luận từ YouTube Data API.
"""

import os
import time
import logging
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("YouTubePublisher")

def _get_yt_paths():
    return (
        os.getenv("YT_CLIENT_SECRETS_FILE", "credentials/youtube_client_secrets.json"),
        os.getenv("YT_TOKEN_FILE", "credentials/youtube_token.json"),
    )


def is_youtube_configured() -> bool:
    """Kiểm tra file thông tin xác thực Google OAuth2."""
    sec, tok = _get_yt_paths()
    return os.path.exists(tok) or os.path.exists(sec)


def test_youtube_connection() -> Dict[str, Any]:
    """Kiểm tra token OAuth2 YouTube Data API v3 và lấy tên kênh thật."""
    sec, tok = _get_yt_paths()
    if not os.path.exists(tok):
        return {
            "ok": False,
            "channel": "youtube_shorts",
            "message": f"Chưa có tệp token OAuth2 ({tok}). Hãy chạy `py -3.11 scripts/auth_youtube.py` để cấp quyền YouTube.",
        }
    try:
        from googleapiclient.discovery import build
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_file(tok)
        youtube = build("youtube", "v3", credentials=creds)
        res = youtube.channels().list(part="snippet", mine=True).execute()
        items = res.get("items") or []
        if items:
            ch_title = (items[0].get("snippet") or {}).get("title") or "YouTube Channel"
            return {"ok": True, "channel": "youtube_shorts", "target_name": ch_title, "message": f"Kết nối kênh YouTube '{ch_title}' thành công."}
        return {"ok": False, "channel": "youtube_shorts", "message": "Token hợp lệ nhưng tài khoản Google chưa có kênh YouTube."}
    except Exception as exc:
        return {"ok": False, "channel": "youtube_shorts", "message": f"Lỗi xác thực YouTube OAuth2: {exc}"}


def upload_short(
    video_path: str,
    title: str,
    description: str = "",
    tags: Optional[List[str]] = None,
    privacy_status: str = "public"
) -> Dict[str, Any]:
    """
    Tải video lên YouTube Shorts. Tự động gắn `#Shorts` vào tiêu đề và mô tả.
    """
    if tags is None:
        tags = ["Shorts", "MarketingAI", "AuraAI"]
    elif "Shorts" not in tags:
        tags.append("Shorts")

    clean_title = title if "#Shorts" in title else f"{title} #Shorts"
    clean_desc = description if "#Shorts" in description else f"{description}\n\n#Shorts #AuraAI"

    # Chế độ Mock / Chưa cấu hình OAuth2 token
    if not is_youtube_configured() or os.getenv("TESTING") == "1":
        mock_id = f"yt_short_{int(time.time())}_{abs(hash(title)) % 10000}"
        logger.info(f"[SIMULATED] Xuất bản YouTube Shorts thành công: ID={mock_id}")
        return {
            "success": True,
            "platform": "youtube_shorts",
            "video_id": mock_id,
            "post_url": f"https://youtube.com/shorts/{mock_id}",
            "title": clean_title,
            "mode": "simulated"
        }

    try:
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        from google.oauth2.credentials import Credentials

        _, yt_tok = _get_yt_paths()
        creds = Credentials.from_authorized_user_file(yt_tok)
        youtube = build("youtube", "v3", credentials=creds)

        body = {
            "snippet": {
                "title": clean_title[:100],
                "description": clean_desc[:5000],
                "tags": tags,
                "categoryId": "22"  # People & Blogs
            },
            "status": {
                "privacyStatus": privacy_status,
                "selfDeclaredMadeForKids": False
            }
        }

        media = MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/mp4")
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
        response = request.execute()

        video_id = response.get("id")
        return {
            "success": True,
            "platform": "youtube_shorts",
            "video_id": video_id,
            "post_url": f"https://youtube.com/shorts/{video_id}",
            "title": clean_title,
            "mode": "live"
        }
    except Exception as e:
        logger.error(f"Lỗi tải YouTube Short: {e}")
        return {"success": False, "platform": "youtube_shorts", "error": str(e)}


def fetch_video_metrics(video_id: str) -> Dict[str, Any]:
    """
    Lấy chỉ số viewCount, likeCount, commentCount từ YouTube Data API v3.
    """
    if not is_youtube_configured() or video_id.startswith("yt_short_") or os.getenv("TESTING") == "1":
        h = abs(hash(video_id))
        return {
            "views": (h % 5000) + 1200,
            "likes": (h % 600) + 80,
            "comments": (h % 120) + 15,
            "shares": (h % 90) + 10,
            "mode": "simulated",
        }

    try:
        from googleapiclient.discovery import build
        from google.oauth2.credentials import Credentials

        _, yt_tok = _get_yt_paths()
        creds = Credentials.from_authorized_user_file(yt_tok)
        youtube = build("youtube", "v3", credentials=creds)

        req = youtube.videos().list(part="statistics", id=video_id)
        res = req.execute()
        items = res.get("items", [])
        if items:
            stats = items[0].get("statistics", {})
            return {
                "views": int(stats.get("viewCount", 0)),
                "likes": int(stats.get("likeCount", 0)),
                "comments": int(stats.get("commentCount", 0)),
                "shares": int(stats.get("likeCount", 0)) // 5,
                "shares_estimated": True,
                "estimate_note": "YouTube Data API v3 không trả trực tiếp shareCount; shares đang tạm ước lượng từ likeCount // 5.",
                "mode": "live",
            }
        return {"views": 0, "likes": 0, "comments": 0, "shares": 0, "mode": "live"}
    except Exception as e:
        logger.warning(f"Lỗi lấy metrics YouTube: {e}")
        return {"views": 0, "likes": 0, "comments": 0, "shares": 0, "mode": "error"}
