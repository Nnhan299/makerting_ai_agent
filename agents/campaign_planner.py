"""
AuraAI v3.1 — Phase 3B: Campaign Builder Validator & AI Campaign Planner.
- Kiểm tra tính hợp lệ nghiêm ngặt của form Campaign Builder 9 bước:
  * Ngân sách phân bổ theo % PHẢI có tổng = 100% (chặn khi sai tổng).
  * Tỷ lệ Content Strategy theo % PHẢI có tổng = 100% khi có nhập.
  * Không tự bịa số liệu KPI hay số liệu KOL/KOC.
  * Kiểm duyệt ràng buộc tuân thủ trực tiếp qua Legal KB + Brand Auditor.
- Lập kế hoạch AI (AI Campaign Planning):
  * Đánh giá tính khả thi & độ phù hợp mục tiêu – ngân sách.
  * Đề xuất chiến lược tổng thể, giai đoạn, content pillars, phân bổ kênh, lịch đăng, KPI, dự toán, rủi ro, phương án dự phòng.
  * MỖI đề xuất có `reason` (lý do); MỌI số liệu dự báo AI đều gắn nhãn `is_estimate: true` & `"Ước tính AI (chưa phải dữ liệu thật)"`.
"""

import json
import logging
import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("CampaignPlanner")

OBJECTIVE_OPTIONS = [
    "Awareness", "Reach", "Engagement", "Traffic", "Lead",
    "Conversion", "Sales", "Retention", "Loyalty", "Product Launch",
]

CONTENT_MIX_KEYS = [
    ("educational", "Educational (Giáo dục & Kiến thức)"),
    ("promotional", "Promotional (Khuyến mãi & Bán hàng)"),
    ("entertainment", "Entertainment (Giải trí & Bắt trend)"),
    ("storytelling", "Storytelling (Kể chuyện thương hiệu)"),
    ("ugc", "UGC (Nội dung người dùng)"),
    ("review", "Review (Đánh giá trải nghiệm)"),
    ("demo", "Demo (Trình diễn sản phẩm)"),
    ("social_proof", "Social Proof (Bằng chứng xã hội)"),
    ("community", "Community (Cộng đồng & Thảo luận)"),
]

CHANNEL_OPTIONS = [
    "Facebook", "Instagram", "TikTok", "YouTube", "Website", "Email", "KOL/KOC", "SEO",
]


def suggest_content_mix_by_objectives(objectives: List[str]) -> Dict[str, int]:
    """Đề xuất tỷ lệ Content Strategy (tổng chính xác 100%) dựa trên nhóm mục tiêu."""
    objs = {str(o).strip().lower() for o in (objectives or [])}
    if objs & {"sales", "conversion", "lead"}:
        return {
            "educational": 15, "promotional": 25, "entertainment": 5,
            "storytelling": 10, "ugc": 15, "review": 10,
            "demo": 10, "social_proof": 5, "community": 5,
        }
    if objs & {"awareness", "reach", "product launch"}:
        return {
            "educational": 20, "promotional": 10, "entertainment": 20,
            "storytelling": 15, "ugc": 10, "review": 10,
            "demo": 10, "social_proof": 3, "community": 2,
        }
    if objs & {"retention", "loyalty", "engagement"}:
        return {
            "educational": 25, "promotional": 10, "entertainment": 10,
            "storytelling": 15, "ugc": 10, "review": 5,
            "demo": 5, "social_proof": 5, "community": 15,
        }
    return {
        "educational": 20, "promotional": 15, "entertainment": 15,
        "storytelling": 10, "ugc": 10, "review": 10,
        "demo": 10, "social_proof": 5, "community": 5,
    }


def validate_campaign_builder_payload(
    payload: Dict[str, Any],
    is_draft: bool = False,
) -> Tuple[bool, List[Dict[str, str]], List[str]]:
    """
    Kiểm tra dữ liệu Campaign Builder 9 bước.
    Trả về: `(is_valid, errors, warnings)`
    - Khi `is_draft=True`: chỉ chặn lỗi toán học rõ ràng (ví dụ tổng % phân bổ > 0 nhưng ≠ 100% nếu user đã nhập) và ngày không hợp lệ.
    - Khi `is_draft=False`: kiểm tra đầy đủ các trường bắt buộc + tổng ngân sách % == 100% + content strategy % == 100%.
    """
    errors: List[Dict[str, str]] = []
    warnings: List[str] = []

    basic = payload.get("basic") or {}
    objectives = payload.get("objectives") or []
    budget = payload.get("budget") or {}
    channels = payload.get("channels") or []
    content_strategy = payload.get("content_strategy") or {}
    kol_partners = payload.get("kol_partners") or []

    # 1. Cơ bản
    if not is_draft:
        if not str(basic.get("name") or "").strip():
            errors.append({"step": "1", "field": "basic.name", "message": "Vui lòng nhập tên chiến dịch."})
        if not str(basic.get("product_name") or "").strip():
            errors.append({"step": "1", "field": "basic.product_name", "message": "Vui lòng nhập tên sản phẩm."})

    s_date = str(basic.get("start_date") or "").strip()
    e_date = str(basic.get("end_date") or "").strip()
    if s_date and e_date:
        try:
            d1 = datetime.strptime(s_date[:10], "%Y-%m-%d")
            d2 = datetime.strptime(e_date[:10], "%Y-%m-%d")
            if d2 < d1:
                errors.append({"step": "1", "field": "basic.end_date", "message": "Ngày kết thúc phải lớn hơn hoặc bằng ngày bắt đầu."})
        except ValueError:
            errors.append({"step": "1", "field": "basic.start_date", "message": "Định dạng ngày phải là YYYY-MM-DD."})

    # 2. Mục tiêu & KPI (không tự gán KPI mặc định; cảnh báo nếu chưa điền KPI)
    if not is_draft and not objectives:
        errors.append({"step": "2", "field": "objectives", "message": "Cần chọn ít nhất 1 mục tiêu chiến dịch."})
    for idx, obj in enumerate(objectives):
        if isinstance(obj, dict):
            if not str(obj.get("kpi_metric") or "").strip() or obj.get("kpi_target") in (None, ""):
                warnings.append(f"Mục tiêu '{obj.get('type', idx + 1)}' chưa có KPI mục tiêu do người dùng nhập.")

    # 3. Ngân sách — BẮT BUỘC kiểm tra tổng % = 100%
    alloc_pct = budget.get("allocation_pct") or {}
    if isinstance(alloc_pct, dict) and alloc_pct:
        numeric_vals = []
        for k, v in alloc_pct.items():
            if v in (None, ""):
                continue
            try:
                fv = float(v)
                if fv < 0:
                    errors.append({"step": "3", "field": f"budget.allocation_pct.{k}", "message": f"Tỷ lệ ngân sách '{k}' không được âm."})
                numeric_vals.append(fv)
            except (TypeError, ValueError):
                errors.append({"step": "3", "field": f"budget.allocation_pct.{k}", "message": f"Tỷ lệ ngân sách '{k}' phải là số."})
        if numeric_vals:
            total_pct = round(sum(numeric_vals), 2)
            if abs(total_pct - 100.0) > 0.01:
                errors.append({
                    "step": "3",
                    "field": "budget.allocation_pct",
                    "message": f"Tổng tỷ lệ phân bổ ngân sách hiện là {total_pct}% — BẮT BUỘC phải bằng đúng 100%.",
                })
    elif not is_draft:
        if not budget.get("total_amount"):
            warnings.append("Chưa nhập tổng ngân sách chiến dịch.")

    # Kiểm tra tổng phân bổ ngân sách theo nền tảng (%) nếu người dùng nhập
    plat_pct = budget.get("platform_allocation_pct") or {}
    if isinstance(plat_pct, dict) and plat_pct:
        pvals = []
        for k, v in plat_pct.items():
            if v not in (None, ""):
                try:
                    pvals.append(float(v))
                except (TypeError, ValueError):
                    errors.append({"step": "3", "field": f"budget.platform_allocation_pct.{k}", "message": f"Tỷ lệ kênh '{k}' không hợp lệ."})
        if pvals:
            ptotal = round(sum(pvals), 2)
            if abs(ptotal - 100.0) > 0.01:
                errors.append({
                    "step": "3",
                    "field": "budget.platform_allocation_pct",
                    "message": f"Tổng phân bổ ngân sách theo nền tảng là {ptotal}% — phải bằng đúng 100%.",
                })

    # 5. Kênh truyền thông
    if not is_draft and not channels:
        errors.append({"step": "5", "field": "channels", "message": "Cần cấu hình ít nhất 1 kênh truyền thông."})

    # 6. Content Strategy — kiểm tra tổng % = 100%
    mix = content_strategy.get("mix_pct") or {}
    if isinstance(mix, dict) and mix:
        mvals = []
        for k, v in mix.items():
            if v not in (None, ""):
                try:
                    fv = float(v)
                    if fv < 0:
                        errors.append({"step": "6", "field": f"content_strategy.mix_pct.{k}", "message": f"Tỷ lệ '{k}' không được âm."})
                    mvals.append(fv)
                except (TypeError, ValueError):
                    errors.append({"step": "6", "field": f"content_strategy.mix_pct.{k}", "message": f"Tỷ lệ '{k}' không hợp lệ."})
        if mvals:
            mtotal = round(sum(mvals), 2)
            if abs(mtotal - 100.0) > 0.01:
                errors.append({
                    "step": "6",
                    "field": "content_strategy.mix_pct",
                    "message": f"Tổng tỷ lệ Content Strategy hiện là {mtotal}% — phải bằng đúng 100%.",
                })

    # 8. KOL/KOC — chỉ kiểm tra tính đầy đủ dữ liệu người dùng nhập, không tạo số liệu
    for idx, k in enumerate(kol_partners, 1):
        if isinstance(k, dict) and (k.get("name") or "").strip():
            if not k.get("platform"):
                warnings.append(f"Đối tác KOL/KOC #{idx} ('{k['name']}') chưa ghi rõ nền tảng.")

    return (len(errors) == 0), errors, warnings


def audit_campaign_compliance_constraints(
    builder_payload: Dict[str, Any],
    brand_rule: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Bước 9 (Ràng buộc & Tuân thủ): Nối trực tiếp Legal KB và Brand Auditor Layer 1
    để quét ngay key message, slogan, big idea và các claim người dùng khai báo.
    """
    creative = builder_payload.get("creative") or {}
    compliance = builder_payload.get("compliance") or {}
    texts_to_scan = [
        ("Key Message", creative.get("key_message") or ""),
        ("Big Idea", creative.get("big_idea") or ""),
        ("Slogan", creative.get("slogan") or ""),
        ("CTA", creative.get("cta") or ""),
        ("Allowed Claims", compliance.get("allowed_claims") or ""),
    ]
    combined = "\n".join(f"{lbl}: {txt}" for lbl, txt in texts_to_scan if str(txt).strip())

    violations = []
    try:
        from agents.brand_auditor import BrandComplianceAuditorAgent
        auditor = BrandComplianceAuditorAgent(llm_client=None)
        rule_merged = dict(brand_rule or {})
        extra_forbidden = str(compliance.get("forbidden_words") or "").strip()
        if extra_forbidden:
            prev = str(rule_merged.get("forbidden_words") or "").strip()
            rule_merged["forbidden_words"] = f"{prev}, {extra_forbidden}".strip(", ")
        if combined.strip():
            violations = auditor._layer1_regex_scan(combined, rule_merged)
    except Exception as e:
        logger.warning(f"Lỗi quét Brand Auditor Layer 1 trong Campaign Builder: {e}")

    legal_references = []
    try:
        from services.legal_rag import search_legal_rules
        query_str = " ".join([
            str((builder_payload.get("basic") or {}).get("product_name") or ""),
            str(compliance.get("industry_regulations") or ""),
            combined[:300],
        ]).strip()
        if query_str:
            legal_references = search_legal_rules(query_str, top_k=4) or []
    except Exception as e:
        logger.debug(f"Không truy vấn được Legal RAG: {e}")

    return {
        "passed": len([v for v in violations if v.get("severity") == "high"]) == 0,
        "violations": violations,
        "legal_references": [
            {
                "article_code": r.get("article_code", ""),
                "title": r.get("title", ""),
                "summary": (r.get("content") or r.get("rule_text") or "")[:240],
            }
            for r in legal_references
        ],
    }


def generate_ai_campaign_plan(
    builder_payload: Dict[str, Any],
    market_report: Optional[Dict[str, Any]] = None,
    brand_rule: Optional[Dict[str, Any]] = None,
    llm_client=None,
) -> Dict[str, Any]:
    """
    AI Campaign Planning (Phase 3B):
    - Đánh giá tính khả thi & độ phù hợp mục tiêu – ngân sách.
    - Đề xuất chiến lược tổng thể, giai đoạn, content pillars, phân bổ nội dung theo kênh,
      lịch đăng, KPI (gắn nhãn 'ước tính'), dự toán, rủi ro và phương án dự phòng.
    - Mỗi đề xuất đều có `reason` giải thích rõ ràng.
    """
    basic = builder_payload.get("basic") or {}
    objectives = builder_payload.get("objectives") or []
    budget = builder_payload.get("budget") or {}
    audience = builder_payload.get("audience") or {}
    channels = builder_payload.get("channels") or []
    content_strategy = builder_payload.get("content_strategy") or {}
    creative = builder_payload.get("creative") or {}
    kol_partners = [k for k in (builder_payload.get("kol_partners") or []) if isinstance(k, dict) and (k.get("name") or "").strip()]
    compliance_audit = audit_campaign_compliance_constraints(builder_payload, brand_rule)

    camp_name = (basic.get("name") or "Chiến dịch mới").strip()
    prod_name = (basic.get("product_name") or camp_name).strip()
    brand_name = (basic.get("brand_name") or "").strip()
    start_str = (basic.get("start_date") or datetime.now().strftime("%Y-%m-%d"))[:10]
    end_str = (basic.get("end_date") or (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d"))[:10]

    try:
        d_start = datetime.strptime(start_str, "%Y-%m-%d")
        d_end = datetime.strptime(end_str, "%Y-%m-%d")
        duration_days = max(1, (d_end - d_start).days + 1)
    except Exception:
        d_start = datetime.now()
        duration_days = 30

    total_budget = float(budget.get("total_amount") or 0)
    currency = budget.get("currency") or "VND"
    alloc_pct = budget.get("allocation_pct") or {"ads": 45, "content_production": 20, "kol_koc": 20, "promotion": 10, "contingency": 5}
    obj_names = [o.get("type") if isinstance(o, dict) else str(o) for o in objectives] or ["Awareness"]

    # 1. Đánh giá tính khả thi & độ phù hợp mục tiêu – ngân sách
    feasibility_notes = []
    feasibility_warnings = []
    score = 80
    if total_budget <= 0:
        score -= 20
        feasibility_warnings.append("Chưa nhập tổng ngân sách; không thể đánh giá chính xác mức độ đủ nguồn lực cho các mục tiêu đã chọn.")
    if len(channels) > 4 and total_budget > 0 and currency == "VND" and total_budget < 50_000_000:
        score -= 15
        feasibility_warnings.append(f"Trải ngân sách {total_budget:,.0f} {currency} trên {len(channels)} kênh có nguy cơ phân tán; nên ưu tiên 2–3 kênh chủ lực.")
    if len(obj_names) > 4:
        score -= 10
        feasibility_warnings.append(f"Chọn đồng thời {len(obj_names)} mục tiêu có thể làm loãng thông điệp; nên chọn 1 mục tiêu chính và 1–2 mục tiêu phụ.")
    if not compliance_audit.get("passed"):
        score -= 15
        feasibility_warnings.append(f"Phát hiện {len(compliance_audit.get('violations') or [])} rủi ro tuân thủ trong thông điệp sáng tạo cần sửa trước khi chạy.")
    if market_report:
        feasibility_notes.append("Có báo cáo Market Analysis đính kèm giúp tăng độ sát thực tế cho Persona và USP.")
        score = min(95, score + 5)
    else:
        feasibility_warnings.append("Chưa liên kết báo cáo Market Analysis (Phase 3A); khuyến nghị gắn để đồng bộ Persona.")

    if not feasibility_notes:
        feasibility_notes.append(f"Thời lượng {duration_days} ngày phù hợp để triển khai đủ 3 giai đoạn Teaser → Launch → Conversion.")

    # 2. Giai đoạn triển khai
    t1 = max(2, int(duration_days * 0.25))
    t2 = max(3, int(duration_days * 0.50))
    t3 = max(1, duration_days - t1 - t2)
    phases = [
        {
            "phase": "Giai đoạn 1: Teaser & Khơi gợi nhu cầu",
            "days": t1,
            "start_date": d_start.strftime("%Y-%m-%d"),
            "end_date": (d_start + timedelta(days=t1 - 1)).strftime("%Y-%m-%d"),
            "focus": "Đánh thẳng vào nỗi đau khách hàng và tạo tò mò trước khi bán hàng.",
            "reason": f"Giúp tích lũy tệp khán giả quan tâm cho '{prod_name}' trước khi đẩy ngân sách chuyển đổi.",
        },
        {
            "phase": "Giai đoạn 2: Launch & Chứng minh giá trị",
            "days": t2,
            "start_date": (d_start + timedelta(days=t1)).strftime("%Y-%m-%d"),
            "end_date": (d_start + timedelta(days=t1 + t2 - 1)).strftime("%Y-%m-%d"),
            "focus": "Trình diễn sản phẩm, giáo dục hoạt chất/tính năng, UGC và đánh giá thực tế.",
            "reason": "Chiếm 50% thời lượng để giải tỏa rào cản tin cậy — giai đoạn quyết định hiệu quả chuyển đổi.",
        },
        {
            "phase": "Giai đoạn 3: Conversion & Tối ưu Remarketing",
            "days": t3,
            "start_date": (d_start + timedelta(days=t1 + t2)).strftime("%Y-%m-%d"),
            "end_date": (d_start + timedelta(days=duration_days - 1)).strftime("%Y-%m-%d"),
            "focus": "Bám đuổi nhóm đã tương tác, nhấn mạnh ưu đãi/CTA rõ ràng và giữ chân khách mua lại.",
            "reason": "Tối ưu CPA/ROAS bằng cách khai thác lại tệp ấm từ 2 giai đoạn đầu.",
        },
    ]

    # 3. Content Pillars
    user_pillars = [p.strip() for p in (creative.get("content_pillars") or []) if str(p).strip()]
    if not user_pillars and market_report and isinstance(market_report.get("recommended_angles"), list):
        user_pillars = [str(a).strip() for a in market_report["recommended_angles"][:4] if str(a).strip()]
    if not user_pillars:
        user_pillars = [
            f"Giáo dục & Giải mã vấn đề thực tế cùng {prod_name}",
            f"Chứng minh công dụng / thông số minh bạch của {prod_name}",
            "Trải nghiệm thực tế (UGC / Review) & Giải đáp thắc mắc",
            "Thúc đẩy hành động (CTA) minh bạch, đúng quy định",
        ]
    content_pillars = [
        {
            "pillar": p,
            "reason": f"Phục vụ trực tiếp mục tiêu {', '.join(obj_names[:2])} và bám sát định vị sản phẩm {prod_name}.",
        }
        for p in user_pillars
    ]

    # 4. Phân bổ kênh & lịch đăng
    ch_list = [c for c in channels if isinstance(c, dict) and c.get("channel")]
    if not ch_list:
        ch_list = [{"channel": "Facebook", "frequency": "3 bài/tuần", "content_types": "Bài viết, Carousel"}, {"channel": "TikTok", "frequency": "4 video/tuần", "content_types": "Video ngắn 15–30s"}]

    channel_distribution = []
    posting_schedule = []
    post_cursor = 0
    for ch in ch_list:
        ch_name = ch.get("channel")
        freq = ch.get("frequency") or "3 nội dung/tuần"
        channel_distribution.append({
            "channel": ch_name,
            "objective": ch.get("objective") or obj_names[0],
            "content_types": ch.get("content_types") or "Bài viết & Video ngắn",
            "frequency": freq,
            "budget_share": ch.get("budget") or "Theo phân bổ tổng",
            "reason": f"Kênh {ch_name} phù hợp để phân phối nội dung tới tệp khách hàng mục tiêu và đạt mục tiêu {ch.get('objective') or obj_names[0]}.",
        })
        for slot in range(2):
            dt = (d_start + timedelta(days=min(duration_days - 1, post_cursor * 2 + 1))).strftime("%Y-%m-%d")
            posting_schedule.append({
                "date": dt,
                "channel": ch_name,
                "stage": "Teaser" if slot == 0 else "Launch",
                "pillar": user_pillars[post_cursor % len(user_pillars)],
                "format": "Video ngắn 30s" if ch_name in ("TikTok", "YouTube") else "Bài viết kèm ảnh AI",
                "reason": "Phân bổ đều nhịp xuất bản để duy trì tần suất tiếp cận tự nhiên và đo lường sớm.",
            })
            post_cursor += 1

    # 5. Dự toán ngân sách (tính đúng theo % người dùng đã nhập)
    budget_plan = []
    for key, label in (
        ("ads", "Quảng cáo trả phí (Paid Ads)"),
        ("content_production", "Sản xuất nội dung (Ảnh/Video)"),
        ("kol_koc", "Hợp tác KOL/KOC"),
        ("promotion", "Khuyến mãi & Ưu đãi"),
        ("contingency", "Dự phòng rủi ro"),
    ):
        pct = float(alloc_pct.get(key) or 0)
        amt = round(total_budget * pct / 100.0, 2) if total_budget > 0 else None
        budget_plan.append({
            "category": label,
            "percentage": pct,
            "estimated_amount": amt,
            "currency": currency,
            "is_estimate": True,
            "label": "Dự toán theo % người dùng thiết lập",
            "reason": f"Đảm bảo cân bằng giữa tạo nội dung, phân phối quảng cáo và dự phòng biến động chi phí.",
        })

    # 6. KPI đề xuất (gắn nhãn rõ 'Ước tính' — ưu tiên KPI người dùng nhập)
    kpi_proposals = []
    for obj in objectives:
        if isinstance(obj, dict):
            has_user_kpi = bool(str(obj.get("kpi_metric") or "").strip() and obj.get("kpi_target") not in (None, ""))
            kpi_proposals.append({
                "objective": obj.get("type", "Mục tiêu"),
                "metric": obj.get("kpi_metric") or "Cần người dùng xác định chỉ số đo",
                "target": obj.get("kpi_target") if has_user_kpi else "Chưa đặt số liệu (người dùng tự nhập)",
                "unit": obj.get("unit") or "",
                "source_label": "KPI người dùng nhập" if has_user_kpi else "Ước tính / Chờ người dùng chốt",
                "is_estimate": not has_user_kpi,
                "reason": "Dùng làm chuẩn đánh giá hiệu quả chiến dịch trên Dashboard Phase 4.",
            })
    if not kpi_proposals:
        kpi_proposals.append({
            "objective": obj_names[0],
            "metric": "Cần người dùng thiết lập KPI cụ thể",
            "target": "Chưa đặt",
            "unit": "",
            "source_label": "Ước tính / Chờ người dùng chốt",
            "is_estimate": True,
            "reason": "Hệ thống không tự mặc định con số KPI nhằm đảm bảo tính thực tế cho từng doanh nghiệp.",
        })

    # 7. Rủi ro & Phương án dự phòng
    risks = [
        {
            "risk": "Chi phí quảng cáo (CPM/CPA) tăng cao ở tuần cao điểm",
            "contingency": "Kích hoạt quỹ dự phòng hoặc dịch chuyển 15–20% ngân sách sang nhóm nội dung có CTR cao nhất sau 72 giờ test.",
            "reason": "Giảm thiểu rủi ro đốt ngân sách vào creative kém hiệu quả.",
        },
        {
            "risk": "Nội dung quảng cáo bị từ chối hoặc vi phạm quy định ngành/nền tảng",
            "contingency": "Áp dụng Brand Auditor 3 lớp + Reflection Loop (ngưỡng 90/80) trước khi duyệt đăng thủ công.",
            "reason": "Bảo vệ tài khoản quảng cáo và tuân thủ Luật Quảng cáo Việt Nam.",
        },
    ]
    if kol_partners:
        risks.append({
            "risk": f"Trễ tiến độ bàn giao từ {len(kol_partners)} đối tác KOL/KOC",
            "contingency": "Yêu cầu duyệt kịch bản trước 5 ngày và chuẩn bị sẵn 2 bài nội dung dự phòng của kênh chính chủ.",
            "reason": "Không làm đứt gãy lịch phát sóng chiến dịch.",
        })

    plan = {
        "schema_version": "3.1",
        "disclaimer": "Mọi dự báo và đề xuất từ AI dưới đây đều mang tính ƯỚC TÍNH hỗ trợ ra quyết định (không phải dữ liệu vận hành thật). Người dùng cần rà soát, chỉnh sửa và bấm 'Xác nhận kế hoạch' trước khi tạo nội dung.",
        "is_estimate": True,
        "feasibility_assessment": {
            "score": max(30, min(100, score)),
            "verdict": "Khả thi tốt" if score >= 75 else ("Khả thi trung bình — cần điều chỉnh" if score >= 55 else "Rủi ro cao — cần bổ sung dữ liệu/ngân sách"),
            "notes": feasibility_notes,
            "warnings": feasibility_warnings,
            "is_estimate": True,
        },
        "overall_strategy": {
            "summary": f"Chiến lược đa kênh {duration_days} ngày cho '{prod_name}'" + (f" ({brand_name})" if brand_name else "") + f" tập trung vào mục tiêu {', '.join(obj_names[:3])}.",
            "big_idea": creative.get("big_idea") or creative.get("key_message") or f"Khẳng định giá trị thực tế và minh bạch của {prod_name}",
            "tone_of_voice": creative.get("tone_of_voice") or (brand_rule or {}).get("tone_of_voice") or "Chuyên gia & Thân thiện",
            "reason": "Gắn kết mục tiêu kinh doanh, chân dung khách hàng và quy tắc thương hiệu thành một trục thông điệp thống nhất.",
        },
        "phases": phases,
        "content_pillars": content_pillars,
        "content_mix_pct": content_strategy.get("mix_pct") or suggest_content_mix_by_objectives(obj_names),
        "channel_distribution": channel_distribution,
        "posting_schedule": posting_schedule,
        "kpi_estimates": kpi_proposals,
        "budget_allocation_plan": budget_plan,
        "kol_partners_summary": kol_partners,  # Giữ nguyên dữ liệu người dùng nhập, 0 số liệu bịa
        "compliance_review": compliance_audit,
        "risks_and_contingency": risks,
        "llm_enhanced": False,
    }

    # Nâng cao chiến lược bằng LLM thật nếu có key (và không chạy trong TESTING=1)
    if llm_client and getattr(llm_client, "is_configured", False) and os.getenv("TESTING") != "1":
        sys_p = (
            "Bạn là Giám đốc Chiến lược Chiến dịch (Campaign Strategy Director).\n"
            "Hãy rà soát dữ liệu Campaign Builder và đề xuất chiến lược thực chiến bằng tiếng Việt.\n"
            "QUY TẮC BẮT BUỘC:\n"
            "1. Mỗi đề xuất PHẢI có trường `reason` (lý do đề xuất).\n"
            "2. Mọi dự báo số liệu đều gắn nhãn ước tính, KHÔNG bịa số liệu KOL/KOC.\n"
            "3. Trả về duy nhất JSON hợp lệ."
        )
        user_p = (
            f"Dữ liệu Campaign Builder:\n{json.dumps(builder_payload, ensure_ascii=False)[:5500]}\n\n"
            f"Tóm tắt Market Analysis (nếu có): {(market_report or {}).get('market_summary', 'Không có')}\n"
            "Trả về JSON:\n"
            "{\n"
            '  "overall_strategy_summary": "...",\n'
            '  "overall_strategy_reason": "...",\n'
            '  "feasibility_notes": ["..."],\n'
            '  "content_pillars": [{"pillar": "...", "reason": "..."}],\n'
            '  "risks_and_contingency": [{"risk": "...", "contingency": "...", "reason": "..."}]\n'
            "}"
        )
        try:
            llm_out = llm_client.call_json(sys_p, user_p)
            if isinstance(llm_out, dict):
                updated_any = False
                if llm_out.get("overall_strategy_summary"):
                    plan["overall_strategy"]["summary"] = str(llm_out["overall_strategy_summary"]).strip()
                    updated_any = True
                if llm_out.get("overall_strategy_reason"):
                    plan["overall_strategy"]["reason"] = str(llm_out["overall_strategy_reason"]).strip()
                if isinstance(llm_out.get("feasibility_notes"), list) and llm_out["feasibility_notes"]:
                    plan["feasibility_assessment"]["notes"] = [str(n).strip() for n in llm_out["feasibility_notes"] if str(n).strip()]
                    updated_any = True
                if isinstance(llm_out.get("content_pillars"), list) and llm_out["content_pillars"]:
                    valid_p = [
                        {"pillar": str(x.get("pillar", "")).strip(), "reason": str(x.get("reason", "Phù hợp mục tiêu chiến dịch")).strip()}
                        for x in llm_out["content_pillars"] if isinstance(x, dict) and str(x.get("pillar", "")).strip()
                    ]
                    if valid_p:
                        plan["content_pillars"] = valid_p
                        updated_any = True
                if isinstance(llm_out.get("risks_and_contingency"), list) and llm_out["risks_and_contingency"]:
                    valid_r = [
                        {
                            "risk": str(x.get("risk", "")).strip(),
                            "contingency": str(x.get("contingency", "")).strip(),
                            "reason": str(x.get("reason", "")).strip(),
                        }
                        for x in llm_out["risks_and_contingency"] if isinstance(x, dict) and str(x.get("risk", "")).strip()
                    ]
                    if valid_r:
                        plan["risks_and_contingency"] = valid_r
                        updated_any = True
                plan["llm_enhanced"] = updated_any
        except Exception as e:
            logger.warning(f"LLM nâng cao Campaign Plan thất bại (dùng kế hoạch chuẩn hóa): {e}")

    return plan
