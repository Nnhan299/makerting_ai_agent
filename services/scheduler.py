"""
Bộ lập lịch tự động (Automated Scheduler) - AuraAI v3.0.
Sử dụng APScheduler quản lý tác vụ nền:
1. `publish_due_posts_job`: Tự động tìm và xuất bản các bài viết đến hạn (Approved & scheduled_date <= NOW).
2. `sync_metrics_and_learn_job`: Kéo chỉ số tương tác thật từ Facebook/YouTube, phân loại tier và tự động đưa bài viết 'high' vào Brand Memory (Closed-Loop Learning).
3. Hỗ trợ kích hoạt trực tiếp theo yêu cầu (publish_now, sync_metrics).
"""

import os
import json
import logging
from datetime import datetime, date
from typing import Dict, Any, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from database.connection import get_connection, get_db_type
from services.publishers.facebook_publisher import publish_text_or_photo, publish_reel, fetch_post_metrics
from services.publishers.youtube_publisher import upload_short, fetch_video_metrics
from services.publishers.website_publisher import (
    publish_to_wordpress,
    publish_to_webhook,
    publish_to_aura_web,
    publish_to_instagram,
    publish_to_tiktok,
    is_wordpress_configured,
    is_webhook_configured,
)
from services.vector_memory import save_brand_memory

logger = logging.getLogger("SchedulerService")
_SCHEDULER: Optional[BackgroundScheduler] = None


def _resolve_local_media_path(media_url: Optional[str]) -> Optional[str]:
    """Giải mã an toàn URL /media/... sang đường dẫn cục bộ tồn tại trên đĩa."""
    if not media_url or not isinstance(media_url, str):
        return None
    val = media_url.strip()
    media_root = os.path.abspath(os.getenv("MEDIA_DIR", "media"))
    if val.startswith("/media/"):
        rel = val[len("/media/"):].lstrip("/\\")
        cand = os.path.abspath(os.path.join(media_root, rel))
    elif os.path.isabs(val):
        cand = os.path.abspath(val)
    else:
        cand = os.path.abspath(os.path.join(media_root, val))
    try:
        if os.path.commonpath([media_root, cand]) != media_root:
            return None
    except ValueError:
        return None
    return cand if os.path.isfile(cand) else None


def _find_post_video_path(conn, post_id: int) -> str:
    """Tìm tệp video MP4 đã dựng gần nhất của bài viết từ DB hoặc thư mục generated_videos."""
    is_pg = get_db_type(conn) == "postgres"
    ph = "%s" if is_pg else "?"
    cur = conn.cursor()
    try:
        try:
            cur.execute(
                f"SELECT output_video_url FROM video_generation_jobs WHERE post_id = {ph} AND status = 'succeeded' AND output_video_url IS NOT NULL ORDER BY id DESC LIMIT 1",
                (post_id,),
            )
            row = cur.fetchone()
            if row:
                vurl = row["output_video_url"] if isinstance(row, dict) else row[0]
                resolved = _resolve_local_media_path(vurl)
                if resolved:
                    return resolved
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        try:
            cur.execute(
                f"SELECT file_path, file_url FROM media_assets WHERE post_id = {ph} AND asset_type IN ('generated_video', 'video', 'short_video') ORDER BY id DESC LIMIT 1",
                (post_id,),
            )
            row = cur.fetchone()
            if row:
                fpath = row["file_path"] if isinstance(row, dict) else row[0]
                furl = row["file_url"] if isinstance(row, dict) else row[1]
                resolved = _resolve_local_media_path(furl) or _resolve_local_media_path(fpath)
                if resolved:
                    return resolved
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        cur.close()

    fallback = os.path.join(os.path.abspath(os.getenv("MEDIA_DIR", "media")), "generated_videos", f"{post_id}.mp4")
    return fallback if os.path.isfile(fallback) else ""


def publish_post_now(post_id: int, force: bool = False, target_platform: Optional[str] = None) -> Dict[str, Any]:
    """
    Xuất bản ngay lập tức một bài viết lên nền tảng đích (Fanpage Facebook / Reels / YouTube Shorts / Website WordPress / Webhook / AuraAI Web).
    - Tuân thủ Quy tắc A3.13: Chặn xuất bản nếu bài viết chưa được người dùng phê duyệt (Approved/Published).
    - Chỉ đánh dấu `Published` trong DB khi nhà cung cấp trả về `success=True` (không báo ảo khi API lỗi).
    - Tự động đính kèm tệp ảnh thật (`media_url`) hoặc tệp video MP4 thật đã dựng từ DB.
    """
    conn = get_connection()
    is_pg = get_db_type(conn) == "postgres"
    cursor = conn.cursor()
    try:
        # Lấy thông tin bài viết kèm media_url
        param_ph = "%s" if is_pg else "?"
        try:
            cursor.execute(
                f"SELECT id, campaign_id, stage, channel, title, content, scheduled_date, status, media_url FROM campaign_posts WHERE id = {param_ph}",
                (post_id,),
            )
            has_media_col = True
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            cursor.execute(
                f"SELECT id, campaign_id, stage, channel, title, content, scheduled_date, status FROM campaign_posts WHERE id = {param_ph}",
                (post_id,),
            )
            has_media_col = False

        row = cursor.fetchone()
        if not row:
            raise ValueError(f"Không tìm thấy bài viết #{post_id}")

        if isinstance(row, dict):
            p_id = row["id"]
            p_cid = row["campaign_id"]
            p_chan = row["channel"]
            p_title = row["title"]
            p_content = row["content"]
            p_status = row.get("status") or "Pending"
            p_media_url = row.get("media_url")
        else:
            p_id, p_cid, _, p_chan, p_title, p_content, _, p_status = row[:8]
            p_media_url = row[8] if (has_media_col and len(row) > 8) else None

        # Quy tắc A3.13: Không xuất bản bài chưa được phê duyệt (trừ khi force=True)
        if not force and str(p_status or "").strip() not in ("Approved", "Published"):
            raise PermissionError(
                f"Bài viết #{post_id} đang ở trạng thái '{p_status}'. Vui lòng phê duyệt (Approved) trước khi xuất bản."
            )

        local_image_path = _resolve_local_media_path(p_media_url)
        local_video_path = _find_post_video_path(conn, p_id)

        channel_lower = (p_chan or "").lower()
        req_target = (target_platform or "").strip().lower()
        if not req_target or req_target == "auto":
            if "youtube" in channel_lower or "short" in channel_lower:
                req_target = "youtube_shorts"
            elif "reel" in channel_lower:
                req_target = "facebook_reels"
            elif any(k in channel_lower for k in ("website", "blog", "wordpress", "web")):
                if is_wordpress_configured():
                    req_target = "wordpress"
                elif is_webhook_configured():
                    req_target = "webhook"
                else:
                    req_target = "aura_web"
            else:
                req_target = "facebook_page"

        pub_res: Dict[str, Any] = {}
        platform = req_target
        ext_id = None
        post_url = None

        if req_target == "youtube_shorts":
            pub_res = upload_short(
                video_path=local_video_path,
                title=p_title or f"AuraAI Short #{p_id}",
                description=p_content,
            )
            ext_id = pub_res.get("video_id")
            post_url = pub_res.get("post_url")
        elif req_target == "facebook_reels":
            pub_res = publish_reel(
                video_path=local_video_path,
                description=f"{p_title}\n\n{p_content}",
            )
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")
        elif req_target == "wordpress":
            pub_res = publish_to_wordpress(
                title=p_title or f"Bài viết #{p_id}",
                content=p_content,
                image_path=local_image_path,
            )
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")
        elif req_target == "webhook":
            pub_res = publish_to_webhook(
                post_id=p_id,
                title=p_title or f"Bài viết #{p_id}",
                content=p_content,
                channel=p_chan or "Website",
                media_url=p_media_url,
                image_path=local_image_path,
            )
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")
        elif req_target == "aura_web":
            pub_res = publish_to_aura_web(post_id=p_id, title=p_title or "")
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")
        elif req_target == "instagram":
            pub_base = os.getenv("PUBLIC_MEDIA_BASE_URL", "").strip().rstrip("/")
            pub_img = f"{pub_base}{p_media_url}" if (pub_base and str(p_media_url or "").startswith("/media/")) else str(p_media_url or "")
            pub_res = publish_to_instagram(caption=f"{p_title}\n\n{p_content}", public_image_url=pub_img)
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")
        elif req_target == "tiktok":
            pub_res = publish_to_tiktok(title=p_title or f"AuraAI #{p_id}", video_path=local_video_path)
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")
        else:
            platform = "facebook_page"
            pub_res = publish_text_or_photo(
                message=f"{p_title}\n\n{p_content}",
                image_path=local_image_path,
            )
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")

        # CHỈ chuyển trạng thái Published nếu nhà cung cấp thực sự xuất bản thành công
        if not (pub_res or {}).get("success"):
            err_msg = (pub_res or {}).get("error") or f"Xuất bản lên {platform} thất bại."
            logger.warning(f"Xuất bản bài #{post_id} lên {platform} không thành công: {err_msg}")
            return {
                "success": False,
                "status": "Failed",
                "post_id": post_id,
                "platform": platform,
                "mode": (pub_res or {}).get("mode", "error"),
                "error": err_msg,
                "detail": err_msg,
            }

        # Cập nhật trạng thái bài viết thành Published
        cursor.execute(
            f"UPDATE campaign_posts SET status = 'Published' WHERE id = {param_ph}",
            (post_id,)
        )

        pub_mode = (pub_res or {}).get("mode", "simulated")
        # Lưu thông tin theo dõi vào published_posts_metrics (gắn rõ mode live vs simulated)
        if is_pg:
            cursor.execute(
                """INSERT INTO published_posts_metrics 
                   (post_id, platform, external_post_id, post_url, status, performance_tier, mode, data_source, published_at, last_synced_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                   RETURNING id""",
                (post_id, platform, ext_id, post_url, "Published", "medium", pub_mode, f"{platform}_publish")
            )
        else:
            now_iso = datetime.now().isoformat()
            cursor.execute(
                """INSERT INTO published_posts_metrics 
                   (post_id, platform, external_post_id, post_url, status, performance_tier, mode, data_source, published_at, last_synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (post_id, platform, ext_id, post_url, "Published", "medium", pub_mode, f"{platform}_publish", now_iso, now_iso)
            )

        conn.commit()
        logger.info(f"Đã xuất bản thành công bài viết #{post_id} lên {platform} (mode={pub_mode}): {post_url}")
        return {
            "success": True,
            "status": "Published",
            "post_id": post_id,
            "platform": platform,
            "external_post_id": ext_id,
            "post_url": post_url,
            "mode": pub_mode,
            "simulated": pub_mode == "simulated",
            "attached_image": bool(local_image_path),
            "attached_video": bool(local_video_path),
            "published_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
    finally:
        conn.close()


def sync_post_metrics_now(post_id: int) -> Dict[str, Any]:
    """
    Kéo chỉ số tương tác mới nhất của 1 bài viết và tự động học hỏi nếu đạt tier High.
    """
    conn = get_connection()
    is_pg = get_db_type(conn) == "postgres"
    cursor = conn.cursor()
    try:
        param_ph = "%s" if is_pg else "?"
        cursor.execute(
            f"SELECT id, post_id, platform, external_post_id, likes, comments, shares, views FROM published_posts_metrics WHERE post_id = {param_ph} ORDER BY id DESC LIMIT 1",
            (post_id,)
        )
        row = cursor.fetchone()
        if not row:
            # Tạo mới bản ghi metrics nếu chưa có
            ext_id = f"auto_sync_{post_id}"
            if is_pg:
                cursor.execute(
                    """INSERT INTO published_posts_metrics (post_id, platform, external_post_id, post_url, status)
                       VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                    (post_id, "facebook_page", ext_id, f"https://facebook.com/posts/{ext_id}", "Published")
                )
            else:
                cursor.execute(
                    """INSERT INTO published_posts_metrics (post_id, platform, external_post_id, post_url, status)
                       VALUES (?, ?, ?, ?, ?)""",
                    (post_id, "facebook_page", ext_id, f"https://facebook.com/posts/{ext_id}", "Published")
                )
            conn.commit()
            m_id = 1
            platform = "facebook_page"
        else:
            if isinstance(row, dict):
                m_id = row["id"]
                platform = row["platform"]
                ext_id = row["external_post_id"]
            else:
                m_id, _, platform, ext_id, _, _, _, _ = row

        # Lấy chỉ số từ nền tảng thật hoặc mô phỏng
        if "youtube" in platform:
            metrics = fetch_video_metrics(ext_id or f"yt_{post_id}")
        else:
            metrics = fetch_post_metrics(ext_id or f"fb_{post_id}")

        likes = metrics.get("likes", 0)
        comments = metrics.get("comments", 0)
        shares = metrics.get("shares", 0)
        views = metrics.get("views", 0)
        sync_mode = metrics.get("mode") or ("simulated" if (not ext_id or str(ext_id).startswith(("fb_post_", "fb_reel_", "yt_short_", "auto_sync_"))) else "live")

        # Tính điểm tương tác tổng hợp
        engagement_score = likes * 1.0 + comments * 2.5 + shares * 4.0 + views * 0.05
        if engagement_score >= 120.0:
            tier = "high"
        elif engagement_score >= 40.0:
            tier = "medium"
        else:
            tier = "low"

        # Cập nhật vào DB (lưu rõ mode để tách bạch dữ liệu mô phỏng khỏi tổng hợp KPI thật)
        if is_pg:
            cursor.execute(
                """UPDATE published_posts_metrics 
                   SET likes = %s, comments = %s, shares = %s, views = %s, performance_tier = %s, mode = %s, data_source = %s, last_synced_at = CURRENT_TIMESTAMP
                   WHERE id = %s""",
                (likes, comments, shares, views, tier, sync_mode, f"{platform}_sync", m_id)
            )
        else:
            now_iso = datetime.now().isoformat()
            cursor.execute(
                """UPDATE published_posts_metrics 
                   SET likes = ?, comments = ?, shares = ?, views = ?, performance_tier = ?, mode = ?, data_source = ?, last_synced_at = ?
                   WHERE id = ?""",
                (likes, comments, shares, views, tier, sync_mode, f"{platform}_sync", now_iso, m_id)
            )
        conn.commit()

        # VÒNG LẶP HỌC HỎI KHÉP KÍN (CLOSED-LOOP LEARNING):
        # CHỈ nạp vào Brand Memory khi số liệu đến từ nền tảng THẬT (mode == 'live'),
        # tuyệt đối KHÔNG nạp dữ liệu mô phỏng (simulated) để tránh nhiễm độc Brand Memory.
        learned = False
        learned_note = ""
        if tier == "high" and sync_mode == "live":
            cursor.execute(f"SELECT content, channel, campaign_id FROM campaign_posts WHERE id = {param_ph}", (post_id,))
            p_row = cursor.fetchone()
            if p_row:
                p_cnt = p_row["content"] if isinstance(p_row, dict) else p_row[0]
                p_chan = p_row["channel"] if isinstance(p_row, dict) else p_row[1]
                p_cid = str(p_row["campaign_id"] if isinstance(p_row, dict) else p_row[2])
                try:
                    save_brand_memory(
                        brand_id=p_cid,
                        memory_type="top_performing",
                        improved_text=p_cnt,
                        channel=p_chan,
                        feedback_note=f"Bài đăng thật đạt tương tác cao ({tier.upper()}): {likes} likes, {comments} cmt, {shares} shares.",
                        performance_score=engagement_score
                    )
                    learned = True
                    learned_note = "Đã nạp vào Brand Memory từ số liệu thật (mode=live)."
                    logger.info(f"ĐÃ TỰ ĐỘNG HỌC HỎI bài viết #{post_id} vào Brand Memory (tier: high, mode: live)")
                except Exception as e_mem:
                    logger.warning(f"Lỗi khi lưu memory: {e_mem}")
        elif tier == "high" and sync_mode != "live":
            learned_note = "Bỏ qua nạp Brand Memory vì chỉ số đang ở chế độ mô phỏng (mode=simulated)."

        return {
            "success": True,
            "post_id": post_id,
            "platform": platform,
            "mode": sync_mode,
            "simulated": sync_mode == "simulated",
            "likes": likes,
            "comments": comments,
            "shares": shares,
            "views": views,
            "performance_tier": tier,
            "engagement_score": round(engagement_score, 1),
            "learned_to_brand_memory": learned,
            "learned_note": learned_note,
        }
    finally:
        conn.close()


def publish_due_posts_job():
    """Tác vụ nền chạy định kỳ 1 phút: Xuất bản các bài đến hạn."""
    conn = get_connection()
    is_pg = get_db_type(conn) == "postgres"
    cursor = conn.cursor()
    try:
        today_str = date.today().strftime("%Y-%m-%d")
        if is_pg:
            cursor.execute(
                """SELECT id FROM campaign_posts 
                   WHERE status = 'Approved' 
                     AND scheduled_date <= CURRENT_DATE 
                     AND (is_deleted IS FALSE OR is_deleted IS NULL)
                   LIMIT 5"""
            )
        else:
            cursor.execute(
                """SELECT id FROM campaign_posts 
                   WHERE status = 'Approved' 
                     AND scheduled_date <= ? 
                     AND (is_deleted = 0 OR is_deleted IS NULL)
                   LIMIT 5""",
                (today_str,)
            )
        rows = cursor.fetchall()
        for row in rows:
            post_id = row["id"] if isinstance(row, dict) else row[0]
            try:
                publish_post_now(post_id)
            except Exception as e:
                logger.warning(f"Lỗi khi auto-publish bài #{post_id}: {e}")
    except Exception as e:
        logger.debug(f"Scheduler publish_due_posts_job: {e}")
    finally:
        conn.close()


def sync_metrics_and_learn_job():
    """Tác vụ nền chạy định kỳ 6 giờ: Đồng bộ tương tác và cập nhật Brand Memory."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT DISTINCT post_id FROM published_posts_metrics LIMIT 20")
        rows = cursor.fetchall()
        for row in rows:
            post_id = row["post_id"] if isinstance(row, dict) else row[0]
            try:
                sync_post_metrics_now(post_id)
            except Exception as e:
                logger.warning(f"Lỗi khi sync metrics bài #{post_id}: {e}")
    except Exception as e:
        logger.debug(f"Scheduler sync_metrics_and_learn_job: {e}")
    finally:
        conn.close()


def start_scheduler():
    """Khởi động BackgroundScheduler trong FastAPI lifespan."""
    global _SCHEDULER
    if _SCHEDULER is not None and _SCHEDULER.running:
        return _SCHEDULER

    # Không bật schedule tự động trong lúc chạy pytest để tránh chạy luồng ngầm
    if os.getenv("TESTING") == "1":
        return None

    _SCHEDULER = BackgroundScheduler(daemon=True)
    _SCHEDULER.add_job(publish_due_posts_job, "interval", minutes=1, id="publish_due_posts_job", replace_existing=True)
    _SCHEDULER.add_job(sync_metrics_and_learn_job, "interval", hours=6, id="sync_metrics_and_learn_job", replace_existing=True)
    _SCHEDULER.start()
    logger.info("APScheduler đã được kích hoạt thành công (Jobs: publish_due_posts, sync_metrics_and_learn).")
    return _SCHEDULER


def shutdown_scheduler():
    """Tắt scheduler khi tắt server."""
    global _SCHEDULER
    if _SCHEDULER is not None and _SCHEDULER.running:
        _SCHEDULER.shutdown(wait=False)
        _SCHEDULER = None
        logger.info("APScheduler đã được dừng an toàn.")
