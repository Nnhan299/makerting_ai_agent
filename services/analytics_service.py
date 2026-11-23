"""
AuraAI v3.1 — Phase 4: Real Analytics & Performance Control Engine.
Nguyên tắc cốt lõi:
1. 100% số liệu từ CSDL thật (`campaigns`, `campaign_posts`, `performance_metrics`, `published_posts_metrics`).
2. TUYỆT ĐỐI loại bỏ dữ liệu `mode='simulated'` khỏi mọi phép tính tổng hợp KPI thật;
   tách riêng khối `simulated_summary` gắn nhãn rõ `"Mô phỏng"` để không làm sai tổng.
3. DB trống hoặc thiếu dữ liệu đầu vào (vd thiếu spend hoặc revenue cho ROAS, hoặc mẫu số = 0)
   → trả `value: None, formatted: "Chưa có dữ liệu", available: False` — KHÔNG BAO GIỜ bịa 0 hoặc ước đoán.
4. Tính đầy đủ: 16 KPI, 7 bộ lọc, so sánh chiến dịch/nền tảng/nội dung, bài tốt nhất/kém nhất,
   xu hướng theo thời gian, hiệu quả ngân sách, phát hiện bất thường, nhập/xuất CSV có cấu trúc,
   và AI Performance Insights nêu rõ dựa trên số liệu nào & cỡ mẫu bao nhiêu.
"""

import csv
import io
import json
import logging
import os
import re
import time
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from database.connection import get_db_type

logger = logging.getLogger("AnalyticsService")

SIMULATED_PREFIXES = ("fb_post_", "fb_reel_", "yt_short_", "auto_sync_")


def _is_pg(conn) -> bool:
    return get_db_type(conn) == "postgres"


def _to_float(val: Any) -> float:
    if val is None or val == "":
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def _to_int(val: Any) -> int:
    if val is None or val == "":
        return 0
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return 0


def _parse_budget_amount(budget_val: Any, total_budget_col: Any = None) -> Optional[float]:
    """Trích xuất số ngân sách từ cột numeric hoặc chuỗi kiểu '$15,000 USD' / '120,000,000 VND'."""
    if total_budget_col not in (None, "", 0, "0"):
        v = _to_float(total_budget_col)
        if v > 0:
            return v
    if isinstance(budget_val, (int, float)) and budget_val > 0:
        return float(budget_val)
    if not budget_val:
        return None
    s = str(budget_val).replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    if not m:
        return None
    val = float(m.group(1))
    return val if val > 0 else None


def _normalize_platform(name: str) -> str:
    low = (name or "").strip().lower()
    if not low:
        return "Khác"
    if "facebook" in low or low in ("fb", "fb_page", "facebook_page", "facebook_reels"):
        return "Facebook"
    if "tiktok" in low:
        return "TikTok"
    if "youtube" in low or "yt" in low:
        return "YouTube"
    if "instagram" in low or low == "ig":
        return "Instagram"
    if "web" in low or "seo" in low:
        return "Website/SEO"
    if "email" in low:
        return "Email"
    return name.strip()


def _infer_published_mode(row: Dict[str, Any]) -> str:
    mode = (row.get("mode") or "").strip().lower()
    if mode in ("live", "manual", "csv", "api", "real"):
        return mode
    if mode == "simulated":
        return "simulated"
    ext_id = str(row.get("external_post_id") or "")
    if ext_id.startswith(SIMULATED_PREFIXES) or not ext_id:
        return "simulated"
    return "live"


def _row_dicts(cursor) -> List[Dict[str, Any]]:
    rows = cursor.fetchall()
    if not rows:
        return []
    if isinstance(rows[0], dict):
        return [dict(r) for r in rows]
    cols = [desc[0] for desc in (cursor.description or [])]
    if cols:
        return [dict(zip(cols, r)) for r in rows]
    return [dict(r) for r in rows]


def _kpi_obj(
    key: str,
    label: str,
    value: Optional[float],
    unit: str = "",
    reason: str = "",
    basis: str = "",
) -> Dict[str, Any]:
    if value is None:
        return {
            "key": key,
            "label": label,
            "value": None,
            "available": False,
            "formatted": "Chưa có dữ liệu",
            "unit": unit,
            "reason": reason or "Thiếu dữ liệu đầu vào",
            "basis": basis,
        }
    if unit == "%":
        fmt = f"{value:.2f}%"
    elif unit == "x":
        fmt = f"{value:.2f}x"
    elif unit in ("đ", "VND"):
        fmt = f"{value:,.0f} đ"
    else:
        fmt = f"{int(round(value)):,}" if abs(value - round(value)) < 1e-6 else f"{value:,.2f}"
    return {
        "key": key,
        "label": label,
        "value": value,
        "available": True,
        "formatted": fmt,
        "unit": unit,
        "reason": "",
        "basis": basis,
    }


def _safe_div(num: Optional[float], den: Optional[float], multiplier: float = 1.0, decimals: int = 2) -> Optional[float]:
    if num is None or den is None or den <= 0:
        return None
    return round((num / den) * multiplier, decimals)


def _match_filters(
    date_str: str,
    campaign_id: Any,
    brand: str,
    product: str,
    platform: str,
    content_type: str,
    post_status: str,
    filters: Dict[str, Any],
) -> bool:
    df = (filters.get("date_from") or "").strip()[:10]
    dt = (filters.get("date_to") or "").strip()[:10]
    d10 = str(date_str or "").strip()[:10]
    if df and (not d10 or d10 < df):
        return False
    if dt and (not d10 or d10 > dt):
        return False

    f_cid = filters.get("campaign_id")
    if f_cid not in (None, "", "all", 0, "0"):
        try:
            if int(campaign_id or -1) != int(f_cid):
                return False
        except (TypeError, ValueError):
            pass

    f_brand = (filters.get("brand") or "").strip().lower()
    if f_brand and f_brand != "all" and f_brand not in (brand or "").lower():
        return False

    f_prod = (filters.get("product") or "").strip().lower()
    if f_prod and f_prod != "all" and f_prod not in (product or "").lower():
        return False

    f_plat = (filters.get("platform") or "").strip().lower()
    if f_plat and f_plat != "all":
        norm_p = _normalize_platform(platform).lower()
        if f_plat not in (platform or "").lower() and f_plat != norm_p:
            return False

    f_ctype = (filters.get("content_type") or "").strip().lower()
    if f_ctype and f_ctype != "all":
        if f_ctype != (content_type or "").strip().lower():
            return False

    f_status = (filters.get("post_status") or "").strip().lower()
    if f_status and f_status != "all":
        if f_status != (post_status or "").strip().lower():
            return False

    return True


def _load_strategy_brands(conn) -> Dict[int, str]:
    """Đọc brand_name đã nhập ở Campaign Builder 9 bước (nếu có) theo campaign_id."""
    out: Dict[int, str] = {}
    cur = conn.cursor()
    try:
        cur.execute("SELECT campaign_id, builder_payload_json FROM campaign_strategies ORDER BY id DESC")
        for r in _row_dicts(cur):
            cid = r.get("campaign_id")
            if cid and cid not in out and r.get("builder_payload_json"):
                try:
                    bp = json.loads(r["builder_payload_json"])
                    bn = ((bp.get("basic") or {}).get("brand_name") or "").strip()
                    if bn:
                        out[int(cid)] = bn
                except Exception:
                    pass
    except Exception:
        if _is_pg(conn):
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        cur.close()
    return out


def compute_analytics_dashboard(conn, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Tổng hợp toàn bộ số liệu Dashboard Phase 4 trực tiếp từ CSDL.
    Cam kết:
    - DB trống -> mọi KPI trả về `None` / `"Chưa có dữ liệu"`.
    - `mode == 'simulated'` KHÔNG BAO GIỜ được cộng vào KPI thật; tách riêng sang `simulated_summary`.
    """
    filters = dict(filters or {})
    cur = conn.cursor()
    try:
        # 1. Nạp campaigns & campaign_posts
        cur.execute("SELECT * FROM campaigns ORDER BY id DESC")
        campaigns = _row_dicts(cur)
        camp_by_id = {int(c["id"]): c for c in campaigns if c.get("id") is not None}

        is_pg = _is_pg(conn)
        del_cond = "(is_deleted IS FALSE OR is_deleted IS NULL)" if is_pg else "(is_deleted = 0 OR is_deleted IS NULL)"
        try:
            cur.execute(f"SELECT * FROM campaign_posts WHERE {del_cond} ORDER BY id DESC")
        except Exception:
            if is_pg:
                try:
                    conn.rollback()
                except Exception:
                    pass
            cur.execute("SELECT * FROM campaign_posts ORDER BY id DESC")
        posts = _row_dicts(cur)
        post_by_id = {int(p["id"]): p for p in posts if p.get("id") is not None}

        brand_map = _load_strategy_brands(conn)

        def _camp_brand(c: Dict[str, Any]) -> str:
            if not c:
                return ""
            cid = c.get("id")
            if cid and int(cid) in brand_map:
                return brand_map[int(cid)]
            # Lấy từ đầu tên hoặc product_name nếu có thương hiệu (không gán cứng tên nào)
            name = (c.get("name") or "").strip()
            return name.split("20")[0].strip() if name else ""

        # 2. Nạp performance_metrics & published_posts_metrics
        try:
            cur.execute("SELECT * FROM performance_metrics ORDER BY metric_date ASC, id ASC")
            pm_rows = _row_dicts(cur)
        except Exception:
            if is_pg:
                try:
                    conn.rollback()
                except Exception:
                    pass
            pm_rows = []

        try:
            cur.execute(
                """SELECT m.*, p.title AS post_title, p.channel AS post_channel, p.campaign_id AS post_campaign_id,
                          p.status AS post_status, p.format AS post_format, p.post_kind AS post_kind
                   FROM published_posts_metrics m
                   LEFT JOIN campaign_posts p ON m.post_id = p.id
                   ORDER BY m.id DESC"""
            )
            ppm_rows = _row_dicts(cur)
        except Exception:
            if is_pg:
                try:
                    conn.rollback()
                except Exception:
                    pass
            cur.execute("SELECT * FROM published_posts_metrics ORDER BY id DESC")
            ppm_rows = _row_dicts(cur)
    finally:
        cur.close()

    # Tùy chọn filter động sinh từ dữ liệu thật trong DB
    filter_options = {
        "campaigns": [{"id": c["id"], "name": c.get("name", f"#{c['id']}")} for c in campaigns],
        "brands": sorted({b for b in ([_camp_brand(c) for c in campaigns] + [r.get("brand_name") or "" for r in pm_rows]) if b}),
        "products": sorted({p for p in ([c.get("product_name") or "" for c in campaigns] + [r.get("product_name") or "" for r in pm_rows]) if p}),
        "platforms": sorted({
            _normalize_platform(ch)
            for ch in ([r.get("channel") or "" for r in pm_rows] + [r.get("platform") or "" for r in ppm_rows] + [p.get("channel") or "" for p in posts])
            if ch
        }),
        "content_types": sorted({
            ct for ct in (
                [r.get("content_type") or "" for r in pm_rows]
                + [p.get("format") or "" for p in posts]
                + [p.get("post_kind") or "" for p in posts]
                + [r.get("traffic_type") or "" for r in pm_rows]
            )
            if ct
        }),
        "post_statuses": sorted({p.get("status") or "" for p in posts if p.get("status")}),
    }

    # Lọc campaigns theo bộ lọc phù hợp (campaign_id, brand, product)
    filtered_campaigns = []
    for c in campaigns:
        c_brand = _camp_brand(c)
        c_prod = c.get("product_name") or ""
        if filters.get("campaign_id") not in (None, "", "all", 0, "0"):
            try:
                if int(c["id"]) != int(filters["campaign_id"]):
                    continue
            except (TypeError, ValueError):
                pass
        if (filters.get("brand") or "").strip().lower() not in ("", "all"):
            if filters["brand"].strip().lower() not in c_brand.lower():
                continue
        if (filters.get("product") or "").strip().lower() not in ("", "all"):
            if filters["product"].strip().lower() not in c_prod.lower():
                continue
        filtered_campaigns.append(c)

    # Lọc posts theo các tiêu chí
    filtered_posts = []
    for p in posts:
        cid = p.get("campaign_id")
        camp = camp_by_id.get(int(cid)) if cid else None
        p_brand = _camp_brand(camp) if camp else ""
        p_prod = (camp.get("product_name") or "") if camp else ""
        p_ctype = (p.get("format") or p.get("post_kind") or "").strip()
        p_date = str(p.get("scheduled_date") or p.get("created_at") or "")[:10]
        if _match_filters(
            date_str=p_date,
            campaign_id=cid,
            brand=p_brand,
            product=p_prod,
            platform=p.get("channel") or "",
            content_type=p_ctype,
            post_status=p.get("status") or "",
            filters=filters,
        ):
            filtered_posts.append(p)

    # Tách bạch dữ liệu THẬT vs MÔ PHỎNG (simulated)
    real_pm_rows: List[Dict[str, Any]] = []
    simulated_pm_rows: List[Dict[str, Any]] = []
    for r in pm_rows:
        cid = r.get("campaign_id")
        camp = camp_by_id.get(int(cid)) if cid else None
        pid = r.get("post_id")
        post = post_by_id.get(int(pid)) if pid else None
        brand = (r.get("brand_name") or (_camp_brand(camp) if camp else "")).strip()
        product = (r.get("product_name") or (camp.get("product_name") if camp else "") or "").strip()
        ctype = (r.get("content_type") or (post.get("format") if post else None) or r.get("traffic_type") or "").strip()
        pstatus = (post.get("status") if post else "") or ""

        if not _match_filters(
            date_str=str(r.get("metric_date") or ""),
            campaign_id=cid,
            brand=brand,
            product=product,
            platform=r.get("channel") or "",
            content_type=ctype,
            post_status=pstatus,
            filters=filters,
        ):
            continue

        enriched = dict(r)
        enriched["_brand"] = brand
        enriched["_product"] = product
        enriched["_platform"] = _normalize_platform(r.get("channel") or "")
        enriched["_content_type"] = ctype or "Chưa phân loại"
        enriched["_campaign_name"] = (camp.get("name") if camp else f"Chiến dịch #{cid}") if cid else "Không gắn chiến dịch"
        enriched["_conv"] = _to_int(r.get("conversions") if r.get("conversions") not in (None, 0) else r.get("orders"))
        enriched["_rev"] = _to_float(r.get("revenue") if r.get("revenue") not in (None, 0, "0") else r.get("gmv"))
        enriched["_impr"] = _to_int(r.get("impressions"))
        enriched["_leads"] = _to_int(r.get("leads"))
        enriched["_spend"] = _to_float(r.get("spend"))
        enriched["_reach"] = _to_int(r.get("reach"))
        enriched["_views"] = _to_int(r.get("views"))
        enriched["_eng"] = _to_int(r.get("engagements"))
        enriched["_clicks"] = _to_int(r.get("clicks"))
        mode = (r.get("mode") or "manual").strip().lower()
        enriched["_mode"] = mode
        if mode == "simulated":
            simulated_pm_rows.append(enriched)
        else:
            real_pm_rows.append(enriched)

    real_ppm_rows: List[Dict[str, Any]] = []
    simulated_ppm_rows: List[Dict[str, Any]] = []
    for r in ppm_rows:
        mode = _infer_published_mode(r)
        pid = r.get("post_id")
        post = post_by_id.get(int(pid)) if pid else None
        cid = r.get("post_campaign_id") or (post.get("campaign_id") if post else None)
        camp = camp_by_id.get(int(cid)) if cid else None
        brand = _camp_brand(camp) if camp else ""
        product = (camp.get("product_name") if camp else "") or ""
        ctype = ((post.get("format") or post.get("post_kind")) if post else "") or ""
        pstatus = r.get("post_status") or (post.get("status") if post else "") or r.get("status") or ""
        pub_dt = str(r.get("last_synced_at") or r.get("published_at") or "")[:10]

        if not _match_filters(
            date_str=pub_dt,
            campaign_id=cid,
            brand=brand,
            product=product,
            platform=r.get("platform") or "",
            content_type=ctype,
            post_status=pstatus,
            filters=filters,
        ):
            continue

        item = dict(r)
        item["mode"] = mode
        item["_platform"] = _normalize_platform(r.get("platform") or "")
        item["_campaign_id"] = cid
        item["_campaign_name"] = (camp.get("name") if camp else f"Chiến dịch #{cid}") if cid else "Không rõ"
        item["_engagements"] = _to_int(r.get("likes")) + _to_int(r.get("comments")) + _to_int(r.get("shares"))
        item["_views"] = _to_int(r.get("views"))
        if mode == "simulated":
            simulated_ppm_rows.append(item)
        else:
            real_ppm_rows.append(item)

    # Kiểm tra trạng thái DB trống / có dữ liệu thật hay không
    db_is_completely_empty = (len(campaigns) == 0 and len(posts) == 0 and len(real_pm_rows) == 0 and len(real_ppm_rows) == 0)
    has_real_metrics = (len(real_pm_rows) + len(real_ppm_rows)) > 0

    # Tính các tổng số THẬT (chính xác theo SQL)
    pm_reach = sum(r["_reach"] for r in real_pm_rows)
    pm_impressions = sum(r["_impr"] for r in real_pm_rows)
    pm_views = sum(r["_views"] for r in real_pm_rows)
    pm_eng = sum(r["_eng"] for r in real_pm_rows)
    pm_clicks = sum(r["_clicks"] for r in real_pm_rows)
    pm_leads = sum(r["_leads"] for r in real_pm_rows)
    pm_conv = sum(r["_conv"] for r in real_pm_rows)
    pm_spend = sum(r["_spend"] for r in real_pm_rows)
    pm_rev = sum(r["_rev"] for r in real_pm_rows)

    ppm_views = sum(r["_views"] for r in real_ppm_rows)
    ppm_eng = sum(r["_engagements"] for r in real_ppm_rows)

    # Chỉ báo cáo số liệu khi thực sự có dòng dữ liệu thật
    reach_val = pm_reach if (len(real_pm_rows) > 0 and (pm_reach > 0 or any(r.get("reach") not in (None, "") for r in real_pm_rows))) else None
    impr_val = pm_impressions if pm_impressions > 0 else (ppm_views if ppm_views > 0 else (pm_views if pm_views > 0 and any(r.get("impressions") not in (None, "") for r in real_pm_rows) else None))
    # Thực tế: phân biệt rõ Impressions từ cột impressions (hoặc views nếu từ platform_api live); nếu chỉ nhập spend/revenue thì impressions = None!
    if pm_impressions > 0:
        impr_val = pm_impressions
    elif ppm_views > 0:
        impr_val = ppm_views
    else:
        impr_val = None

    eng_total = pm_eng + ppm_eng if has_real_metrics and (pm_eng + ppm_eng > 0 or len(real_pm_rows) > 0) else None
    clicks_val = pm_clicks if (len(real_pm_rows) > 0 and (pm_clicks > 0 or pm_impressions > 0)) else None
    leads_val = pm_leads if (len(real_pm_rows) > 0 and pm_leads > 0) else None
    conv_val = pm_conv if len(real_pm_rows) > 0 else None

    has_spend_data = any(r.get("spend") is not None and _to_float(r.get("spend")) > 0 for r in real_pm_rows)
    has_rev_data = any((r.get("revenue") not in (None, 0, "0")) or (r.get("gmv") not in (None, 0, "0")) for r in real_pm_rows)

    spend_val = round(pm_spend, 2) if (len(real_pm_rows) > 0 and (has_spend_data or pm_rev > 0)) else None
    rev_val = round(pm_rev, 2) if (len(real_pm_rows) > 0 and has_rev_data) else None

    # Chỉ tính tỷ lệ khi đủ đầu vào & mẫu số > 0
    er_den = impr_val if (impr_val and impr_val > 0) else (reach_val if (reach_val and reach_val > 0) else None)
    er_val = _safe_div(eng_total, er_den, 100.0, 2)
    ctr_val = _safe_div(clicks_val, impr_val, 100.0, 2) if impr_val and impr_val > 0 else None
    cvr_val = _safe_div(conv_val, clicks_val, 100.0, 2) if clicks_val and clicks_val > 0 else None
    cpa_val = _safe_div(spend_val, conv_val, 1.0, 0) if (spend_val and spend_val > 0 and conv_val and conv_val > 0) else None
    roas_val = _safe_div(rev_val, spend_val, 1.0, 2) if (spend_val and spend_val > 0 and rev_val is not None) else None

    total_camp_val = len(filtered_campaigns) if len(campaigns) > 0 else None
    active_camp_val = len([c for c in filtered_campaigns if c.get("status") in ("In-Progress", "Approved")]) if len(campaigns) > 0 else None
    total_posts_val = len(filtered_posts) if (len(campaigns) > 0 or len(posts) > 0) else None
    pub_posts_val = len([p for p in filtered_posts if p.get("status") == "Published"]) if (len(campaigns) > 0 or len(posts) > 0) else None

    kpis = {
        "total_campaigns": _kpi_obj("total_campaigns", "Tổng chiến dịch", total_camp_val, "", "Chưa có chiến dịch nào trong CSDL."),
        "active_campaigns": _kpi_obj("active_campaigns", "Chiến dịch đang chạy", active_camp_val, "", "Chưa có chiến dịch nào."),
        "total_posts": _kpi_obj("total_posts", "Tổng bài đăng", total_posts_val, "", "Chưa có bài viết nào."),
        "published_posts": _kpi_obj("published_posts", "Bài đã xuất bản", pub_posts_val, "", "Chưa có bài viết nào."),
        "reach": _kpi_obj("reach", "Reach", reach_val, "", "Chưa có dữ liệu Reach thực tế."),
        "impressions": _kpi_obj("impressions", "Impressions", impr_val, "", "Chưa có dữ liệu Impressions thực tế."),
        "engagement": _kpi_obj("engagement", "Engagement", eng_total, "", "Chưa có dữ liệu tương tác thực tế."),
        "engagement_rate": _kpi_obj("engagement_rate", "Engagement Rate", er_val, "%", "Cần cả Engagement và Impressions/Reach > 0.", "Engagement / (Impressions hoặc Reach)"),
        "clicks": _kpi_obj("clicks", "Clicks", clicks_val, "", "Chưa có dữ liệu Clicks thực tế."),
        "ctr": _kpi_obj("ctr", "CTR", ctr_val, "%", "Cần cả Clicks và Impressions > 0.", "Clicks / Impressions"),
        "leads": _kpi_obj("leads", "Leads", leads_val, "", "Chưa có dữ liệu Leads (chỉ tiêu khách hàng tiềm năng)."),
        "conversions": _kpi_obj("conversions", "Conversions", conv_val, "", "Chưa có dữ liệu chuyển đổi thực tế."),
        "conversion_rate": _kpi_obj("conversion_rate", "Conversion Rate", cvr_val, "%", "Cần cả Conversions và Clicks > 0.", "Conversions / Clicks"),
        "spend": _kpi_obj("spend", "Chi phí (Spend)", spend_val, "VND", "Chưa có dữ liệu chi phí từ nhập tay hoặc CSV."),
        "revenue": _kpi_obj("revenue", "Doanh thu (Revenue)", rev_val, "VND", "Chưa có dữ liệu doanh thu từ nhập tay hoặc CSV."),
        "cpa": _kpi_obj("cpa", "CPA", cpa_val, "VND", "Cần Chi phí > 0 và Conversions > 0.", "Spend / Conversions"),
        "roas": _kpi_obj("roas", "ROAS", roas_val, "x", "Cần đủ cả Chi phí (Spend > 0) và Doanh thu (Revenue).", "Revenue / Spend"),
    }

    # Nguồn dữ liệu (data_source breakdown)
    src_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"rows": 0, "spend": 0.0, "revenue": 0.0})
    for r in real_pm_rows:
        ds = r.get("data_source") or "manual_input"
        src_map[ds]["rows"] += 1
        src_map[ds]["spend"] += r["_spend"]
        src_map[ds]["revenue"] += r["_rev"]
    for r in real_ppm_rows:
        ds = r.get("data_source") or "platform_api"
        src_map[ds]["rows"] += 1
    source_breakdown = [{"source": k, **v} for k, v in src_map.items()]

    # Dữ liệu MÔ PHỎNG tách riêng hoàn toàn
    sim_summary = {
        "rows_count": len(simulated_ppm_rows) + len(simulated_pm_rows),
        "likes": sum(_to_int(r.get("likes")) for r in simulated_ppm_rows),
        "comments": sum(_to_int(r.get("comments")) for r in simulated_ppm_rows),
        "shares": sum(_to_int(r.get("shares")) for r in simulated_ppm_rows),
        "views": sum(r.get("_views", 0) for r in simulated_ppm_rows) + sum(r.get("_views", 0) for r in simulated_pm_rows),
        "note": "Dữ liệu này được tạo ở chế độ Mô phỏng (chưa gắn token MXH thật) và ĐÃ BỊ LOẠI khỏi mọi KPI tổng hợp ở trên.",
        "rows": simulated_ppm_rows[:30],
    }

    # So sánh theo Chiến dịch / Nền tảng / Loại nội dung
    def _group_metrics(rows_list: List[Dict[str, Any]], key_fn) -> List[Dict[str, Any]]:
        buckets: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            "rows": 0, "reach": 0, "impressions": 0, "views": 0,
            "engagements": 0, "clicks": 0, "leads": 0, "conversions": 0,
            "spend": 0.0, "revenue": 0.0, "has_spend": False, "has_rev": False,
        })
        for r in rows_list:
            k = str(key_fn(r))
            b = buckets[k]
            b["rows"] += 1
            b["reach"] += r["_reach"]
            b["impressions"] += r["_impr"]
            b["views"] += r["_views"]
            b["engagements"] += r["_eng"]
            b["clicks"] += r["_clicks"]
            b["leads"] += r["_leads"]
            b["conversions"] += r["_conv"]
            b["spend"] += r["_spend"]
            b["revenue"] += r["_rev"]
            if r["_spend"] > 0:
                b["has_spend"] = True
            if r["_rev"] > 0:
                b["has_rev"] = True

        out_list = []
        for k, b in buckets.items():
            roas = round(b["revenue"] / b["spend"], 2) if (b["spend"] > 0 and b["has_rev"]) else None
            cpa = round(b["spend"] / b["conversions"], 0) if (b["spend"] > 0 and b["conversions"] > 0) else None
            ctr = round(b["clicks"] / b["impressions"] * 100.0, 2) if b["impressions"] > 0 else None
            cvr = round(b["conversions"] / b["clicks"] * 100.0, 2) if b["clicks"] > 0 else None
            out_list.append({
                "key": k,
                "rows": b["rows"],
                "reach": b["reach"],
                "impressions": b["impressions"],
                "views": b["views"],
                "engagements": b["engagements"],
                "clicks": b["clicks"],
                "leads": b["leads"],
                "conversions": b["conversions"],
                "spend": round(b["spend"], 2),
                "revenue": round(b["revenue"], 2),
                "roas": roas,
                "cpa": cpa,
                "ctr": ctr,
                "conversion_rate": cvr,
            })
        return sorted(out_list, key=lambda x: (x["revenue"], x["engagements"], x["views"]), reverse=True)

    by_campaign = _group_metrics(real_pm_rows, lambda r: r["_campaign_name"])
    by_platform = _group_metrics(real_pm_rows, lambda r: r["_platform"])
    by_content_type = _group_metrics(real_pm_rows, lambda r: r["_content_type"])

    # Xu hướng theo ngày (Trend series)
    trend_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
        "impressions": 0, "reach": 0, "views": 0, "engagements": 0,
        "clicks": 0, "leads": 0, "conversions": 0, "spend": 0.0, "revenue": 0.0, "rows": 0,
    })
    for r in real_pm_rows:
        d = str(r.get("metric_date") or "")[:10]
        if not d:
            continue
        t = trend_map[d]
        t["rows"] += 1
        t["impressions"] += r["_impr"]
        t["reach"] += r["_reach"]
        t["views"] += r["_views"]
        t["engagements"] += r["_eng"]
        t["clicks"] += r["_clicks"]
        t["leads"] += r["_leads"]
        t["conversions"] += r["_conv"]
        t["spend"] += r["_spend"]
        t["revenue"] += r["_rev"]

    trend_series = [
        {"date": d, **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in vals.items()}}
        for d, vals in sorted(trend_map.items())
    ]

    # Bài tốt nhất / kém nhất (từ dữ liệu thật gắn post_id)
    post_perf: Dict[int, Dict[str, Any]] = {}
    for r in real_pm_rows:
        pid = r.get("post_id")
        if not pid:
            continue
        pid = int(pid)
        p = post_by_id.get(pid) or {}
        if pid not in post_perf:
            post_perf[pid] = {
                "post_id": pid,
                "title": p.get("title") or f"Bài #{pid}",
                "channel": r["_platform"],
                "content_type": r["_content_type"],
                "views": 0, "engagements": 0, "clicks": 0, "conversions": 0, "revenue": 0.0, "spend": 0.0,
            }
        post_perf[pid]["views"] += r["_views"]
        post_perf[pid]["engagements"] += r["_eng"]
        post_perf[pid]["clicks"] += r["_clicks"]
        post_perf[pid]["conversions"] += r["_conv"]
        post_perf[pid]["revenue"] += r["_rev"]
        post_perf[pid]["spend"] += r["_spend"]

    for r in real_ppm_rows:
        pid = r.get("post_id")
        if not pid:
            continue
        pid = int(pid)
        if pid not in post_perf:
            post_perf[pid] = {
                "post_id": pid,
                "title": r.get("post_title") or f"Bài #{pid}",
                "channel": r["_platform"],
                "content_type": "published_post",
                "views": 0, "engagements": 0, "clicks": 0, "conversions": 0, "revenue": 0.0, "spend": 0.0,
            }
        post_perf[pid]["views"] += r["_views"]
        post_perf[pid]["engagements"] += r["_engagements"]

    ranked_posts = []
    for item in post_perf.values():
        score = item["engagements"] + item["clicks"] * 2.0 + item["conversions"] * 10.0 + (item["revenue"] / 100000.0) + item["views"] * 0.02
        item["score"] = round(score, 2)
        ranked_posts.append(item)
    ranked_posts.sort(key=lambda x: x["score"], reverse=True)

    best_posts = ranked_posts[:3] if len(ranked_posts) >= 2 else []
    worst_posts = list(reversed(ranked_posts[-3:])) if len(ranked_posts) >= 2 else []

    # Hiệu quả ngân sách theo chiến dịch
    spend_by_camp: Dict[int, Tuple[float, float, int]] = defaultdict(lambda: (0.0, 0.0, 0))
    for r in real_pm_rows:
        if r.get("campaign_id"):
            cid = int(r["campaign_id"])
            sp, rv, conv = spend_by_camp[cid]
            spend_by_camp[cid] = (sp + r["_spend"], rv + r["_rev"], conv + r["_conv"])

    budget_efficiency = []
    for c in filtered_campaigns:
        cid = int(c["id"])
        planned = _parse_budget_amount(c.get("budget"), c.get("total_budget"))
        sp, rv, conv = spend_by_camp.get(cid, (0.0, 0.0, 0))
        if sp == 0 and planned is None:
            continue
        if sp == 0 and cid not in spend_by_camp:
            # Có ngân sách nhưng chưa có chi tiêu thực tế -> vẫn báo trung thực
            budget_efficiency.append({
                "campaign_id": cid,
                "campaign_name": c.get("name"),
                "planned_budget_raw": c.get("budget"),
                "planned_budget": planned,
                "actual_spend": None,
                "actual_revenue": None,
                "utilization_pct": None,
                "roas": None,
                "status": "Chưa có dữ liệu chi tiêu thực",
            })
        else:
            util = round((sp / planned) * 100.0, 1) if (planned and planned > 0 and "USD" not in str(c.get("budget") or "")) else None
            roas_c = round(rv / sp, 2) if sp > 0 else None
            budget_efficiency.append({
                "campaign_id": cid,
                "campaign_name": c.get("name"),
                "planned_budget_raw": c.get("budget"),
                "planned_budget": planned,
                "actual_spend": round(sp, 2),
                "actual_revenue": round(rv, 2),
                "utilization_pct": util,
                "roas": roas_c,
                "status": "Đã có dữ liệu thực",
            })

    # Phát hiện bất thường thống kê nâng cao (Z-score + Ngưỡng biên an toàn, yêu cầu >= 3 mốc dữ liệu thực)
    anomalies: List[Dict[str, Any]] = []
    if len(trend_series) >= 3:
        import math
        spends = [float(t["spend"]) for t in trend_series if float(t["spend"]) > 0]
        revs = [float(t["revenue"]) for t in trend_series]
        avg_spend = (sum(spends) / len(spends)) if spends else 0.0
        std_spend = math.sqrt(sum((x - avg_spend) ** 2 for x in spends) / len(spends)) if len(spends) >= 3 else 0.0
        avg_rev = (sum(revs) / len(revs)) if revs else 0.0
        std_rev = math.sqrt(sum((x - avg_rev) ** 2 for x in revs) / len(revs)) if len(revs) >= 3 else 0.0

        for t in trend_series:
            sp_val = float(t["spend"])
            rv_val = float(t["revenue"])
            z_spend = ((sp_val - avg_spend) / std_spend) if std_spend > 0 else 0.0
            z_rev = ((rv_val - avg_rev) / std_rev) if std_rev > 0 else 0.0

            if avg_spend > 0 and (z_spend >= 1.8 or sp_val > avg_spend * 1.8):
                anomalies.append({
                    "type": "spend_spike",
                    "severity": "critical" if z_spend >= 2.5 else "warning",
                    "date": t["date"],
                    "metric": "spend",
                    "value": sp_val,
                    "baseline": round(avg_spend, 2),
                    "z_score": round(z_spend, 2),
                    "method": "z_score" if std_spend > 0 else "ratio_threshold",
                    "sample_size": len(trend_series),
                    "message": (
                        f"Ngày {t['date']}: Chi phí tăng bất thường lên {sp_val:,.0f} "
                        f"(gấp {sp_val/avg_spend:.1f}x trung bình {avg_spend:,.0f}, Z={z_spend:+.2f}, n={len(trend_series)} ngày)."
                    ),
                })
            if std_rev > 0 and z_rev <= -1.8 and avg_rev > 0:
                anomalies.append({
                    "type": "revenue_drop",
                    "severity": "warning",
                    "date": t["date"],
                    "metric": "revenue",
                    "value": rv_val,
                    "baseline": round(avg_rev, 2),
                    "z_score": round(z_rev, 2),
                    "method": "z_score",
                    "sample_size": len(trend_series),
                    "message": (
                        f"Ngày {t['date']}: Doanh thu sụt giảm mạnh xuống {rv_val:,.0f} "
                        f"so với trung bình {avg_rev:,.0f} (Z={z_rev:+.2f}, n={len(trend_series)} ngày)."
                    ),
                })
            if sp_val > 0 and t["conversions"] == 0 and rv_val == 0:
                anomalies.append({
                    "type": "zero_conversion_spend",
                    "severity": "critical",
                    "date": t["date"],
                    "metric": "conversions",
                    "value": 0,
                    "baseline": sp_val,
                    "z_score": None,
                    "method": "zero_conversion_guard",
                    "sample_size": len(trend_series),
                    "message": f"Ngày {t['date']}: Phát sinh chi phí {sp_val:,.0f} nhưng ghi nhận 0 conversions và 0 revenue (cỡ mẫu n={len(trend_series)} ngày).",
                })

    # So sánh xu hướng nửa sau vs nửa đầu chuỗi thời gian (Period-over-Period, cần >= 4 ngày)
    period_comparison: Dict[str, Any] = {"available": False, "note": "Cần tối thiểu 4 ngày có dữ liệu thật để so sánh tăng trưởng giai đoạn."}
    if len(trend_series) >= 4:
        mid = len(trend_series) // 2
        prev_half = trend_series[:mid]
        curr_half = trend_series[mid:]
        prev_rev = sum(float(x["revenue"]) for x in prev_half)
        curr_rev = sum(float(x["revenue"]) for x in curr_half)
        prev_sp = sum(float(x["spend"]) for x in prev_half)
        curr_sp = sum(float(x["spend"]) for x in curr_half)
        rev_delta_pct = round(((curr_rev - prev_rev) / prev_rev) * 100.0, 1) if prev_rev > 0 else None
        sp_delta_pct = round(((curr_sp - prev_sp) / prev_sp) * 100.0, 1) if prev_sp > 0 else None
        period_comparison = {
            "available": True,
            "previous_window": f"{prev_half[0]['date']} → {prev_half[-1]['date']} ({len(prev_half)} ngày)",
            "current_window": f"{curr_half[0]['date']} → {curr_half[-1]['date']} ({len(curr_half)} ngày)",
            "revenue_delta_pct": rev_delta_pct,
            "spend_delta_pct": sp_delta_pct,
        }

    if len(by_platform) >= 2:
        avg_roas_list = [p["roas"] for p in by_platform if p["roas"] is not None]
        if avg_roas_list:
            mean_roas = sum(avg_roas_list) / len(avg_roas_list)
            for p in by_platform:
                if p["roas"] is not None and mean_roas > 0 and p["roas"] < mean_roas * 0.5:
                    anomalies.append({
                        "type": "low_channel_roas",
                        "severity": "warning",
                        "channel": p["key"],
                        "metric": "roas",
                        "value": p["roas"],
                        "baseline": round(mean_roas, 2),
                        "sample_size": len(real_pm_rows),
                        "message": f"Nền tảng {p['key']} có ROAS {p['roas']:.2f}x thấp hơn 50% mức trung bình đa kênh ({mean_roas:.2f}x, n={len(real_pm_rows)} bản ghi).",
                    })

    return {
        "is_empty": db_is_completely_empty,
        "has_real_metrics": has_real_metrics,
        "real_rows_count": len(real_pm_rows) + len(real_ppm_rows),
        "pm_rows_count": len(real_pm_rows),
        "ppm_real_rows_count": len(real_ppm_rows),
        "kpis": kpis,
        "filter_options": filter_options,
        "applied_filters": filters,
        "comparisons": {
            "by_campaign": by_campaign,
            "by_platform": by_platform,
            "by_content_type": by_content_type,
        },
        "best_worst_posts": {
            "sufficient_data": len(ranked_posts) >= 2,
            "ranked_count": len(ranked_posts),
            "best": best_posts,
            "worst": worst_posts,
            "note": "" if len(ranked_posts) >= 2 else "Chưa đủ bài viết gắn ID có số liệu thật (cần tối thiểu 2 bài) để xếp hạng tốt nhất / kém nhất.",
        },
        "trend_series": trend_series,
        "period_comparison": period_comparison,
        "budget_efficiency": budget_efficiency,
        "anomalies": anomalies,
        "source_breakdown": source_breakdown,
        "simulated_summary": sim_summary,
        "recent_real_rows": [
            {
                "id": r.get("id"),
                "campaign_id": r.get("campaign_id"),
                "campaign_name": r["_campaign_name"],
                "metric_date": str(r.get("metric_date") or "")[:10],
                "channel": r["_platform"],
                "content_type": r["_content_type"],
                "impressions": r["_impr"],
                "reach": r["_reach"],
                "engagements": r["_eng"],
                "clicks": r["_clicks"],
                "leads": r["_leads"],
                "conversions": r["_conv"],
                "spend": r["_spend"],
                "revenue": r["_rev"],
                "data_source": r.get("data_source") or "manual_input",
                "mode": r["_mode"],
            }
            for r in real_pm_rows[-50:][::-1]
        ],
    }


def generate_ai_performance_insights(dashboard: Dict[str, Any], llm_client=None) -> Dict[str, Any]:
    """
    Phase 4 Item 6: AI Performance Insights.
    - Chỉ kết luận khi đủ dữ liệu (`real_rows_count >= 3` cho xu hướng/so sánh).
    - Nếu `real_rows_count == 0`: nói rõ "Chưa đủ dữ liệu để kết luận".
    - Mọi nhận định BẮT BUỘC ghi rõ `metric_basis` (dựa trên số liệu nào) và `sample_size` (cỡ mẫu n bao nhiêu).
    """
    n_rows = int(dashboard.get("real_rows_count") or 0)
    kpis = dashboard.get("kpis") or {}
    sources = [s.get("source") for s in (dashboard.get("source_breakdown") or []) if s.get("source")]

    if n_rows == 0:
        return {
            "sufficient_data": False,
            "status": "insufficient_data",
            "sample_size": 0,
            "message": "Chưa đủ dữ liệu để kết luận. Hiện có 0 bản ghi số liệu thật (dữ liệu mô phỏng đã bị loại trừ). Hãy nhập số liệu thật hoặc tải lên file CSV chi phí/doanh thu.",
            "insights": [],
            "llm_enhanced": False,
        }

    insights: List[Dict[str, Any]] = []

    if n_rows < 3:
        insights.append({
            "title": "Dữ liệu còn mỏng — chưa đủ dữ liệu để kết luận xu hướng",
            "conclusion": f"Hiện mới có {n_rows} bản ghi số liệu thật (ngưỡng khuyến nghị tối thiểu n >= 3). Hệ thống chỉ mô tả con số hiện có và KHÔNG đưa ra kết luận tối ưu dài hạn.",
            "metric_basis": (
                f"Spend={kpis.get('spend', {}).get('formatted')}, Revenue={kpis.get('revenue', {}).get('formatted')}, "
                f"ROAS={kpis.get('roas', {}).get('formatted')}, Conversions={kpis.get('conversions', {}).get('formatted')}"
            ),
            "sample_size": f"n = {n_rows} bản ghi thật",
            "data_sources": sources,
            "confidence": "low",
            "recommendation": "Tiếp tục nạp thêm số liệu ít nhất 3–7 ngày hoặc nhiều kênh để AI so sánh chính xác.",
        })
        return {
            "sufficient_data": False,
            "status": "partial_data",
            "sample_size": n_rows,
            "message": f"Chưa đủ dữ liệu để kết luận xu hướng ổn định (cỡ mẫu hiện tại: n = {n_rows} < 3).",
            "insights": insights,
            "llm_enhanced": False,
        }

    # Khi n >= 3: kết luận dựa trên bằng chứng thực tế
    roas_k = kpis.get("roas") or {}
    spend_k = kpis.get("spend") or {}
    rev_k = kpis.get("revenue") or {}
    cpa_k = kpis.get("cpa") or {}
    conv_k = kpis.get("conversions") or {}

    if roas_k.get("available"):
        val = float(roas_k["value"])
        verdict = "hiệu quả sinh lời tốt" if val >= 2.5 else ("ở mức hòa vốn/cận biên" if val >= 1.2 else "cần kiểm tra lại chi phí & chuyển đổi")
        insights.append({
            "title": f"Hiệu quả hoàn vốn quảng cáo (ROAS = {roas_k['formatted']})",
            "conclusion": f"Hiệu quả doanh thu trên chi phí hiện {verdict}.",
            "metric_basis": f"ROAS={roas_k['formatted']} tính từ Spend={spend_k.get('formatted')} và Revenue={rev_k.get('formatted')}",
            "sample_size": f"n = {n_rows} bản ghi thật (nguồn: {', '.join(sources) or 'manual/csv'})",
            "data_sources": sources,
            "confidence": "high" if n_rows >= 5 else "medium",
            "recommendation": "Duy trì ngân sách ở nhóm kênh có ROAS cao hơn trung bình và cắt giảm nhóm chi phí không tạo chuyển đổi." if val < 2.5 else "Mở rộng có kiểm soát (+15-20% ngân sách) vào nhóm chiến dịch đang dẫn đầu ROAS.",
        })

    if cpa_k.get("available"):
        insights.append({
            "title": f"Chi phí mỗi chuyển đổi (CPA = {cpa_k['formatted']})",
            "conclusion": f"Trung bình cần chi {cpa_k['formatted']} để tạo ra 1 chuyển đổi thực tế.",
            "metric_basis": f"CPA={cpa_k['formatted']} dựa trên Spend={spend_k.get('formatted')} / Conversions={conv_k.get('formatted')}",
            "sample_size": f"n = {n_rows} bản ghi thật",
            "data_sources": sources,
            "confidence": "high" if n_rows >= 5 else "medium",
            "recommendation": "Theo dõi đồng thời tỷ lệ chốt đơn và biên lợi nhuận gộp để giữ CPA trong ngưỡng cho phép.",
        })

    by_plat = ((dashboard.get("comparisons") or {}).get("by_platform")) or []
    if len(by_plat) >= 2:
        top_p = by_plat[0]
        low_p = by_plat[-1]
        insights.append({
            "title": f"So sánh hiệu suất kênh: {top_p['key']} vượt trội so với {low_p['key']}",
            "conclusion": f"Kênh {top_p['key']} dẫn đầu về doanh thu/tương tác trên tập dữ liệu đang lọc.",
            "metric_basis": (
                f"{top_p['key']}: Revenue={top_p['revenue']:,.0f}, Spend={top_p['spend']:,.0f}, ROAS={top_p['roas'] or 'Chưa đủ'} (n={top_p['rows']} dòng) | "
                f"{low_p['key']}: Revenue={low_p['revenue']:,.0f}, Spend={low_p['spend']:,.0f}, ROAS={low_p['roas'] or 'Chưa đủ'} (n={low_p['rows']} dòng)"
            ),
            "sample_size": f"n = {n_rows} bản ghi trên {len(by_plat)} nền tảng",
            "data_sources": sources,
            "confidence": "high" if len(by_plat) >= 2 and min(top_p["rows"], low_p["rows"]) >= 2 else "medium",
            "recommendation": f"Phân tích lại creative/tệp mục tiêu trên {low_p['key']} hoặc ưu tiên tái phân bổ ngân sách sang {top_p['key']}.",
        })

    anoms = dashboard.get("anomalies") or []
    if anoms:
        insights.append({
            "title": f"Phát hiện {len(anoms)} điểm bất thường cần rà soát",
            "conclusion": anoms[0]["message"],
            "metric_basis": f"Giá trị đo được={anoms[0].get('value')} so với ngưỡng tham chiếu={anoms[0].get('baseline')}",
            "sample_size": f"n = {anoms[0].get('sample_size')} điểm dữ liệu",
            "data_sources": sources,
            "confidence": "medium",
            "recommendation": "Kiểm tra nhật ký chạy quảng cáo và landing page tại ngày/kênh xuất hiện bất thường.",
        })

    llm_enhanced = False
    if llm_client and getattr(llm_client, "is_configured", False) and os.getenv("TESTING") != "1" and insights:
        try:
            sys_p = (
                "Bạn là Chuyên gia Phân tích Dữ liệu Marketing (Marketing Data Analyst).\n"
                "Dựa STRICTLY vào bảng số liệu thật bên dưới, hãy viết 1 nhận định chiến lược ngắn gọn.\n"
                "BẮT BUỘC ghi rõ `metric_basis` và `sample_size` chính xác như trong dữ liệu cung cấp; KHÔNG tự bịa số mới."
            )
            user_p = json.dumps({
                "sample_size": n_rows,
                "kpis": {k: {"value": v.get("formatted"), "available": v.get("available")} for k, v in kpis.items()},
                "by_platform": by_plat[:4],
                "anomalies": anoms[:3],
            }, ensure_ascii=False) + '\nTrả về JSON: {"title": "...", "conclusion": "...", "recommendation": "..."}'
            res = llm_client.call_json(sys_p, user_p)
            if isinstance(res, dict) and res.get("conclusion") and res.get("title"):
                insights.insert(0, {
                    "title": str(res["title"]).strip(),
                    "conclusion": str(res["conclusion"]).strip(),
                    "metric_basis": f"Tổng hợp KPI từ {n_rows} bản ghi thật: Spend={spend_k.get('formatted')}, Revenue={rev_k.get('formatted')}, ROAS={roas_k.get('formatted')}",
                    "sample_size": f"n = {n_rows} bản ghi thật",
                    "data_sources": sources,
                    "confidence": "medium",
                    "recommendation": str(res.get("recommendation") or "Theo dõi tiếp 7 ngày để kiểm chứng tác động.").strip(),
                })
                llm_enhanced = True
        except Exception as e:
            logger.debug(f"LLM refinement skipped in AI Insights: {e}")

    return {
        "sufficient_data": True,
        "status": "ok",
        "sample_size": n_rows,
        "message": f"Đã tổng hợp nhận định từ {n_rows} bản ghi số liệu thật (dữ liệu mô phỏng đã bị loại trừ).",
        "insights": insights,
        "llm_enhanced": llm_enhanced,
    }


def parse_metrics_csv(
    csv_bytes: bytes,
    default_campaign_id: Optional[int] = None,
    source_label: str = "csv_import",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Đọc và xác thực file CSV số liệu chi phí / doanh thu / hiệu suất có cấu trúc.
    Hỗ trợ tên cột tiếng Anh hoặc tiếng Việt.
    Trả về `(valid_rows, errors)`.
    """
    text = csv_bytes.decode("utf-8-sig", errors="replace").strip()
    if not text:
        return [], [{"row": 0, "message": "File CSV rỗng."}]

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return [], [{"row": 0, "message": "Không đọc được dòng tiêu đề (header) trong file CSV."}]

    # Ánh xạ linh hoạt tên cột chuẩn
    alias_map = {
        "campaign_id": ("campaign_id", "camp_id", "id_chien_dich"),
        "post_id": ("post_id", "id_bai_viet"),
        "channel": ("channel", "platform", "kenh", "nen_tang"),
        "metric_date": ("metric_date", "date", "ngay"),
        "traffic_type": ("traffic_type", "loai_traffic", "type"),
        "content_type": ("content_type", "format", "loai_noi_dung"),
        "brand_name": ("brand_name", "brand", "thuong_hieu"),
        "product_name": ("product_name", "product", "san_pham"),
        "views": ("views", "luot_xem"),
        "impressions": ("impressions", "luot_hien_thi"),
        "reach": ("reach", "tiep_can"),
        "engagements": ("engagements", "engagement", "tuong_tac"),
        "clicks": ("clicks", "click", "luot_nhan"),
        "leads": ("leads", "lead"),
        "conversions": ("conversions", "conversion", "orders", "chuyen_doi", "don_hang"),
        "revenue": ("revenue", "gmv", "doanh_thu"),
        "spend": ("spend", "ad_spend", "cost", "chi_phi"),
        "mode": ("mode",),
    }

    norm_headers = {h.strip().lower(): h for h in reader.fieldnames if h}

    def _get(raw_row: Dict[str, Any], canonical: str) -> str:
        for alias in alias_map[canonical]:
            orig = norm_headers.get(alias)
            if orig is not None and raw_row.get(orig) is not None:
                return str(raw_row[orig]).strip()
        return ""

    if not any(a in norm_headers for a in alias_map["channel"]) or not any(a in norm_headers for a in alias_map["metric_date"]):
        return [], [{"row": 1, "message": "CSV thiếu cột bắt buộc `channel` (hoặc platform/kenh) và `metric_date` (hoặc date/ngay)."}]

    batch_id = f"csv_{int(time.time())}"
    valid_rows: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    def _parse_non_neg(raw: str, field: str, row_idx: int, as_int: bool = True):
        if raw == "":
            return 0 if as_int else 0.0
        clean = raw.replace(",", "")
        try:
            val = float(clean)
        except ValueError:
            errors.append({"row": row_idx, "message": f"Cột `{field}` không phải số hợp lệ: '{raw}'"})
            return None
        if val < 0:
            errors.append({"row": row_idx, "message": f"Cột `{field}` không được âm ({val})."})
            return None
        return int(round(val)) if as_int else round(val, 2)

    for row_idx, raw_row in enumerate(reader, start=2):
        ch = _get(raw_row, "channel")
        dt = _get(raw_row, "metric_date")
        if not ch or not dt:
            errors.append({"row": row_idx, "message": "Thiếu `channel` hoặc `metric_date`."})
            continue
        try:
            datetime.strptime(dt[:10], "%Y-%m-%d")
            dt = dt[:10]
        except ValueError:
            errors.append({"row": row_idx, "message": f"Định dạng ngày không hợp lệ '{dt}' (cần YYYY-MM-DD)."})
            continue

        cid_raw = _get(raw_row, "campaign_id")
        cid = default_campaign_id
        if cid_raw:
            try:
                cid = int(cid_raw)
            except ValueError:
                errors.append({"row": row_idx, "message": f"`campaign_id` không hợp lệ: '{cid_raw}'"})
                continue

        pid_raw = _get(raw_row, "post_id")
        pid = None
        if pid_raw:
            try:
                pid = int(pid_raw)
            except ValueError:
                errors.append({"row": row_idx, "message": f"`post_id` không hợp lệ: '{pid_raw}'"})
                continue

        views = _parse_non_neg(_get(raw_row, "views"), "views", row_idx, True)
        impressions = _parse_non_neg(_get(raw_row, "impressions"), "impressions", row_idx, True)
        reach = _parse_non_neg(_get(raw_row, "reach"), "reach", row_idx, True)
        engagements = _parse_non_neg(_get(raw_row, "engagements"), "engagements", row_idx, True)
        clicks = _parse_non_neg(_get(raw_row, "clicks"), "clicks", row_idx, True)
        leads = _parse_non_neg(_get(raw_row, "leads"), "leads", row_idx, True)
        conversions = _parse_non_neg(_get(raw_row, "conversions"), "conversions", row_idx, True)
        revenue = _parse_non_neg(_get(raw_row, "revenue"), "revenue", row_idx, False)
        spend = _parse_non_neg(_get(raw_row, "spend"), "spend", row_idx, False)
        if None in (views, impressions, reach, engagements, clicks, leads, conversions, revenue, spend):
            continue

        ttype = (_get(raw_row, "traffic_type") or ("paid" if spend > 0 else "organic")).lower()
        if ttype not in ("organic", "paid"):
            ttype = "paid" if spend > 0 else "organic"

        row_mode = (_get(raw_row, "mode") or "csv").lower()
        valid_rows.append({
            "campaign_id": cid,
            "post_id": pid,
            "channel": ch,
            "metric_date": dt,
            "traffic_type": ttype,
            "content_type": _get(raw_row, "content_type") or None,
            "brand_name": _get(raw_row, "brand_name") or None,
            "product_name": _get(raw_row, "product_name") or None,
            "views": views,
            "impressions": impressions,
            "reach": reach,
            "engagements": engagements,
            "clicks": clicks,
            "leads": leads,
            "conversions": conversions,
            "revenue": revenue,
            "spend": spend,
            "data_source": source_label,
            "mode": "simulated" if row_mode == "simulated" else "csv",
            "import_batch_id": batch_id,
        })

    return valid_rows, errors


CSV_TEMPLATE_CONTENT = (
    "campaign_id,channel,metric_date,traffic_type,content_type,impressions,reach,views,engagements,clicks,leads,conversions,spend,revenue\n"
    "1,TikTok,2026-11-20,paid,video_short,120000,95000,110000,8400,2600,180,92,8500000,32200000\n"
    "1,Facebook,2026-11-21,paid,carousel,85000,68000,45000,4900,1900,140,68,6200000,23800000\n"
)
