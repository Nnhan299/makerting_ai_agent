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
from services.vector_memory import save_brand_memory

logger = logging.getLogger("SchedulerService")
_SCHEDULER: Optional[BackgroundScheduler] = None


def publish_post_now(post_id: int) -> Dict[str, Any]:
    """
    Xuất bản ngay lập tức một bài viết lên nền tảng xã hội tương ứng.
    """
    conn = get_connection()
    is_pg = get_db_type(conn) == "postgres"
    cursor = conn.cursor()
    try:
        # Lấy thông tin bài viết
        param_ph = "%s" if is_pg else "?"
        cursor.execute(f"SELECT id, campaign_id, stage, channel, title, content, scheduled_date, status FROM campaign_posts WHERE id = {param_ph}", (post_id,))
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"Không tìm thấy bài viết #{post_id}")

        if isinstance(row, dict):
            p_id = row["id"]
            p_cid = row["campaign_id"]
            p_chan = row["channel"]
            p_title = row["title"]
            p_content = row["content"]
        else:
            p_id, p_cid, _, p_chan, p_title, p_content, _, _ = row

        channel_lower = (p_chan or "").lower()
        pub_res = {}

        if "youtube" in channel_lower or "short" in channel_lower:
            # Đăng lên YouTube Shorts
            pub_res = upload_short(
                video_path="",  # Hoặc video dựng sẵn nếu có
                title=p_title or f"AuraAI Short #{p_id}",
                description=p_content
            )
            platform = "youtube_shorts"
            ext_id = pub_res.get("video_id")
            post_url = pub_res.get("post_url")
        elif "reel" in channel_lower:
            # Đăng lên Facebook Reels
            pub_res = publish_reel(
                video_path="",
                description=f"{p_title}\n\n{p_content}"
            )
            platform = "facebook_reels"
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")
        else:
            # Đăng lên Facebook Page
            pub_res = publish_text_or_photo(
                message=f"{p_title}\n\n{p_content}"
            )
            platform = "facebook_page"
            ext_id = pub_res.get("external_post_id")
            post_url = pub_res.get("post_url")

        # Cập nhật trạng thái bài viết thành Published
        cursor.execute(
            f"UPDATE campaign_posts SET status = 'Published' WHERE id = {param_ph}",
            (post_id,)
        )

        # Lưu thông tin theo dõi vào published_posts_metrics
        if is_pg:
            cursor.execute(
                """INSERT INTO published_posts_metrics 
                   (post_id, platform, external_post_id, post_url, status, performance_tier, published_at, last_synced_at)
                   VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                   RETURNING id""",
                (post_id, platform, ext_id, post_url, "Published", "medium")
            )
        else:
            now_iso = datetime.now().isoformat()
            cursor.execute(
                """INSERT INTO published_posts_metrics 
                   (post_id, platform, external_post_id, post_url, status, performance_tier, published_at, last_synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (post_id, platform, ext_id, post_url, "Published", "medium", now_iso, now_iso)
            )

        conn.commit()
        logger.info(f"Đã xuất bản thành công bài viết #{post_id} lên {platform}: {post_url}")
        return {
            "success": True,
            "post_id": post_id,
            "platform": platform,
            "external_post_id": ext_id,
            "post_url": post_url,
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

        # Tính điểm tương tác tổng hợp
        engagement_score = likes * 1.0 + comments * 2.5 + shares * 4.0 + views * 0.05
        if engagement_score >= 120.0:
            tier = "high"
        elif engagement_score >= 40.0:
            tier = "medium"
        else:
            tier = "low"

        # Cập nhật vào DB
        if is_pg:
            cursor.execute(
                """UPDATE published_posts_metrics 
                   SET likes = %s, comments = %s, shares = %s, views = %s, performance_tier = %s, last_synced_at = CURRENT_TIMESTAMP
                   WHERE id = %s""",
                (likes, comments, shares, views, tier, m_id)
            )
        else:
            now_iso = datetime.now().isoformat()
            cursor.execute(
                """UPDATE published_posts_metrics 
                   SET likes = ?, comments = ?, shares = ?, views = ?, performance_tier = ?, last_synced_at = ?
                   WHERE id = ?""",
                (likes, comments, shares, views, tier, now_iso, m_id)
            )
        conn.commit()

        # VÒNG LẶP HỌC HỎI KHÉP KÍN (CLOSED-LOOP LEARNING):
        # Nếu bài đạt tier 'high', tự động lưu vào Brand Memory để Agent 2 học theo
        learned = False
        if tier == "high":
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
                        feedback_note=f"Bài đăng đạt tương tác cao ({tier.upper()}): {likes} likes, {comments} cmt, {shares} shares.",
                        performance_score=engagement_score
                    )
                    learned = True
                    logger.info(f"ĐÃ TỰ ĐỘNG HỌC HỎI bài viết #{post_id} vào Brand Memory (tier: high)")
                except Exception as e_mem:
                    logger.warning(f"Lỗi khi lưu memory: {e_mem}")

        return {
            "success": True,
            "post_id": post_id,
            "platform": platform,
            "likes": likes,
            "comments": comments,
            "shares": shares,
            "views": views,
            "performance_tier": tier,
            "engagement_score": round(engagement_score, 1),
            "learned_to_brand_memory": learned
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
