"""
Module CRUD hỗ trợ Dual-Database (PostgreSQL & SQLite tự động chuyển đổi).
Nhận kết nối (conn) làm tham số đầu tiên, tự động thích ứng cú pháp và kiểu dữ liệu.
"""

import json
from datetime import datetime
from typing import Optional, List, Dict, Any
from database.connection import get_db_type

try:
    from psycopg.types.json import Json
except ImportError:
    Json = None


def _is_pg(conn) -> bool:
    return get_db_type(conn) == "postgres"


def _row_to_dict(row) -> Dict[str, Any]:
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    return dict(row)


def _parse_violations(val: Any) -> list:
    if val is None:
        return []
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:
            return []
    return []


# ============================================================
# === CAMPAIGNS ===
# ============================================================

def create_campaign(conn, name: str, product_name: str,
                    target_audience: str = "", budget: str = "",
                    channels: str = "", start_date: str = "",
                    end_date: str = "") -> int:
    """Tạo chiến dịch mới (hỗ trợ cả PostgreSQL & SQLite)."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO campaigns 
                   (name, product_name, target_audience, budget, channels, start_date, end_date)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   RETURNING id""",
                (name, product_name, target_audience, budget, channels, start_date, end_date)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            now = datetime.now().isoformat()
            cursor.execute(
                """INSERT INTO campaigns 
                   (name, product_name, target_audience, budget, channels, start_date, end_date, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (name, product_name, target_audience, budget, channels, start_date, end_date, now, now)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def get_all_campaigns(conn) -> List[Dict[str, Any]]:
    """Lấy danh sách tất cả chiến dịch."""
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM campaigns ORDER BY created_at DESC")
        rows = cursor.fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        cursor.close()


def get_campaign_by_id(conn, campaign_id: int) -> Optional[Dict[str, Any]]:
    """Lấy chi tiết 1 chiến dịch theo ID."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM campaigns WHERE id = {param_ph}", (campaign_id,))
        row = cursor.fetchone()
        return _row_to_dict(row)
    finally:
        cursor.close()


def update_campaign(conn, campaign_id: int, **kwargs) -> bool:
    """Cập nhật thông tin chiến dịch."""
    if not kwargs:
        return False
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    
    set_clause = ", ".join(f"{k} = {param_ph}" for k in kwargs.keys())
    values = list(kwargs.values()) + [campaign_id]
    
    cursor = conn.cursor()
    try:
        cursor.execute(f"UPDATE campaigns SET {set_clause} WHERE id = {param_ph}", values)
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def update_campaign_status(conn, campaign_id: int, new_status: str) -> bool:
    """Cập nhật trạng thái chiến dịch."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"UPDATE campaigns SET status = {param_ph} WHERE id = {param_ph}", (new_status, campaign_id))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def delete_campaign(conn, campaign_id: int) -> bool:
    """Xóa chiến dịch theo ID."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"DELETE FROM campaigns WHERE id = {param_ph}", (campaign_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


# ============================================================
# === CAMPAIGN_POSTS ===
# ============================================================

def create_post(conn, campaign_id: int, stage: str,
                channel: str, title: str = "", content: str = "",
                scheduled_date: str = "") -> int:
    """Tạo 1 bài viết mới cho chiến dịch."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO campaign_posts 
                   (campaign_id, stage, channel, title, content, scheduled_date)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   RETURNING id""",
                (campaign_id, stage, channel, title, content, scheduled_date if scheduled_date else None)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO campaign_posts 
                   (campaign_id, stage, channel, title, content, scheduled_date)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (campaign_id, stage, channel, title, content, scheduled_date if scheduled_date else None)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def _normalize_post_hashtags_list(raw: Any) -> List[str]:
    """Chuẩn hóa cột hashtags (PG TEXT[] hoặc SQLite JSON string) thành list[str]."""
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        txt = raw.strip()
        if txt.startswith("["):
            try:
                parsed = json.loads(txt)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except Exception:
                pass
        if txt.startswith("{") and txt.endswith("}"):
            inner = txt[1:-1].strip()
            if not inner:
                return []
            return [p.strip().strip('"') for p in inner.split(",") if p.strip().strip('"')]
        return [tok.strip() for tok in txt.replace(",", " ").split() if tok.strip().startswith("#")]
    return []


def _parse_ad_meta(raw: Any) -> Dict[str, Any]:
    """Parse cột ad_metadata_json thành dict cấu trúc bài quảng cáo thật."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def _enrich_post_row(row: Any) -> Dict[str, Any]:
    d = _row_to_dict(row)
    if d is not None:
        d["hashtags"] = _normalize_post_hashtags_list(d.get("hashtags"))
        d["ad_meta"] = _parse_ad_meta(d.get("ad_metadata_json"))
    return d


def create_posts_bulk(conn, posts: List[Dict[str, Any]]) -> List[int]:
    """Tạo nhiều bài viết cùng lúc (bảo toàn đầy đủ format, hook, hashtags, ad_metadata_json)."""
    is_pg = _is_pg(conn)
    ids = []
    cursor = conn.cursor()
    try:
        for post in posts:
            scheduled = post.get("scheduled_date")
            title = post.get("title", "")
            hook = (post.get("hook") or "").strip() or None
            content = post.get("content", "")
            channel = post.get("channel", "Facebook")
            stage = post.get("stage", "Teaser")
            fmt = (post.get("format") or "text_post").strip()
            tags_list = _normalize_post_hashtags_list(post.get("hashtags"))
            ad_meta = post.get("ad_meta") if isinstance(post.get("ad_meta"), dict) else {}
            ad_meta_json = json.dumps(ad_meta, ensure_ascii=False) if ad_meta else None
            post_kind = (post.get("post_kind") or ("paid_ad" if ad_meta.get("is_sponsored") else "organic")).strip()
            camp_id = post["campaign_id"]
            media_url = post.get("media_url")

            if is_pg:
                try:
                    cursor.execute("SAVEPOINT sp_post_insert")
                    cursor.execute(
                        """INSERT INTO campaign_posts
                           (campaign_id, stage, channel, title, content, scheduled_date, media_url, format, hook, hashtags, ad_metadata_json, post_kind)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                           RETURNING id""",
                        (camp_id, stage, channel, title, content, scheduled if scheduled else None, media_url, fmt, hook, tags_list, ad_meta_json, post_kind)
                    )
                    row = cursor.fetchone()
                    cursor.execute("RELEASE SAVEPOINT sp_post_insert")
                except Exception:
                    cursor.execute("ROLLBACK TO SAVEPOINT sp_post_insert")
                    try:
                        cursor.execute("SAVEPOINT sp_post_insert_v2")
                        cursor.execute(
                            """INSERT INTO campaign_posts
                               (campaign_id, stage, channel, title, content, scheduled_date, media_url, format, hook, hashtags)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                               RETURNING id""",
                            (camp_id, stage, channel, title, content, scheduled if scheduled else None, media_url, fmt, hook, tags_list)
                        )
                        row = cursor.fetchone()
                        cursor.execute("RELEASE SAVEPOINT sp_post_insert_v2")
                    except Exception:
                        cursor.execute("ROLLBACK TO SAVEPOINT sp_post_insert_v2")
                        cursor.execute(
                            """INSERT INTO campaign_posts
                               (campaign_id, stage, channel, title, content, scheduled_date, media_url)
                               VALUES (%s, %s, %s, %s, %s, %s, %s)
                               RETURNING id""",
                            (camp_id, stage, channel, title, content, scheduled if scheduled else None, media_url)
                        )
                        row = cursor.fetchone()
                ids.append(row["id"] if isinstance(row, dict) else row[0])
            else:
                tags_json = json.dumps(tags_list, ensure_ascii=False)
                try:
                    cursor.execute(
                        """INSERT INTO campaign_posts
                           (campaign_id, stage, channel, title, content, scheduled_date, media_url, format, hook, hashtags, ad_metadata_json, post_kind)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (camp_id, stage, channel, title, content, scheduled if scheduled else None, media_url, fmt, hook, tags_json, ad_meta_json, post_kind)
                    )
                except Exception:
                    try:
                        cursor.execute(
                            """INSERT INTO campaign_posts
                               (campaign_id, stage, channel, title, content, scheduled_date, media_url, format, hook, hashtags)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (camp_id, stage, channel, title, content, scheduled if scheduled else None, media_url, fmt, hook, tags_json)
                        )
                    except Exception:
                        cursor.execute(
                            """INSERT INTO campaign_posts
                               (campaign_id, stage, channel, title, content, scheduled_date, media_url)
                               VALUES (?, ?, ?, ?, ?, ?, ?)""",
                            (camp_id, stage, channel, title, content, scheduled if scheduled else None, media_url)
                        )
                ids.append(cursor.lastrowid)
        conn.commit()
        return ids
    finally:
        cursor.close()


def get_posts_by_campaign(conn, campaign_id: int) -> List[Dict[str, Any]]:
    """Lấy danh sách bài viết đang hoạt động (loại bỏ bài đã soft-delete) theo chiến dịch."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cond = "COALESCE(is_deleted, FALSE) = FALSE" if is_pg else "COALESCE(is_deleted, 0) = 0"
        try:
            if is_pg:
                cursor.execute("SAVEPOINT sp_get_camp_posts")
            cursor.execute(
                f"SELECT * FROM campaign_posts WHERE campaign_id = {param_ph} AND {cond} ORDER BY scheduled_date ASC, id ASC",
                (campaign_id,)
            )
            rows = cursor.fetchall()
            if is_pg:
                cursor.execute("RELEASE SAVEPOINT sp_get_camp_posts")
        except Exception:
            if is_pg:
                cursor.execute("ROLLBACK TO SAVEPOINT sp_get_camp_posts")
            cursor.execute(
                f"SELECT * FROM campaign_posts WHERE campaign_id = {param_ph} ORDER BY scheduled_date ASC, id ASC",
                (campaign_id,)
            )
            rows = cursor.fetchall()
        return [_enrich_post_row(r) for r in rows]
    finally:
        cursor.close()


def get_all_posts(conn) -> List[Dict[str, Any]]:
    """Lấy danh sách tất cả bài viết đang hoạt động (loại bỏ bài đã soft-delete)."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        cond = "COALESCE(is_deleted, FALSE) = FALSE" if is_pg else "COALESCE(is_deleted, 0) = 0"
        try:
            if is_pg:
                cursor.execute("SAVEPOINT sp_get_all_posts")
            cursor.execute(f"SELECT * FROM campaign_posts WHERE {cond} ORDER BY scheduled_date ASC, id ASC")
            rows = cursor.fetchall()
            if is_pg:
                cursor.execute("RELEASE SAVEPOINT sp_get_all_posts")
        except Exception:
            if is_pg:
                cursor.execute("ROLLBACK TO SAVEPOINT sp_get_all_posts")
            cursor.execute("SELECT * FROM campaign_posts ORDER BY scheduled_date ASC, id ASC")
            rows = cursor.fetchall()
        return [_enrich_post_row(r) for r in rows]
    finally:
        cursor.close()


def get_post_by_id(conn, post_id: int) -> Optional[Dict[str, Any]]:
    """Lấy thông tin 1 bài viết theo ID."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM campaign_posts WHERE id = {param_ph}", (post_id,))
        row = cursor.fetchone()
        return _enrich_post_row(row) if row else None
    finally:
        cursor.close()


def update_post_content(
    conn,
    post_id: int,
    title: str,
    content: str,
    media_url: Optional[str] = None,
    hook: Optional[str] = None,
    hashtags: Optional[List[str]] = None,
    ad_meta: Optional[Dict[str, Any]] = None,
    post_kind: Optional[str] = None,
    disclosure_label: Optional[str] = None,
) -> bool:
    """Cập nhật tiêu đề, nội dung, media và bộ cấu trúc bài quảng cáo (hook, hashtags, ad_meta)."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        sets = [f"title = {param_ph}", f"content = {param_ph}"]
        params: List[Any] = [title, content]
        if media_url is not None:
            sets.append(f"media_url = {param_ph}")
            params.append(media_url)
        if hook is not None:
            sets.append(f"hook = {param_ph}")
            params.append(hook)
        if hashtags is not None:
            norm_tags = _normalize_post_hashtags_list(hashtags)
            sets.append(f"hashtags = {param_ph}")
            params.append(norm_tags if is_pg else json.dumps(norm_tags, ensure_ascii=False))
        if ad_meta is not None:
            sets.append(f"ad_metadata_json = {param_ph}")
            params.append(json.dumps(ad_meta, ensure_ascii=False))
        if post_kind is not None:
            sets.append(f"post_kind = {param_ph}")
            params.append(post_kind)
        if disclosure_label is not None:
            sets.append(f"disclosure_label = {param_ph}")
            params.append(disclosure_label)

        params.append(post_id)
        try:
            if is_pg:
                cursor.execute("SAVEPOINT sp_post_upd")
            cursor.execute(f"UPDATE campaign_posts SET {', '.join(sets)} WHERE id = {param_ph}", tuple(params))
            if is_pg:
                cursor.execute("RELEASE SAVEPOINT sp_post_upd")
        except Exception:
            if is_pg:
                cursor.execute("ROLLBACK TO SAVEPOINT sp_post_upd")
            if media_url is not None:
                cursor.execute(
                    f"UPDATE campaign_posts SET title = {param_ph}, content = {param_ph}, media_url = {param_ph} WHERE id = {param_ph}",
                    (title, content, media_url, post_id)
                )
            else:
                cursor.execute(
                    f"UPDATE campaign_posts SET title = {param_ph}, content = {param_ph} WHERE id = {param_ph}",
                    (title, content, post_id)
                )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def update_post_media(conn, post_id: int, media_url: str) -> bool:
    """Cập nhật hình ảnh bài viết từ Thư viện ảnh hoặc Upload mới."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"UPDATE campaign_posts SET media_url = {param_ph} WHERE id = {param_ph}",
            (media_url, post_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def update_post_status(conn, post_id: int, new_status: str) -> bool:
    """Cập nhật trạng thái bài viết (Pending/Approved/Rejected/Published)."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"UPDATE campaign_posts SET status = {param_ph} WHERE id = {param_ph}",
            (new_status, post_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def mark_post_as_published(conn, post_id: int, published_url: str = "") -> bool:
    """Đánh dấu bài viết đã xuất bản tự động thành công lên mạng xã hội kèm thời gian và link bài."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    now_expr = "CURRENT_TIMESTAMP" if is_pg else "datetime('now')"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"UPDATE campaign_posts SET status = 'Published', published_at = {now_expr}, published_url = {param_ph} WHERE id = {param_ph}",
            (published_url, post_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def soft_delete_posts_by_campaign(conn, campaign_id: int) -> bool:
    """Đánh dấu ẩn (is_deleted=TRUE) cho các bài viết cũ của chiến dịch thay vì xóa cứng."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(f"UPDATE campaign_posts SET is_deleted = TRUE WHERE campaign_id = {param_ph}", (campaign_id,))
        else:
            cursor.execute(f"UPDATE campaign_posts SET is_deleted = 1 WHERE campaign_id = {param_ph}", (campaign_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def delete_posts_by_campaign(conn, campaign_id: int) -> bool:
    """Xóa tất cả bài viết thuộc 1 chiến dịch."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"DELETE FROM campaign_posts WHERE campaign_id = {param_ph}", (campaign_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


# ============================================================
# === BRAND_RULES ===
# ============================================================

def create_brand_rule(conn, rule_name: str,
                      forbidden_words: Any = "", mandatory_keywords: Any = "",
                      tone_of_voice: str = "", industry: str = "", **kwargs) -> int:
    """Tạo bộ quy tắc thương hiệu mới."""
    if isinstance(forbidden_words, (list, tuple)):
        forbidden_words = ", ".join(str(w) for w in forbidden_words)
    if isinstance(mandatory_keywords, (list, tuple)):
        mandatory_keywords = ", ".join(str(w) for w in mandatory_keywords)
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO brand_rules 
                   (rule_name, forbidden_words, mandatory_keywords, tone_of_voice)
                   VALUES (%s, %s, %s, %s)
                   RETURNING id""",
                (rule_name, forbidden_words, mandatory_keywords, tone_of_voice)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO brand_rules 
                   (rule_name, forbidden_words, mandatory_keywords, tone_of_voice)
                   VALUES (?, ?, ?, ?)""",
                (rule_name, forbidden_words, mandatory_keywords, tone_of_voice)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def get_all_brand_rules(conn) -> List[Dict[str, Any]]:
    """Lấy danh sách tất cả bộ quy tắc thương hiệu."""
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM brand_rules ORDER BY created_at DESC")
        rows = cursor.fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        cursor.close()


def get_brand_rule_by_id(conn, rule_id: int) -> Optional[Dict[str, Any]]:
    """Lấy thông tin 1 bộ quy tắc theo ID."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM brand_rules WHERE id = {param_ph}", (rule_id,))
        row = cursor.fetchone()
        return _row_to_dict(row)
    finally:
        cursor.close()


def update_brand_rule(conn, rule_id: int, **kwargs) -> bool:
    """Cập nhật bộ quy tắc thương hiệu."""
    if not kwargs:
        return False
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    set_clause = ", ".join(f"{k} = {param_ph}" for k in kwargs.keys())
    values = list(kwargs.values()) + [rule_id]
    
    cursor = conn.cursor()
    try:
        cursor.execute(f"UPDATE brand_rules SET {set_clause} WHERE id = {param_ph}", values)
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def delete_brand_rule(conn, rule_id: int) -> bool:
    """Xóa bộ quy tắc thương hiệu."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"DELETE FROM brand_rules WHERE id = {param_ph}", (rule_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


# ============================================================
# === AUDIT_LOGS ===
# ============================================================

def create_audit_log(conn, post_id: int, rule_id: int,
                     compliance_score: float, violations_json: list,
                     suggestions: str = "") -> int:
    """Tạo log kiểm duyệt cho 1 bài viết."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            v_val = Json(violations_json) if Json else json.dumps(violations_json, ensure_ascii=False)
            cursor.execute(
                """INSERT INTO audit_logs 
                   (post_id, rule_id, compliance_score, violations_json, suggestions)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id""",
                (post_id, rule_id, compliance_score, v_val, suggestions)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO audit_logs 
                   (post_id, rule_id, compliance_score, violations_json, suggestions)
                   VALUES (?, ?, ?, ?, ?)""",
                (post_id, rule_id, compliance_score, json.dumps(violations_json, ensure_ascii=False), suggestions)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def create_audit_logs_bulk(conn, logs: List[Dict[str, Any]]) -> List[int]:
    """Tạo nhiều audit log cùng lúc."""
    is_pg = _is_pg(conn)
    ids = []
    cursor = conn.cursor()
    try:
        for log in logs:
            violations = log.get("violations_json", [])
            post_id = log["post_id"]
            rule_id = log["rule_id"]
            score = log["compliance_score"]
            qual_score = log.get("quality_score", 85.0)
            iter_round = log.get("iteration_round", 1)
            sug = log.get("suggestions", "")
            
            if is_pg:
                v_val = Json(violations) if Json else json.dumps(violations, ensure_ascii=False)
                cursor.execute(
                    """INSERT INTO audit_logs 
                       (post_id, rule_id, compliance_score, quality_score, violations_json, suggestions, iteration_round)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       RETURNING id""",
                    (post_id, rule_id, score, qual_score, v_val, sug, iter_round)
                )
                row = cursor.fetchone()
                ids.append(row["id"] if isinstance(row, dict) else row[0])
            else:
                cursor.execute(
                    """INSERT INTO audit_logs 
                       (post_id, rule_id, compliance_score, quality_score, violations_json, suggestions, iteration_round)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (post_id, rule_id, score, qual_score, json.dumps(violations, ensure_ascii=False), sug, iter_round)
                )
                ids.append(cursor.lastrowid)
        conn.commit()
        return ids
    finally:
        cursor.close()


def get_audit_by_post(conn, post_id: int) -> Optional[Dict[str, Any]]:
    """Lấy kết quả kiểm duyệt mới nhất của 1 bài viết."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"SELECT * FROM audit_logs WHERE post_id = {param_ph} ORDER BY audited_at DESC LIMIT 1",
            (post_id,)
        )
        row = cursor.fetchone()
        if row:
            d = _row_to_dict(row)
            d["violations_json"] = _parse_violations(d.get("violations_json"))
            return d
        return None
    finally:
        cursor.close()


def get_audits_by_campaign(conn, campaign_id: int) -> List[Dict[str, Any]]:
    """Lấy tất cả kết quả kiểm duyệt của 1 chiến dịch."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"""SELECT al.*, cp.title as post_title, cp.stage, cp.channel
               FROM audit_logs al
               JOIN campaign_posts cp ON al.post_id = cp.id
               WHERE cp.campaign_id = {param_ph}
               ORDER BY al.audited_at DESC""",
            (campaign_id,)
        )
        rows = cursor.fetchall()
        results = []
        for r in rows:
            d = _row_to_dict(r)
            d["violations_json"] = _parse_violations(d.get("violations_json"))
            results.append(d)
        return results
    finally:
        cursor.close()


def get_all_audits(conn) -> List[Dict[str, Any]]:
    """Lấy tất cả kết quả kiểm duyệt trong toàn bộ hệ thống."""
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM audit_logs ORDER BY id ASC")
        rows = cursor.fetchall()
        results = []
        for r in rows:
            d = _row_to_dict(r)
            d["violations_json"] = _parse_violations(d.get("violations_json"))
            results.append(d)
        return results
    finally:
        cursor.close()


# ============================================================
# === USERS & AUTHENTICATION ===
# ============================================================

def hash_password(password: str) -> str:
    """Hash mật khẩu bằng PBKDF2-HMAC-SHA256 kèm salt ngẫu nhiên 16 byte."""
    from utils.auth import hash_password as _pbkdf2_hash
    return _pbkdf2_hash(password)


def create_user(conn, username: str, password: str, full_name: str,
                email: str = "", role: str = "Content Creator") -> int:
    """Tạo người dùng mới."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    pwd_hash = hash_password(password)
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO users (username, password_hash, full_name, email, role, is_active)
                   VALUES (%s, %s, %s, %s, %s, TRUE)
                   RETURNING id""",
                (username.strip(), pwd_hash, full_name.strip(), email.strip(), role)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO users (username, password_hash, full_name, email, role, is_active)
                   VALUES (?, ?, ?, ?, ?, 1)""",
                (username.strip(), pwd_hash, full_name.strip(), email.strip(), role)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def authenticate_user(conn, username: str, password: str) -> Optional[Dict[str, Any]]:
    """Xác thực đăng nhập theo username & password (hỗ trợ PBKDF2 + tự nâng cấp hash SHA-256 cũ, ghi nhận last_login)."""
    from utils.auth import verify_password, needs_rehash, hash_password as _pbkdf2_hash
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"SELECT * FROM users WHERE username = {param_ph}",
            (username.strip(),)
        )
        row = cursor.fetchone()
        if not row:
            return None
        d = _row_to_dict(row)
        if not d.get("is_active"):
            return None
        stored_hash = str(d.get("password_hash") or "")
        if not verify_password(password, stored_hash):
            return None

        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # Tự nâng cấp mật khẩu cũ (SHA-256 trần) sang PBKDF2-HMAC-SHA256 kèm salt & cập nhật last_login
        try:
            if needs_rehash(stored_hash):
                new_hash = _pbkdf2_hash(password)
                if is_pg:
                    cursor.execute(
                        "UPDATE users SET password_hash = %s, last_login = CURRENT_TIMESTAMP WHERE id = %s",
                        (new_hash, d["id"])
                    )
                else:
                    cursor.execute(
                        "UPDATE users SET password_hash = ?, last_login = ? WHERE id = ?",
                        (new_hash, now_iso, d["id"])
                    )
            else:
                if is_pg:
                    cursor.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = %s", (d["id"],))
                else:
                    cursor.execute("UPDATE users SET last_login = ? WHERE id = ?", (now_iso, d["id"]))
            conn.commit()
            d["last_login"] = now_iso
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        return d
    finally:
        cursor.close()


def get_all_users(conn) -> List[Dict[str, Any]]:
    """Lấy danh sách tất cả người dùng hệ thống (kèm last_login thật nếu có)."""
    cursor = conn.cursor()
    try:
        try:
            cursor.execute("SELECT id, username, full_name, email, role, is_active, last_login, created_at FROM users ORDER BY id ASC")
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            cursor.execute("SELECT id, username, full_name, email, role, is_active, created_at FROM users ORDER BY id ASC")
        rows = cursor.fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        cursor.close()


def update_user_role(conn, user_id: int, new_role: str) -> bool:
    """Chỉ Admin mới có quyền đổi vai trò (role) của người dùng."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"UPDATE users SET role = {param_ph} WHERE id = {param_ph}",
            (new_role, user_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def update_user_status(conn, user_id: int, is_active: bool) -> bool:
    """Kích hoạt hoặc khóa tài khoản người dùng."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"UPDATE users SET is_active = {param_ph} WHERE id = {param_ph}",
            (is_active, user_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def delete_user(conn, user_id: int) -> bool:
    """Xóa người dùng (chỉ Admin thực hiện)."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"DELETE FROM users WHERE id = {param_ph}", (user_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


# ============================================================
# === OBJECTIVES (SMART Goals) ===
# ============================================================

def create_objective(conn, campaign_id: int, objective_type: str, metric: str,
                     target_value: float, unit: str, deadline: str,
                     baseline_value: float = None) -> int:
    """Tạo mục tiêu SMART cho chiến dịch."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO objectives
                   (campaign_id, objective_type, metric, target_value, unit, deadline, baseline_value)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   RETURNING id""",
                (campaign_id, objective_type, metric, target_value, unit, deadline, baseline_value)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO objectives
                   (campaign_id, objective_type, metric, target_value, unit, deadline, baseline_value)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (campaign_id, objective_type, metric, target_value, unit, deadline, baseline_value)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def get_objectives(conn, campaign_id: int) -> List[Dict[str, Any]]:
    """Lấy danh sách mục tiêu SMART theo chiến dịch."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"SELECT * FROM objectives WHERE campaign_id = {param_ph} ORDER BY created_at ASC",
            (campaign_id,)
        )
        return [_row_to_dict(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


# ============================================================
# === BUDGET_LINES ===
# ============================================================

def create_budget_line(conn, campaign_id: int, category: str, channel: str,
                       planned_amount: float, note: str = '') -> int:
    """Tạo dòng ngân sách chi tiết cho chiến dịch."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO budget_lines
                   (campaign_id, category, channel, planned_amount, note)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id""",
                (campaign_id, category, channel, planned_amount, note)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO budget_lines
                   (campaign_id, category, channel, planned_amount, note)
                   VALUES (?, ?, ?, ?, ?)""",
                (campaign_id, category, channel, planned_amount, note)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def get_budget_lines(conn, campaign_id: int) -> List[Dict[str, Any]]:
    """Lấy danh sách dòng ngân sách theo chiến dịch."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"SELECT * FROM budget_lines WHERE campaign_id = {param_ph} ORDER BY created_at ASC",
            (campaign_id,)
        )
        return [_row_to_dict(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


# ============================================================
# === COMPLIANCE_CHECKS ===
# ============================================================

def create_compliance_check(conn, post_id: int, score: int, risk_level: str,
                            findings: list, engine_version: str = '1.0') -> int:
    """Lưu kết quả compliance check cho bài viết."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            findings_val = Json(findings) if Json else json.dumps(findings, ensure_ascii=False)
            cursor.execute(
                """INSERT INTO compliance_checks
                   (post_id, score, risk_level, findings, engine_version)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id""",
                (post_id, score, risk_level, findings_val, engine_version)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO compliance_checks
                   (post_id, score, risk_level, findings, engine_version)
                   VALUES (?, ?, ?, ?, ?)""",
                (post_id, score, risk_level, json.dumps(findings, ensure_ascii=False), engine_version)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def get_latest_compliance_check(conn, post_id: int) -> Optional[Dict[str, Any]]:
    """Lấy kết quả compliance check mới nhất của bài viết."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"SELECT * FROM compliance_checks WHERE post_id = {param_ph} ORDER BY created_at DESC LIMIT 1",
            (post_id,)
        )
        row = cursor.fetchone()
        if row:
            d = _row_to_dict(row)
            d["findings"] = _parse_violations(d.get("findings"))
            return d
        return None
    finally:
        cursor.close()


# ============================================================
# === AI_JOBS ===
# ============================================================

def create_ai_job(conn, agent: str, campaign_id: int, input_data: dict,
                  post_id: int = None, requested_by: str = None) -> int:
    """Tạo AI job mới với trạng thái queued."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            input_val = Json(input_data) if Json else json.dumps(input_data, ensure_ascii=False)
            cursor.execute(
                """INSERT INTO ai_jobs
                   (agent, campaign_id, post_id, input, requested_by)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id""",
                (agent, campaign_id, post_id, input_val, requested_by)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO ai_jobs
                   (agent, campaign_id, post_id, input, requested_by)
                   VALUES (?, ?, ?, ?, ?)""",
                (agent, campaign_id, post_id, json.dumps(input_data, ensure_ascii=False), requested_by)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def update_ai_job(conn, job_id: int, status: str, output: dict = None,
                  error: str = None, tokens_in: int = 0, tokens_out: int = 0,
                  cost: float = 0) -> bool:
    """Cập nhật trạng thái và kết quả AI job."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        if is_pg:
            output_val = (Json(output) if Json else json.dumps(output, ensure_ascii=False)) if output is not None else None
            finished_expr = "now()" if status in ("succeeded", "failed", "cancelled") else "NULL"
            started_expr = "now()" if status == "running" else "started_at"
            cursor.execute(
                f"""UPDATE ai_jobs SET
                    status = {param_ph}, output = {param_ph}, error = {param_ph},
                    input_tokens = {param_ph}, output_tokens = {param_ph}, cost_usd = {param_ph},
                    started_at = CASE WHEN status = 'queued' AND {param_ph} = 'running' THEN now() ELSE started_at END,
                    finished_at = CASE WHEN {param_ph} IN ('succeeded','failed','cancelled') THEN now() ELSE finished_at END
                    WHERE id = {param_ph}""",
                (status, output_val, error, tokens_in, tokens_out, cost, status, status, job_id)
            )
        else:
            output_str = json.dumps(output, ensure_ascii=False) if output is not None else None
            cursor.execute(
                f"""UPDATE ai_jobs SET
                    status = {param_ph}, output = {param_ph}, error = {param_ph},
                    input_tokens = {param_ph}, output_tokens = {param_ph}, cost_usd = {param_ph}
                    WHERE id = {param_ph}""",
                (status, output_str, error, tokens_in, tokens_out, cost, job_id)
            )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def get_ai_job(conn, job_id: int) -> Optional[Dict[str, Any]]:
    """Lấy thông tin AI job theo ID."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM ai_jobs WHERE id = {param_ph}", (job_id,))
        row = cursor.fetchone()
        if row:
            d = _row_to_dict(row)
            if isinstance(d.get("input"), str):
                try:
                    d["input"] = json.loads(d["input"])
                except Exception:
                    pass
            if isinstance(d.get("output"), str):
                try:
                    d["output"] = json.loads(d["output"])
                except Exception:
                    pass
            return d
        return None
    finally:
        cursor.close()


def get_all_ai_jobs(conn) -> List[Dict[str, Any]]:
    """Lấy danh sách tất cả AI jobs."""
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM ai_jobs ORDER BY queued_at DESC LIMIT 100")
        rows = cursor.fetchall()
        result = []
        for r in rows:
            d = _row_to_dict(r)
            if isinstance(d.get("input"), str):
                try:
                    d["input"] = json.loads(d["input"])
                except Exception:
                    pass
            if isinstance(d.get("output"), str):
                try:
                    d["output"] = json.loads(d["output"])
                except Exception:
                    pass
            result.append(d)
        return result
    finally:
        cursor.close()


# ============================================================
# === PARTNERS ===
# ============================================================

def create_partner(conn, partner_type: str, name: str, platform: str = None,
                   follower_count: int = 0, contact_email: str = None,
                   fee_per_post: float = None) -> int:
    """Tạo đối tác mới (KOL/KOC/agency)."""
    ptype = (partner_type or "other").lower().strip()
    allowed_types = ('agency', 'kol', 'koc', 'event_organizer', 'media', 'other')
    if ptype not in allowed_types:
        ptype = "other"
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO partners
                   (partner_type, name, platform, follower_count, contact_email, fee_per_post)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   RETURNING id""",
                (ptype, name, platform, follower_count, contact_email, fee_per_post)
            )
            row = cursor.fetchone()
            conn.commit()
            return row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO partners
                   (partner_type, name, platform, follower_count, contact_email, fee_per_post)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (partner_type, name, platform, follower_count, contact_email, fee_per_post)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def get_all_partners(conn) -> List[Dict[str, Any]]:
    """Lấy danh sách tất cả đối tác."""
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM partners ORDER BY created_at DESC")
        return [_row_to_dict(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


# ============================================================
# === PERFORMANCE_METRICS ===
# ============================================================

def upsert_performance_metrics(conn, campaign_id: int, channel: str,
                                metric_date: str, traffic_type: str = 'organic',
                                post_id: int = None, **metrics) -> bool:
    """Lưu hoặc cập nhật số liệu hiệu suất thực tế (hỗ trợ đầy đủ phễu Reach/Impressions/Leads/Conversions/Spend/Revenue + nguồn & mode)."""
    is_pg = _is_pg(conn)
    views = int(metrics.get("views") or 0)
    impressions = int(metrics.get("impressions") or 0)
    reach = int(metrics.get("reach") or 0)
    engagements = int(metrics.get("engagements") or 0)
    clicks = int(metrics.get("clicks") or 0)
    leads = int(metrics.get("leads") or 0)
    conversions = int(metrics.get("conversions") if metrics.get("conversions") is not None else (metrics.get("orders") or 0))
    orders = int(metrics.get("orders") if metrics.get("orders") is not None else conversions)
    revenue = float(metrics.get("revenue") if metrics.get("revenue") is not None else (metrics.get("gmv") or 0.0))
    gmv = float(metrics.get("gmv") if metrics.get("gmv") is not None else revenue)
    spend = float(metrics.get("spend") or 0.0)
    content_type = metrics.get("content_type")
    brand_name = metrics.get("brand_name")
    product_name = metrics.get("product_name")
    data_source = str(metrics.get("data_source") or "manual_input")
    mode = str(metrics.get("mode") or ("simulated" if data_source == "simulated" else "manual"))
    import_batch_id = metrics.get("import_batch_id")

    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO performance_metrics
                   (campaign_id, post_id, channel, metric_date, traffic_type,
                    views, impressions, reach, engagements, clicks, leads,
                    orders, conversions, gmv, revenue, spend,
                    content_type, brand_name, product_name, data_source, mode, import_batch_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (campaign_id, post_id, channel, metric_date, traffic_type,
                 views, impressions, reach, engagements, clicks, leads,
                 orders, conversions, gmv, revenue, spend,
                 content_type, brand_name, product_name, data_source, mode, import_batch_id)
            )
        else:
            cursor.execute(
                """INSERT INTO performance_metrics
                   (campaign_id, post_id, channel, metric_date, traffic_type,
                    views, impressions, reach, engagements, clicks, leads,
                    orders, conversions, gmv, revenue, spend,
                    content_type, brand_name, product_name, data_source, mode, import_batch_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (campaign_id, post_id, channel, metric_date, traffic_type,
                 views, impressions, reach, engagements, clicks, leads,
                 orders, conversions, gmv, revenue, spend,
                 content_type, brand_name, product_name, data_source, mode, import_batch_id)
            )
        conn.commit()
        return True
    finally:
        cursor.close()


def bulk_insert_performance_metrics(conn, rows: List[Dict[str, Any]]) -> int:
    """Nạp hàng loạt số liệu từ CSV có cấu trúc, trả về số dòng đã ghi."""
    inserted = 0
    for r in rows:
        upsert_performance_metrics(
            conn,
            campaign_id=r.get("campaign_id"),
            channel=r.get("channel") or "Unknown",
            metric_date=r.get("metric_date"),
            traffic_type=r.get("traffic_type") or "paid",
            post_id=r.get("post_id"),
            views=r.get("views", 0),
            impressions=r.get("impressions", 0),
            reach=r.get("reach", 0),
            engagements=r.get("engagements", 0),
            clicks=r.get("clicks", 0),
            leads=r.get("leads", 0),
            conversions=r.get("conversions", 0),
            revenue=r.get("revenue", 0.0),
            spend=r.get("spend", 0.0),
            content_type=r.get("content_type"),
            brand_name=r.get("brand_name"),
            product_name=r.get("product_name"),
            data_source=r.get("data_source") or "csv_import",
            mode=r.get("mode") or "csv",
            import_batch_id=r.get("import_batch_id"),
        )
        inserted += 1
    return inserted


def get_campaign_performance(conn, campaign_id: int) -> List[Dict[str, Any]]:
    """Lấy danh sách số liệu hiệu suất của chiến dịch."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"""SELECT * FROM performance_metrics
               WHERE campaign_id = {param_ph}
               ORDER BY metric_date DESC, channel ASC""",
            (campaign_id,)
        )
        return [_row_to_dict(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


# ============================================================
# === PRODUCTS & CLAIMS (Mục 5.3 & Nguyên tắc P3) ===
# ============================================================

def get_all_products(conn) -> List[Dict[str, Any]]:
    """Lấy danh sách tất cả sản phẩm."""
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM products ORDER BY id ASC")
        return [_row_to_dict(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


def get_product_by_id(conn, product_id: int) -> Optional[Dict[str, Any]]:
    """Lấy chi tiết sản phẩm theo ID."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM products WHERE id = {param_ph}", (product_id,))
        r = cursor.fetchone()
        return _row_to_dict(r) if r else None
    finally:
        cursor.close()


def get_claims_by_product(conn, product_id: int) -> List[Dict[str, Any]]:
    """Lấy danh sách claim của một sản phẩm."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM product_claims WHERE product_id = {param_ph} ORDER BY id ASC", (product_id,))
        return [_row_to_dict(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


def create_product_claim(conn, product_id: int, claim_text: str, claim_type: str = 'benefit', valid_until: str = None) -> int:
    """Tạo claim mới cho sản phẩm ở trạng thái draft."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO product_claims (product_id, claim_text, claim_type, status, valid_until, created_at)
                   VALUES (%s, %s, %s, 'draft', %s, NOW()) RETURNING id""",
                (product_id, claim_text, claim_type, valid_until)
            )
            r = cursor.fetchone()
            conn.commit()
            return r["id"] if isinstance(r, dict) else r[0]
        else:
            now = datetime.now().isoformat()
            cursor.execute(
                """INSERT INTO product_claims (product_id, claim_text, claim_type, status, valid_until, created_at)
                   VALUES (?, ?, ?, 'draft', ?, ?)""",
                (product_id, claim_text, claim_type, valid_until, now)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def approve_claim(conn, claim_id: int, approved_by: str = "Legal Reviewer") -> bool:
    """Duyệt claim sản phẩm (chuyển sang approved)."""
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"UPDATE product_claims SET status = 'approved', approved_by = {param_ph}, approved_at = NOW() WHERE id = {param_ph}",
            (approved_by, claim_id)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


# ============================================================
# === IMAGE GENERATION JOBS & MEDIA ASSETS (v3.1) ===
# ============================================================

def create_image_generation_job(
    conn,
    provider: str,
    job_type: str = "product_composite",
    campaign_id: Optional[int] = None,
    post_id: Optional[int] = None,
    owner_id: Optional[str] = None,
    model: Optional[str] = None,
    prompt_sent: Optional[str] = None,
    aspect_ratio: str = "1:1",
    variants_count: int = 1,
    options_json: Optional[str] = None,
    cost_estimate: float = 0.0,
    status: str = "queued",
) -> int:
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO image_generation_jobs
                   (campaign_id, post_id, owner_id, job_type, status, provider, model, prompt_sent,
                    aspect_ratio, variants_count, options_json, cost_estimate, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                   RETURNING id""",
                (campaign_id, post_id, owner_id, job_type, status, provider, model, prompt_sent,
                 aspect_ratio, variants_count, options_json, cost_estimate)
            )
            r = cursor.fetchone()
            conn.commit()
            return r["id"] if isinstance(r, dict) else r[0]
        else:
            now = datetime.now().isoformat()
            cursor.execute(
                """INSERT INTO image_generation_jobs
                   (campaign_id, post_id, owner_id, job_type, status, provider, model, prompt_sent,
                    aspect_ratio, variants_count, options_json, cost_estimate, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (campaign_id, post_id, owner_id, job_type, status, provider, model, prompt_sent,
                 aspect_ratio, variants_count, options_json, cost_estimate, now)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def update_image_generation_job(
    conn,
    job_id: int,
    status: str,
    output_urls: Optional[List[str]] = None,
    error_message: Optional[str] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    prompt_sent: Optional[str] = None,
    cost_estimate: Optional[float] = None,
    duration_ms: Optional[int] = None,
) -> bool:
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    urls_str = json.dumps(output_urls, ensure_ascii=False) if output_urls is not None else None
    try:
        sets = ["status = %s" if is_pg else "status = ?"]
        params: List[Any] = [status]

        if urls_str is not None:
            sets.append("output_urls_json = %s" if is_pg else "output_urls_json = ?")
            params.append(urls_str)
        if error_message is not None:
            sets.append("error_message = %s" if is_pg else "error_message = ?")
            params.append(error_message)
        if provider is not None:
            sets.append("provider = %s" if is_pg else "provider = ?")
            params.append(provider)
        if model is not None:
            sets.append("model = %s" if is_pg else "model = ?")
            params.append(model)
        if prompt_sent is not None:
            sets.append("prompt_sent = %s" if is_pg else "prompt_sent = ?")
            params.append(prompt_sent)
        if cost_estimate is not None:
            sets.append("cost_estimate = %s" if is_pg else "cost_estimate = ?")
            params.append(cost_estimate)
        if duration_ms is not None:
            sets.append("duration_ms = %s" if is_pg else "duration_ms = ?")
            params.append(duration_ms)

        if status in ("succeeded", "failed"):
            if is_pg:
                sets.append("completed_at = NOW()")
            else:
                sets.append("completed_at = ?")
                params.append(datetime.now().isoformat())
        elif status == "cancelled":
            if is_pg:
                sets.append("cancelled_at = NOW()")
            else:
                sets.append("cancelled_at = ?")
                params.append(datetime.now().isoformat())

        ph = "%s" if is_pg else "?"
        params.append(job_id)
        cursor.execute(f"UPDATE image_generation_jobs SET {', '.join(sets)} WHERE id = {ph}", tuple(params))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def get_image_generation_job(conn, job_id: int) -> Optional[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM image_generation_jobs WHERE id = {param_ph}", (job_id,))
        row = cursor.fetchone()
        if not row:
            return None
        res = _row_to_dict(row)
        if res.get("output_urls_json"):
            try:
                res["output_urls"] = json.loads(res["output_urls_json"])
            except Exception:
                res["output_urls"] = []
        else:
            res["output_urls"] = []
        return res
    finally:
        cursor.close()


def list_image_generation_jobs(
    conn,
    campaign_id: Optional[int] = None,
    post_id: Optional[int] = None,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        clauses = []
        params: List[Any] = []
        if campaign_id is not None:
            clauses.append(f"campaign_id = {param_ph}")
            params.append(campaign_id)
        if post_id is not None:
            clauses.append(f"post_id = {param_ph}")
            params.append(post_id)
        where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        safe_limit = max(1, min(int(limit), 200))
        cursor.execute(f"SELECT * FROM image_generation_jobs {where_clause} ORDER BY id DESC LIMIT {safe_limit}", tuple(params))
        rows = []
        for r in cursor.fetchall():
            d = _row_to_dict(r)
            try:
                d["output_urls"] = json.loads(d["output_urls_json"]) if d.get("output_urls_json") else []
            except Exception:
                d["output_urls"] = []
            rows.append(d)
        return rows
    finally:
        cursor.close()


def count_today_image_jobs(conn, owner_id: Optional[str] = None) -> int:
    """Đếm số job sinh ảnh đã chạy trong ngày hôm nay (để kiểm soát hạn mức ngày)."""
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            if owner_id:
                cursor.execute(
                    "SELECT COUNT(*) AS cnt FROM image_generation_jobs WHERE created_at >= CURRENT_DATE AND owner_id = %s",
                    (owner_id,)
                )
            else:
                cursor.execute("SELECT COUNT(*) AS cnt FROM image_generation_jobs WHERE created_at >= CURRENT_DATE")
        else:
            today_prefix = datetime.now().strftime("%Y-%m-%d") + "%"
            if owner_id:
                cursor.execute(
                    "SELECT COUNT(*) AS cnt FROM image_generation_jobs WHERE created_at LIKE ? AND owner_id = ?",
                    (today_prefix, owner_id)
                )
            else:
                cursor.execute("SELECT COUNT(*) AS cnt FROM image_generation_jobs WHERE created_at LIKE ?", (today_prefix,))
        row = cursor.fetchone()
        if not row:
            return 0
        return int(row["cnt"] if isinstance(row, dict) else row[0])
    finally:
        cursor.close()


def cancel_image_generation_job(conn, job_id: int) -> bool:
    """Đánh dấu hủy job sinh ảnh."""
    return update_image_generation_job(conn, job_id, status="cancelled", error_message="Đã hủy theo yêu cầu người dùng")


def create_media_asset(
    conn,
    asset_type: str,
    file_path: str,
    file_url: str,
    file_size_bytes: int = 0,
    mime_type: str = "image/png",
    aspect_ratio: str = "1:1",
    width: int = 1080,
    height: int = 1080,
    ai_generated: bool = False,
    ai_disclosure_label: bool = False,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    prompt: Optional[str] = None,
    owner_id: Optional[str] = None,
    metadata_json: Optional[str] = None,
    campaign_id: Optional[int] = None,
    post_id: Optional[int] = None,
    job_id: Optional[int] = None,
    compliance_status: str = "approved",
) -> int:
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO media_assets
                   (asset_type, file_path, file_url, file_size_bytes, mime_type, aspect_ratio, width, height,
                    ai_generated, ai_disclosure_label, provider, model, prompt, owner_id, metadata_json,
                    campaign_id, post_id, job_id, compliance_status, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                   RETURNING id""",
                (asset_type, file_path, file_url, file_size_bytes, mime_type, aspect_ratio, width, height,
                 ai_generated, ai_disclosure_label, provider, model, prompt, owner_id, metadata_json,
                 campaign_id, post_id, job_id, compliance_status)
            )
            r = cursor.fetchone()
            conn.commit()
            return r["id"] if isinstance(r, dict) else r[0]
        else:
            now = datetime.now().isoformat()
            cursor.execute(
                """INSERT INTO media_assets
                   (asset_type, file_path, file_url, file_size_bytes, mime_type, aspect_ratio, width, height,
                    ai_generated, ai_disclosure_label, provider, model, prompt, owner_id, metadata_json,
                    campaign_id, post_id, job_id, compliance_status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (asset_type, file_path, file_url, file_size_bytes, mime_type, aspect_ratio, width, height,
                 1 if ai_generated else 0, 1 if ai_disclosure_label else 0, provider, model, prompt, owner_id, metadata_json,
                 campaign_id, post_id, job_id, compliance_status, now)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def get_media_assets(
    conn,
    campaign_id: Optional[int] = None,
    post_id: Optional[int] = None,
    asset_type: Optional[str] = None,
    owner_id: Optional[str] = None,
    restricted_to_owner: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    param_ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        clauses = []
        params = []
        if campaign_id is not None:
            clauses.append(f"campaign_id = {param_ph}")
            params.append(campaign_id)
        if post_id is not None:
            clauses.append(f"post_id = {param_ph}")
            params.append(post_id)
        if asset_type:
            clauses.append(f"asset_type = {param_ph}")
            params.append(asset_type)
        if owner_id:
            clauses.append(f"owner_id = {param_ph}")
            params.append(owner_id)
        elif restricted_to_owner:
            clauses.append(f"(owner_id = {param_ph} OR owner_id IS NULL OR owner_id = '')")
            params.append(restricted_to_owner)
        where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        safe_limit = max(1, min(int(limit), 200))
        query = f"SELECT * FROM media_assets {where_clause} ORDER BY id DESC LIMIT {safe_limit}"
        cursor.execute(query, tuple(params))
        return [_row_to_dict(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


# ============================================================
# === VIDEO GENERATION JOBS (v3.1 Phase 2) ===
# ============================================================

def create_video_generation_job(
    conn,
    provider: str = "ffmpeg_2a",
    mode: str = "assembly_2a",
    campaign_id: Optional[int] = None,
    post_id: Optional[int] = None,
    owner_id: Optional[str] = None,
    project_key: Optional[str] = None,
    model: Optional[str] = None,
    aspect_ratio: str = "9:16",
    duration_target_sec: float = 30.0,
    script_json: Optional[str] = None,
    scenes_json: Optional[str] = None,
    options_json: Optional[str] = None,
    ai_generated: bool = False,
    cost_estimate: float = 0.0,
    status: str = "queued",
) -> int:
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO video_generation_jobs
                   (campaign_id, post_id, owner_id, project_key, mode, status, provider, model,
                    aspect_ratio, duration_target_sec, script_json, scenes_json, options_json,
                    ai_generated, cost_estimate, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                   RETURNING id""",
                (campaign_id, post_id, owner_id, project_key, mode, status, provider, model,
                 aspect_ratio, duration_target_sec, script_json, scenes_json, options_json,
                 ai_generated, cost_estimate)
            )
            r = cursor.fetchone()
            conn.commit()
            return r["id"] if isinstance(r, dict) else r[0]
        else:
            now = datetime.now().isoformat()
            cursor.execute(
                """INSERT INTO video_generation_jobs
                   (campaign_id, post_id, owner_id, project_key, mode, status, provider, model,
                    aspect_ratio, duration_target_sec, script_json, scenes_json, options_json,
                    ai_generated, cost_estimate, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (campaign_id, post_id, owner_id, project_key, mode, status, provider, model,
                 aspect_ratio, duration_target_sec, script_json, scenes_json, options_json,
                 1 if ai_generated else 0, cost_estimate, now)
            )
            conn.commit()
            return cursor.lastrowid
    finally:
        cursor.close()


def update_video_generation_job(
    conn,
    job_id: int,
    status: str,
    output_video_url: Optional[str] = None,
    output_video_path: Optional[str] = None,
    output_srt_url: Optional[str] = None,
    output_srt_path: Optional[str] = None,
    audio_status: Optional[str] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    ai_generated: Optional[bool] = None,
    cost_estimate: Optional[float] = None,
    duration_ms: Optional[int] = None,
    scenes_json: Optional[str] = None,
    error_message: Optional[str] = None,
) -> bool:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        sets = [f"status = {ph}"]
        params: List[Any] = [status]

        optional_fields = [
            ("output_video_url", output_video_url),
            ("output_video_path", output_video_path),
            ("output_srt_url", output_srt_url),
            ("output_srt_path", output_srt_path),
            ("audio_status", audio_status),
            ("provider", provider),
            ("model", model),
            ("cost_estimate", cost_estimate),
            ("duration_ms", duration_ms),
            ("scenes_json", scenes_json),
            ("error_message", error_message),
        ]
        for col, val in optional_fields:
            if val is not None:
                sets.append(f"{col} = {ph}")
                params.append(val)
        if ai_generated is not None:
            sets.append(f"ai_generated = {ph}")
            params.append(ai_generated if is_pg else (1 if ai_generated else 0))

        if status in ("succeeded", "failed"):
            if is_pg:
                sets.append("completed_at = NOW()")
            else:
                sets.append("completed_at = ?")
                params.append(datetime.now().isoformat())
        elif status == "cancelled":
            if is_pg:
                sets.append("cancelled_at = NOW()")
            else:
                sets.append("cancelled_at = ?")
                params.append(datetime.now().isoformat())

        params.append(job_id)
        cursor.execute(f"UPDATE video_generation_jobs SET {', '.join(sets)} WHERE id = {ph}", tuple(params))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


def get_video_generation_job(conn, job_id: int) -> Optional[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM video_generation_jobs WHERE id = {ph}", (job_id,))
        row = cursor.fetchone()
        if not row:
            return None
        d = _row_to_dict(row)
        for jcol, outkey in (("scenes_json", "scenes"), ("script_json", "script"), ("options_json", "options")):
            try:
                d[outkey] = json.loads(d[jcol]) if d.get(jcol) else None
            except Exception:
                d[outkey] = None
        return d
    finally:
        cursor.close()


def list_video_generation_jobs(
    conn,
    campaign_id: Optional[int] = None,
    post_id: Optional[int] = None,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        clauses = []
        params: List[Any] = []
        if campaign_id is not None:
            clauses.append(f"campaign_id = {ph}")
            params.append(campaign_id)
        if post_id is not None:
            clauses.append(f"post_id = {ph}")
            params.append(post_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        safe_limit = max(1, min(int(limit), 200))
        cursor.execute(f"SELECT * FROM video_generation_jobs {where} ORDER BY id DESC LIMIT {safe_limit}", tuple(params))
        out = []
        for r in cursor.fetchall():
            d = _row_to_dict(r)
            try:
                d["scenes"] = json.loads(d["scenes_json"]) if d.get("scenes_json") else []
            except Exception:
                d["scenes"] = []
            out.append(d)
        return out
    finally:
        cursor.close()


def count_today_video_jobs(conn, owner_id: Optional[str] = None) -> int:
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    try:
        if is_pg:
            if owner_id:
                cursor.execute(
                    "SELECT COUNT(*) AS cnt FROM video_generation_jobs WHERE created_at >= CURRENT_DATE AND owner_id = %s",
                    (owner_id,),
                )
            else:
                cursor.execute("SELECT COUNT(*) AS cnt FROM video_generation_jobs WHERE created_at >= CURRENT_DATE")
        else:
            today_prefix = datetime.now().strftime("%Y-%m-%d") + "%"
            if owner_id:
                cursor.execute(
                    "SELECT COUNT(*) AS cnt FROM video_generation_jobs WHERE created_at LIKE ? AND owner_id = ?",
                    (today_prefix, owner_id),
                )
            else:
                cursor.execute("SELECT COUNT(*) AS cnt FROM video_generation_jobs WHERE created_at LIKE ?", (today_prefix,))
        row = cursor.fetchone()
        return int(row["cnt"] if isinstance(row, dict) else row[0]) if row else 0
    finally:
        cursor.close()


def cancel_video_generation_job(conn, job_id: int) -> bool:
    return update_video_generation_job(conn, job_id, status="cancelled", error_message="Đã hủy theo yêu cầu người dùng")


# ============================================================
# === PHASE 3: MARKET RESEARCH REPORTS (v3.1) ===
# ============================================================

def _parse_market_report_row(row) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    d = _row_to_dict(row)
    for jcol, outkey in (
        ("input_payload_json", "input_payload"),
        ("report_json", "report"),
        ("sources_json", "sources"),
        ("missing_data_json", "missing_data"),
    ):
        try:
            d[outkey] = json.loads(d[jcol]) if d.get(jcol) else None
        except Exception:
            d[outkey] = None
    d["web_search_used"] = bool(d.get("web_search_used"))
    if d.get("created_at") is not None:
        d["created_at"] = str(d["created_at"])
    if d.get("updated_at") is not None:
        d["updated_at"] = str(d["updated_at"])
    return d


def create_or_update_market_report(
    conn,
    title: str,
    input_payload: Dict[str, Any],
    report: Optional[Dict[str, Any]] = None,
    sources: Optional[List[Dict[str, Any]]] = None,
    missing_data: Optional[List[str]] = None,
    status: str = "draft",
    campaign_id: Optional[int] = None,
    owner_id: Optional[str] = None,
    business_name: Optional[str] = None,
    industry: Optional[str] = None,
    product_name: Optional[str] = None,
    web_search_used: bool = False,
    report_id: Optional[int] = None,
) -> int:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    inp_str = json.dumps(input_payload or {}, ensure_ascii=False)
    rep_str = json.dumps(report, ensure_ascii=False) if report is not None else None
    src_str = json.dumps(sources or [], ensure_ascii=False)
    miss_str = json.dumps(missing_data or [], ensure_ascii=False)
    ws_val = bool(web_search_used) if is_pg else (1 if web_search_used else 0)
    now_iso = datetime.now().isoformat()

    try:
        if report_id:
            if is_pg:
                cursor.execute(
                    """UPDATE market_research_reports
                       SET campaign_id=%s, owner_id=%s, status=%s, title=%s,
                           business_name=%s, industry=%s, product_name=%s,
                           input_payload_json=%s, report_json=%s, sources_json=%s,
                           missing_data_json=%s, web_search_used=%s, updated_at=NOW()
                       WHERE id=%s""",
                    (
                        campaign_id, owner_id, status, title,
                        business_name, industry, product_name,
                        inp_str, rep_str, src_str, miss_str, ws_val, report_id,
                    ),
                )
            else:
                cursor.execute(
                    """UPDATE market_research_reports
                       SET campaign_id=?, owner_id=?, status=?, title=?,
                           business_name=?, industry=?, product_name=?,
                           input_payload_json=?, report_json=?, sources_json=?,
                           missing_data_json=?, web_search_used=?, updated_at=?
                       WHERE id=?""",
                    (
                        campaign_id, owner_id, status, title,
                        business_name, industry, product_name,
                        inp_str, rep_str, src_str, miss_str, ws_val, now_iso, report_id,
                    ),
                )
            if cursor.rowcount > 0:
                conn.commit()
                return int(report_id)

        if is_pg:
            cursor.execute(
                """INSERT INTO market_research_reports
                   (campaign_id, owner_id, status, title, business_name, industry, product_name,
                    input_payload_json, report_json, sources_json, missing_data_json, web_search_used)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   RETURNING id""",
                (
                    campaign_id, owner_id, status, title, business_name, industry, product_name,
                    inp_str, rep_str, src_str, miss_str, ws_val,
                ),
            )
            row = cursor.fetchone()
            new_id = int(row["id"] if isinstance(row, dict) else row[0])
        else:
            cursor.execute(
                """INSERT INTO market_research_reports
                   (campaign_id, owner_id, status, title, business_name, industry, product_name,
                    input_payload_json, report_json, sources_json, missing_data_json, web_search_used,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    campaign_id, owner_id, status, title, business_name, industry, product_name,
                    inp_str, rep_str, src_str, miss_str, ws_val, now_iso, now_iso,
                ),
            )
            new_id = int(cursor.lastrowid)
        conn.commit()
        return new_id
    finally:
        cursor.close()


def get_market_report(conn, report_id: int) -> Optional[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM market_research_reports WHERE id = {ph}", (report_id,))
        return _parse_market_report_row(cursor.fetchone())
    finally:
        cursor.close()


def list_market_reports(
    conn,
    campaign_id: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        clauses, params = [], []
        if campaign_id is not None:
            clauses.append(f"campaign_id = {ph}")
            params.append(campaign_id)
        if status:
            clauses.append(f"status = {ph}")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        safe_limit = max(1, min(int(limit), 100))
        cursor.execute(
            f"SELECT * FROM market_research_reports {where} ORDER BY id DESC LIMIT {safe_limit}",
            tuple(params),
        )
        return [_parse_market_report_row(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


def delete_market_report(conn, report_id: int) -> bool:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"DELETE FROM market_research_reports WHERE id = {ph}", (report_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()


# ============================================================
# === PHASE 3: CAMPAIGN STRATEGIES (v3.1) ===
# ============================================================

def _parse_campaign_strategy_row(row) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    d = _row_to_dict(row)
    for jcol, outkey in (
        ("builder_payload_json", "builder_payload"),
        ("ai_plan_json", "ai_plan"),
        ("confirmed_plan_json", "confirmed_plan"),
    ):
        try:
            d[outkey] = json.loads(d[jcol]) if d.get(jcol) else None
        except Exception:
            d[outkey] = None
    for tcol in ("confirmed_at", "created_at", "updated_at"):
        if d.get(tcol) is not None:
            d[tcol] = str(d[tcol])
    return d


def save_campaign_strategy(
    conn,
    campaign_id: int,
    builder_payload: Dict[str, Any],
    market_report_id: Optional[int] = None,
    owner_id: Optional[str] = None,
    status: str = "draft",
    ai_plan: Optional[Dict[str, Any]] = None,
    confirmed_plan: Optional[Dict[str, Any]] = None,
    confirmed_by: Optional[str] = None,
    strategy_id: Optional[int] = None,
) -> int:
    is_pg = _is_pg(conn)
    cursor = conn.cursor()
    bp_str = json.dumps(builder_payload or {}, ensure_ascii=False)
    ai_str = json.dumps(ai_plan, ensure_ascii=False) if ai_plan is not None else None
    cf_str = json.dumps(confirmed_plan, ensure_ascii=False) if confirmed_plan is not None else None
    now_iso = datetime.now().isoformat()

    try:
        # Tự tìm strategy hiện có của campaign nếu không truyền strategy_id
        existing_id = strategy_id
        if not existing_id and campaign_id:
            ph = "%s" if is_pg else "?"
            cursor.execute(
                f"SELECT id, ai_plan_json, confirmed_plan_json FROM campaign_strategies WHERE campaign_id = {ph} ORDER BY id DESC LIMIT 1",
                (campaign_id,),
            )
            ex_row = cursor.fetchone()
            if ex_row:
                ex_d = _row_to_dict(ex_row)
                existing_id = ex_d.get("id")
                if ai_str is None:
                    ai_str = ex_d.get("ai_plan_json")
                if cf_str is None:
                    cf_str = ex_d.get("confirmed_plan_json")

        if existing_id:
            if is_pg:
                if status == "confirmed":
                    cursor.execute(
                        """UPDATE campaign_strategies
                           SET market_report_id=%s, owner_id=%s, status=%s, builder_payload_json=%s,
                               ai_plan_json=%s, confirmed_plan_json=%s, confirmed_by=%s,
                               confirmed_at=NOW(), updated_at=NOW()
                           WHERE id=%s""",
                        (market_report_id, owner_id, status, bp_str, ai_str, cf_str, confirmed_by, existing_id),
                    )
                else:
                    cursor.execute(
                        """UPDATE campaign_strategies
                           SET market_report_id=%s, owner_id=%s, status=%s, builder_payload_json=%s,
                               ai_plan_json=%s, confirmed_plan_json=%s, updated_at=NOW()
                           WHERE id=%s""",
                        (market_report_id, owner_id, status, bp_str, ai_str, cf_str, existing_id),
                    )
            else:
                if status == "confirmed":
                    cursor.execute(
                        """UPDATE campaign_strategies
                           SET market_report_id=?, owner_id=?, status=?, builder_payload_json=?,
                               ai_plan_json=?, confirmed_plan_json=?, confirmed_by=?,
                               confirmed_at=?, updated_at=?
                           WHERE id=?""",
                        (market_report_id, owner_id, status, bp_str, ai_str, cf_str, confirmed_by, now_iso, now_iso, existing_id),
                    )
                else:
                    cursor.execute(
                        """UPDATE campaign_strategies
                           SET market_report_id=?, owner_id=?, status=?, builder_payload_json=?,
                               ai_plan_json=?, confirmed_plan_json=?, updated_at=?
                           WHERE id=?""",
                        (market_report_id, owner_id, status, bp_str, ai_str, cf_str, now_iso, existing_id),
                    )
            conn.commit()
            return int(existing_id)

        if is_pg:
            cursor.execute(
                """INSERT INTO campaign_strategies
                   (campaign_id, market_report_id, owner_id, status, builder_payload_json,
                    ai_plan_json, confirmed_plan_json, confirmed_by, confirmed_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CASE WHEN %s = 'confirmed' THEN NOW() ELSE NULL END)
                   RETURNING id""",
                (campaign_id, market_report_id, owner_id, status, bp_str, ai_str, cf_str, confirmed_by, status),
            )
            row = cursor.fetchone()
            new_id = int(row["id"] if isinstance(row, dict) else row[0])
        else:
            cf_at = now_iso if status == "confirmed" else None
            cursor.execute(
                """INSERT INTO campaign_strategies
                   (campaign_id, market_report_id, owner_id, status, builder_payload_json,
                    ai_plan_json, confirmed_plan_json, confirmed_by, confirmed_at, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (campaign_id, market_report_id, owner_id, status, bp_str, ai_str, cf_str, confirmed_by, cf_at, now_iso, now_iso),
            )
            new_id = int(cursor.lastrowid)
        conn.commit()
        return new_id
    finally:
        cursor.close()


def get_campaign_strategy_by_campaign(conn, campaign_id: int) -> Optional[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"SELECT * FROM campaign_strategies WHERE campaign_id = {ph} ORDER BY id DESC LIMIT 1",
            (campaign_id,),
        )
        return _parse_campaign_strategy_row(cursor.fetchone())
    finally:
        cursor.close()


def list_campaign_strategies(conn, limit: int = 30) -> List[Dict[str, Any]]:
    cursor = conn.cursor()
    try:
        safe_limit = max(1, min(int(limit), 100))
        cursor.execute(f"SELECT * FROM campaign_strategies ORDER BY id DESC LIMIT {safe_limit}")
        return [_parse_campaign_strategy_row(r) for r in cursor.fetchall()]
    finally:
        cursor.close()


# ============================================================
# === PHASE 3C: BRAND MEMORY MANAGEMENT (SEARCH & DELETE) ===
# ============================================================

def search_brand_memory_records(
    conn,
    brand_id: str = "default",
    q: Optional[str] = None,
    memory_type: Optional[str] = None,
    channel: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        clauses = [f"(brand_id = {ph} OR brand_id = 'default')"]
        params: List[Any] = [brand_id]
        if memory_type and memory_type != "all":
            clauses.append(f"memory_type = {ph}")
            params.append(memory_type)
        if channel and channel != "all":
            clauses.append(f"LOWER(COALESCE(channel, '')) = LOWER({ph})")
            params.append(channel)
        if q and q.strip():
            like_val = f"%{q.strip().lower()}%"
            clauses.append(
                f"(LOWER(COALESCE(improved_text, '')) LIKE {ph} "
                f"OR LOWER(COALESCE(original_text, '')) LIKE {ph} "
                f"OR LOWER(COALESCE(feedback_note, '')) LIKE {ph})"
            )
            params.extend([like_val, like_val, like_val])
        safe_limit = max(1, min(int(limit), 200))
        sql = (
            "SELECT id, brand_id, memory_type, channel, original_text, improved_text, "
            "feedback_note, performance_score, created_at "
            f"FROM brand_memory_embeddings WHERE {' AND '.join(clauses)} "
            f"ORDER BY id DESC LIMIT {safe_limit}"
        )
        cursor.execute(sql, tuple(params))
        results = []
        for r in cursor.fetchall():
            if isinstance(r, dict):
                item = dict(r)
                item["created_at"] = str(item.get("created_at") or "")
                results.append(item)
            else:
                results.append({
                    "id": r[0], "brand_id": r[1], "memory_type": r[2], "channel": r[3],
                    "original_text": r[4], "improved_text": r[5], "feedback_note": r[6],
                    "performance_score": r[7], "created_at": str(r[8]),
                })
        return results
    finally:
        cursor.close()


def delete_brand_memory_record(conn, memory_id: int) -> bool:
    is_pg = _is_pg(conn)
    ph = "%s" if is_pg else "?"
    cursor = conn.cursor()
    try:
        cursor.execute(f"DELETE FROM brand_memory_embeddings WHERE id = {ph}", (memory_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        cursor.close()



