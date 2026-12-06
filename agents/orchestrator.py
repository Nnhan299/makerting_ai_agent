"""
Bộ điều phối AgentOrchestrator v3.0 – Quản lý Pipeline Multi-Agent và Reflection Loop.
Nâng cấp cốt lõi:
1. Reflection Loop: Vòng lặp phản biện tự động giữa Agent 02 (Copywriter) và Agent 03 (Auditor).
   - Nếu compliance_score < 90 hoặc quality_score < 80, tự động gửi lỗi cho Agent 02 gọi `revise_post()` (tối đa 3 vòng).
   - Ghi nhận chi tiết lịch sử từng vòng (iteration_round, violations, suggestions) vào `audit_logs`.
2. Soft Delete: Không xóa cứng dữ liệu cũ, bảo toàn lịch sử bằng `is_deleted=TRUE` hoặc tăng `version`.
3. Phát tiến trình real-time đa kênh cho UI qua callback.
"""

import logging
import os
from typing import Dict, Any, Callable, List, Optional
from agents.market_intelligence import MarketIntelligenceAgent
from agents.campaign_copywriter import CampaignCopywriterAgent
from agents.brand_auditor import BrandComplianceAuditorAgent
from services.image_provider import image_manager, GraphicPosterAdapter
from database.crud import (
    get_campaign_by_id,
    get_brand_rule_by_id,
    update_campaign_status,
    create_posts_bulk,
    create_audit_logs_bulk,
    soft_delete_posts_by_campaign,
    get_campaign_strategy_by_campaign,
    get_market_report,
)

logger = logging.getLogger("AgentOrchestrator")


def enrich_brief_and_insights_from_db(
    conn,
    campaign_id: Optional[int],
    brand_rule_id: int = 1,
) -> tuple:
    """Helper dùng chung cho Orchestrator & API viết lại 1 bài theo phong cách: nạp đầy đủ brief, market report & strategy thật."""
    brief = dict(get_campaign_by_id(conn, campaign_id) or {}) if campaign_id else {}
    brand_rule = dict(get_brand_rule_by_id(conn, brand_rule_id) or {})
    if not brand_rule:
        brand_rule = {"id": brand_rule_id, "forbidden_words": "", "mandatory_keywords": "", "tone_of_voice": ""}

    insights: Dict[str, Any] = {}
    strat_rec = None
    linked_mr = None
    if campaign_id:
        try:
            strat_rec = get_campaign_strategy_by_campaign(conn, campaign_id)
            if strat_rec and strat_rec.get("market_report_id"):
                linked_mr = get_market_report(conn, int(strat_rec["market_report_id"]))
        except Exception:
            pass

    if linked_mr and isinstance(linked_mr.get("report"), dict):
        insights.update(linked_mr["report"])
    if linked_mr and isinstance(linked_mr.get("input_payload"), dict):
        mr_in = linked_mr["input_payload"]
        biz_in = mr_in.get("business") or {}
        prod_in = mr_in.get("product") or {}
        aud_in = mr_in.get("audience") or {}
        mkt_in = mr_in.get("market") or {}
        comps_in = mr_in.get("competitors") or []
        docs_in = mr_in.get("uploaded_docs") or []

        if biz_in.get("brand_name") or biz_in.get("name"):
            insights["brand_name"] = biz_in.get("brand_name") or biz_in.get("name")
        if biz_in.get("industry"):
            insights["industry"] = biz_in["industry"]
        if biz_in.get("target_market"):
            insights["target_market"] = biz_in["target_market"]
        if prod_in.get("name"):
            insights["product_name"] = prod_in["name"]
        if prod_in.get("category"):
            insights["category"] = prod_in["category"]
        if prod_in.get("ingredients_or_specs") or prod_in.get("description"):
            insights["product_specs"] = prod_in.get("ingredients_or_specs") or prod_in.get("description")
        if prod_in.get("benefits"):
            insights["benefits"] = prod_in["benefits"]
        if prod_in.get("price"):
            insights["price"] = prod_in["price"]
        if prod_in.get("pros"):
            insights["pros"] = prod_in["pros"]
        if prod_in.get("cons"):
            insights["cons"] = prod_in["cons"]
        if prod_in.get("usp") and not insights.get("usp"):
            insights["usp"] = prod_in["usp"]
        if aud_in.get("pain_points"):
            insights["pain_points"] = aud_in["pain_points"]
        if aud_in.get("buying_behavior"):
            insights["buying_behavior"] = aud_in["buying_behavior"]
        if aud_in.get("barriers"):
            insights["barriers"] = aud_in["barriers"]
        if isinstance(aud_in.get("personas"), list) and aud_in["personas"] and not insights.get("target_personas"):
            insights["target_personas"] = aud_in["personas"]
        if isinstance(comps_in, list) and comps_in:
            comp_bits = [
                f"{cp.get('competing_product') or cp.get('positioning') or 'Sản phẩm thị trường'} "
                f"(giá {cp.get('price') or 'N/A'}, hạn chế: {cp.get('weaknesses') or 'N/A'})"
                for cp in comps_in[:4] if isinstance(cp, dict) and cp.get("name")
            ]
            if comp_bits:
                insights["competitors_summary"] = "; ".join(comp_bits)
        if mkt_in.get("trends"):
            insights["market_trends"] = mkt_in["trends"]
        if isinstance(docs_in, list) and docs_in:
            doc_texts = [
                str(d.get("extracted_text") or d.get("text") or d.get("preview") or "").strip()
                for d in docs_in if isinstance(d, dict)
            ]
            joined = "\n".join(t for t in doc_texts if t)
            if joined:
                insights["source_doc_excerpt"] = joined[:1000]

    if strat_rec and isinstance(strat_rec.get("builder_payload"), dict):
        bpay = strat_rec["builder_payload"]
        basic_cfg = bpay.get("basic") or {}
        aud_cfg = bpay.get("audience") or {}
        creative_cfg = bpay.get("creative") or {}
        comp_cfg = bpay.get("compliance") or {}
        if basic_cfg.get("brand_name"):
            brief["brand_name"] = basic_cfg["brand_name"]
            if not insights.get("brand_name"):
                insights["brand_name"] = basic_cfg["brand_name"]
        if basic_cfg.get("description"):
            brief["description"] = basic_cfg["description"]
        if aud_cfg.get("summary"):
            insights["audience_summary"] = aud_cfg["summary"]
        for k_cre in ("big_idea", "slogan", "tone_of_voice", "visual_direction", "cta", "hashtags"):
            if creative_cfg.get(k_cre):
                brief[k_cre] = creative_cfg[k_cre]
        if creative_cfg.get("key_message"):
            insights["usp"] = creative_cfg["key_message"]
        if comp_cfg.get("allowed_claims"):
            brief["allowed_claims"] = comp_cfg["allowed_claims"]
        if comp_cfg.get("forbidden_words"):
            brief["forbidden_words"] = comp_cfg["forbidden_words"]
            base_forb = str(brand_rule.get("forbidden_words") or "").strip()
            extra = str(comp_cfg["forbidden_words"]).strip()
            if extra and extra not in base_forb:
                brand_rule["forbidden_words"] = f"{base_forb}, {extra}".strip(", ")
        if isinstance(bpay.get("channels"), list) and bpay["channels"]:
            brief["channel_plans"] = bpay["channels"]

    return brief, insights, brand_rule


class AgentOrchestrator:
    def __init__(self, llm_client, db_connection):
        self.llm_client = llm_client
        self.conn = db_connection
        self.agent1 = MarketIntelligenceAgent(llm_client)
        self.agent2 = CampaignCopywriterAgent(llm_client)
        self.agent3 = BrandComplianceAuditorAgent(llm_client)
        self.logs = []
        self.current_step = 0
        self.checkpoint = {}

    def log(self, msg: str):
        self.logs.append(msg)
        logger.info(msg)

    def run_pipeline(
        self,
        campaign_id: int,
        brand_rule_id: int,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        num_posts: int = 5,
        ad_style: str = "auto_mix",
    ) -> Dict[str, Any]:
        """
        Chạy Pipeline đầy đủ qua 3 Agent tuần tự kết hợp Reflection Loop.
        """
        self.logs = []
        self.checkpoint = {}

        # 1. Đọc dữ liệu từ DB
        brief = get_campaign_by_id(self.conn, campaign_id)
        if not brief:
            raise ValueError(f"Không tìm thấy chiến dịch ID {campaign_id}")

        brand_rule = get_brand_rule_by_id(self.conn, brand_rule_id)
        if not brand_rule:
            raise ValueError(f"Không tìm thấy bộ quy tắc thương hiệu ID {brand_rule_id}")

        # Phase 3B (v3.1): Đọc ngưỡng Reflection Loop từ cấu hình (mặc định 90/80, tối đa 3 vòng)
        compliance_threshold = float(os.getenv("REFLECTION_COMPLIANCE_THRESHOLD", "90.0"))
        quality_threshold = float(os.getenv("REFLECTION_QUALITY_THRESHOLD", "80.0"))
        max_rounds = int(os.getenv("REFLECTION_MAX_ROUNDS", "3"))

        # Phase 3B (v3.1): Tự động nạp Kế hoạch đã xác nhận (campaign_strategies) & Báo cáo Market Analysis nếu có
        # Chiến dịch cũ không có bản ghi campaign_strategies vẫn chạy 100% tương thích ngược như v3.0
        confirmed_strategy = None
        linked_market_report = None
        try:
            strat_rec = get_campaign_strategy_by_campaign(self.conn, campaign_id)
            if strat_rec and strat_rec.get("status") == "confirmed":
                confirmed_strategy = strat_rec
                if strat_rec.get("market_report_id"):
                    linked_market_report = get_market_report(self.conn, int(strat_rec["market_report_id"]))
                # Trộn ràng buộc tuân thủ (từ cấm / claim) của Campaign Builder vào brand_rule cục bộ
                comp_cfg = ((strat_rec.get("builder_payload") or {}).get("compliance") or {})
                extra_forb = str(comp_cfg.get("forbidden_words") or "").strip()
                if extra_forb:
                    brand_rule = dict(brand_rule)
                    base_forb = str(brand_rule.get("forbidden_words") or "").strip()
                    brand_rule["forbidden_words"] = f"{base_forb}, {extra_forb}".strip(", ")
                self.log(f"📌 Đã nạp kế hoạch chiến dịch đã xác nhận (strategy #{strat_rec.get('id')}) vào Orchestrator.")
        except Exception as e_st:
            logger.debug(f"Không nạp được campaign_strategy (tiếp tục chế độ v3.0): {e_st}")

        # 2. Cập nhật status campaign
        update_campaign_status(self.conn, campaign_id, "In-Progress")

        try:
            # === CHẠY AGENT 1: MARKET INTELLIGENCE ===
            self.current_step = 1
            if progress_callback:
                progress_callback(1, 4, "🔍 Agent 1: Đang phân tích thị trường & bóc tách thông số kỹ thuật...")
            self.log("=== BẮT ĐẦU AGENT 1: Market Intelligence ===")

            if linked_market_report and isinstance(linked_market_report.get("report"), dict):
                insights = dict(linked_market_report["report"])
                # Trích đầy đủ dữ liệu gốc thật từ form 6 bước (input_payload) để Agent 2 viết cực sát thực tế
                mr_in = linked_market_report.get("input_payload") or {}
                biz_in = mr_in.get("business") or {}
                prod_in = mr_in.get("product") or {}
                aud_in = mr_in.get("audience") or {}
                mkt_in = mr_in.get("market") or {}
                comps_in = mr_in.get("competitors") or []
                docs_in = mr_in.get("uploaded_docs") or []

                if biz_in.get("brand_name") or biz_in.get("name"):
                    insights["brand_name"] = biz_in.get("brand_name") or biz_in.get("name")
                if biz_in.get("industry"):
                    insights["industry"] = biz_in["industry"]
                if biz_in.get("target_market"):
                    insights["target_market"] = biz_in["target_market"]
                if prod_in.get("name"):
                    insights["product_name"] = prod_in["name"]
                if prod_in.get("category"):
                    insights["category"] = prod_in["category"]
                if prod_in.get("ingredients_or_specs") or prod_in.get("description"):
                    insights["product_specs"] = prod_in.get("ingredients_or_specs") or prod_in.get("description")
                if prod_in.get("benefits"):
                    insights["benefits"] = prod_in["benefits"]
                if prod_in.get("price"):
                    insights["price"] = prod_in["price"]
                if prod_in.get("pros"):
                    insights["pros"] = prod_in["pros"]
                if prod_in.get("cons"):
                    insights["cons"] = prod_in["cons"]
                if prod_in.get("usp") and not insights.get("usp"):
                    insights["usp"] = prod_in["usp"]
                if aud_in.get("pain_points"):
                    insights["pain_points"] = aud_in["pain_points"]
                if aud_in.get("buying_behavior"):
                    insights["buying_behavior"] = aud_in["buying_behavior"]
                if aud_in.get("barriers"):
                    insights["barriers"] = aud_in["barriers"]
                if isinstance(aud_in.get("personas"), list) and aud_in["personas"] and not insights.get("target_personas"):
                    insights["target_personas"] = aud_in["personas"]
                if isinstance(comps_in, list) and comps_in:
                    comp_bits = []
                    for cp in comps_in[:4]:
                        if isinstance(cp, dict) and cp.get("name"):
                            comp_bits.append(
                                f"{cp.get('competing_product') or cp.get('positioning') or 'Sản phẩm thị trường'} "
                                f"(giá {cp.get('price') or 'N/A'}, hạn chế: {cp.get('weaknesses') or 'N/A'})"
                            )
                    if comp_bits:
                        insights["competitors_summary"] = "; ".join(comp_bits)
                if mkt_in.get("trends"):
                    insights["market_trends"] = mkt_in["trends"]
                if isinstance(docs_in, list) and docs_in:
                    doc_texts = [
                        str(d.get("extracted_text") or d.get("text") or d.get("preview") or "").strip()
                        for d in docs_in if isinstance(d, dict)
                    ]
                    joined_docs = "\n".join(t for t in doc_texts if t)
                    if joined_docs:
                        insights["source_doc_excerpt"] = joined_docs[:1200]
                self.log(f"✅ Đã tái sử dụng báo cáo Market Analysis có nguồn (#{linked_market_report.get('id')}).")
            else:
                insights = self.agent1.execute(brief)

            # Bổ sung định hướng từ kế hoạch đã xác nhận (content pillars, key message, sáng tạo, kênh, tuân thủ) vào insights & brief
            if confirmed_strategy:
                cplan = confirmed_strategy.get("confirmed_plan") or confirmed_strategy.get("ai_plan") or {}
                bpay = confirmed_strategy.get("builder_payload") or {}
                basic_cfg = bpay.get("basic") or {}
                aud_cfg = bpay.get("audience") or {}
                creative_cfg = bpay.get("creative") or {}
                comp_cfg = bpay.get("compliance") or {}

                pillars = [
                    p.get("pillar") if isinstance(p, dict) else str(p)
                    for p in (cplan.get("content_pillars") or creative_cfg.get("content_pillars") or [])
                    if (p.get("pillar") if isinstance(p, dict) else str(p))
                ]
                if pillars:
                    insights["recommended_angles"] = pillars
                    insights["communication_angles"] = pillars
                if creative_cfg.get("key_message"):
                    insights["usp"] = creative_cfg["key_message"]
                if cplan.get("overall_strategy", {}).get("summary"):
                    insights["market_summary"] = cplan["overall_strategy"]["summary"]
                if basic_cfg.get("brand_name") and not insights.get("brand_name"):
                    insights["brand_name"] = basic_cfg["brand_name"]
                if aud_cfg.get("summary"):
                    insights["audience_summary"] = aud_cfg["summary"]
                if isinstance(aud_cfg.get("selected_personas"), list) and aud_cfg["selected_personas"]:
                    insights["target_personas"] = aud_cfg["selected_personas"]

                brief = dict(brief)
                brief["confirmed_plan"] = cplan
                if basic_cfg.get("brand_name"):
                    brief["brand_name"] = basic_cfg["brand_name"]
                if basic_cfg.get("description"):
                    brief["description"] = basic_cfg["description"]
                for k_cre in ("big_idea", "slogan", "tone_of_voice", "visual_direction", "cta", "hashtags"):
                    if creative_cfg.get(k_cre):
                        brief[k_cre] = creative_cfg[k_cre]
                if comp_cfg.get("allowed_claims"):
                    brief["allowed_claims"] = comp_cfg["allowed_claims"]
                if comp_cfg.get("forbidden_words"):
                    brief["forbidden_words"] = comp_cfg["forbidden_words"]
                if isinstance(bpay.get("channels"), list) and bpay["channels"]:
                    brief["channel_plans"] = bpay["channels"]
                ch_names = [
                    c.get("channel") for c in (bpay.get("channels") or [])
                    if isinstance(c, dict) and c.get("channel")
                ]
                if ch_names:
                    brief["channels"] = ", ".join(ch_names)

            self.checkpoint["agent1_output"] = insights
            self.log("✅ Agent 1 hoàn thành thành công!")

            # === CHẠY AGENT 2: CONTENT PLANNER & PER-POST WRITER ===
            self.current_step = 2
            if progress_callback:
                progress_callback(2, 4, f"✍️ Agent 2: Đang lập kế hoạch và sáng tạo {num_posts} bài viết cá nhân hóa...")
            self.log("=== BẮT ĐẦU AGENT 2: Campaign Copywriter (Per-Post) ===")

            input_agent2 = {
                "brief": brief,
                "insights": insights,
                "brand_rule": brand_rule,
                "num_posts": num_posts,
                "ad_style": (ad_style or "auto_mix").strip().lower(),
            }
            copywriter_output = self.agent2.execute(input_agent2)
            self.checkpoint["agent2_output"] = copywriter_output
            initial_posts = copywriter_output.get("posts", [])

            # Gán ảnh minh họa tự động
            try:
                from utils.media_manager import auto_assign_images
                initial_posts = auto_assign_images(initial_posts, brief.get("product_name", ""))
            except Exception as e_media:
                logger.warning(f"Lỗi tự động gán media: {e_media}")

            self.log(f"✅ Agent 2 hoàn thành khởi tạo {len(initial_posts)} bài viết.")

            # === BƯỚC 3: REFLECTION LOOP (PHẢN BIỆN TỰ ĐỘNG AGENT 02 <-> AGENT 03) ===
            self.current_step = 3
            if progress_callback:
                progress_callback(3, 4, "🛡️ Agent 3 ↔ Agent 2: Bắt đầu Reflection Loop (Phản biện & Tự hoàn thiện)...")
            self.log("=== BẮT ĐẦU REFLECTION LOOP: Agent 2 ↔ Agent 3 ===")

            final_posts = []
            all_audit_logs_data = []

            for post_idx, raw_post in enumerate(initial_posts, 1):
                current_post = dict(raw_post)
                round_num = 1
                post_iterations = []

                while round_num <= max_rounds:
                    self.log(f"Kiểm duyệt Bài {post_idx} - Vòng {round_num}/{max_rounds}...")
                    audit_res = self.agent3.audit_single_post(current_post, brand_rule)
                    comp_score = audit_res.get("compliance_score", 100.0)
                    qual_score = audit_res.get("quality_score", 85.0)
                    violations = audit_res.get("violations", [])
                    suggestions = audit_res.get("suggestions", "")

                    iteration_info = {
                        "round": round_num,
                        "compliance_score": comp_score,
                        "quality_score": qual_score,
                        "violations": violations,
                        "suggestions": suggestions
                    }
                    post_iterations.append(iteration_info)

                    # Kiểm tra ngưỡng đạt chuẩn đọc từ cấu hình (mặc định Compliance >= 90 và Quality >= 80)
                    if comp_score >= compliance_threshold and qual_score >= quality_threshold:
                        self.log(f"✨ Bài {post_idx} ĐẠT CHUẨN tại Vòng {round_num}! (Compliance: {comp_score}, Quality: {qual_score})")
                        break

                    if round_num < max_rounds:
                        self.log(f"⚠️ Bài {post_idx} chưa đạt chuẩn (Compliance: {comp_score}, Quality: {qual_score}). Gửi Agent 2 tự viết lại...")
                        current_post = self.agent2.revise_post(
                            post=current_post,
                            violations=violations,
                            suggestions=suggestions,
                            brand_rule=brand_rule,
                            brief=brief,
                            insights=insights,
                        )
                        round_num += 1
                    else:
                        self.log(f"ℹ️ Bài {post_idx} đã hoàn tất tối đa 3 vòng thẩm định.")
                        break

                current_post["iteration_logs"] = post_iterations
                current_post["final_compliance_score"] = post_iterations[-1]["compliance_score"]
                current_post["final_quality_score"] = post_iterations[-1]["quality_score"]
                final_posts.append(current_post)

            # === BƯỚC 4: LƯU TRỮ VÀO DATABASE BẰNG SOFT DELETE ===
            self.current_step = 4
            if progress_callback:
                progress_callback(4, 4, "💾 Đang lưu trữ bài viết và lịch sử thẩm định vào CSDL...")

            # Ẩn mềm các bài viết cũ của chiến dịch thay vì xóa cứng
            try:
                soft_delete_posts_by_campaign(self.conn, campaign_id)
            except Exception as e_del:
                logger.warning(f"Lỗi soft delete: {e_del}")

            posts_to_insert = []
            for p_idx, post in enumerate(final_posts):
                media_url = post.get("media_url")
                if not media_url:
                    try:
                        # Dùng kiến trúc Phase 1 ImageGenerationManager (ưu tiên AI nếu bật AUTO_AI_IMAGE_IN_PIPELINE=1,
                        # ngược lại xuất poster đồ họa trung thực qua GraphicPosterAdapter thay vì module v3.0 cũ)
                        use_ai_auto = os.getenv("AUTO_AI_IMAGE_IN_PIPELINE") == "1" and os.getenv("TESTING") != "1"
                        img_opts = {
                            "product_name": brief.get("product_name") or brief.get("name") or "AuraAI Brand",
                            "slogan_text": (post.get("title") or post.get("content", "")[:70]).strip(),
                            "badge_text": post.get("stage", "Launch"),
                            "cta_text": post.get("channel", "Facebook"),
                            "aspect_ratio": "1:1",
                            "seed_index": p_idx,
                            "include_text": not use_ai_auto,
                            "allow_local_fallback": True,
                        }
                        if use_ai_auto:
                            vlist = image_manager.generate_image_variants(img_opts, variants_count=1, provider_name="auto")
                            media_url = vlist[0].get("image_url") if vlist else None
                        else:
                            gres = GraphicPosterAdapter().generate(img_opts)
                            media_url = gres.get("image_url")
                    except Exception as e_img:
                        logger.warning(f"Lỗi sinh ảnh visual bài {p_idx + 1}: {e_img}")
                posts_to_insert.append({
                    "campaign_id": campaign_id,
                    "stage": post.get("stage", "Launch"),
                    "channel": post.get("channel", "Facebook"),
                    "format": post.get("format") or "text_post",
                    "post_kind": post.get("post_kind") or ("paid_ad" if (post.get("ad_meta") or {}).get("is_sponsored") else "organic"),
                    "title": post.get("title", ""),
                    "hook": post.get("hook") or "",
                    "content": post.get("content", ""),
                    "hashtags": post.get("hashtags", []),
                    "ad_meta": post.get("ad_meta") if isinstance(post.get("ad_meta"), dict) else {},
                    "scheduled_date": post.get("scheduled_date", brief.get("start_date")),
                    "media_url": media_url
                })

            created_post_ids = create_posts_bulk(self.conn, posts_to_insert)

            # Ghi nhận audit logs chi tiết cho từng bài theo vòng cuối cùng
            audit_logs_to_insert = []
            for idx, post_id in enumerate(created_post_ids):
                p_item = final_posts[idx] if idx < len(final_posts) else {}
                last_iter = p_item.get("iteration_logs", [{}])[-1] if p_item.get("iteration_logs") else {}

                audit_logs_to_insert.append({
                    "post_id": post_id,
                    "rule_id": brand_rule_id,
                    "compliance_score": last_iter.get("compliance_score", 100.0),
                    "quality_score": last_iter.get("quality_score", 85.0),
                    "violations_json": last_iter.get("violations", []),
                    "suggestions": last_iter.get("suggestions", ""),
                    "iteration_round": last_iter.get("round", 1)
                })

            if audit_logs_to_insert:
                create_audit_logs_bulk(self.conn, audit_logs_to_insert)

            # Cập nhật trạng thái chiến dịch hoàn tất
            update_campaign_status(self.conn, campaign_id, "Approved")

            # Tính điểm trung bình tổng
            avg_comp = sum(p.get("final_compliance_score", 100.0) for p in final_posts) / max(len(final_posts), 1)
            avg_qual = sum(p.get("final_quality_score", 85.0) for p in final_posts) / max(len(final_posts), 1)

            final_result = {
                "insights": insights,
                "posts": final_posts,
                "content_strategy_summary": copywriter_output.get("content_strategy_summary", ""),
                "audit_report": {
                    "overall_score": round(avg_comp, 1),
                    "overall_compliance_score": round(avg_comp, 1),
                    "overall_quality_score": round(avg_qual, 1),
                    "total_violations": sum(len(p.get("iteration_logs", [{}])[-1].get("violations", [])) for p in final_posts),
                    "audited_posts": [p.get("iteration_logs", [{}])[-1] for p in final_posts]
                },
                "total_posts": len(final_posts),
                "overall_score": round(avg_comp, 1),
                "overall_quality_score": round(avg_qual, 1),
                "logs": self.get_all_logs()
            }
            self.log(f"🎉 Pipeline hoàn thành xuất sắc! Điểm tuân thủ trung bình: {avg_comp:.1f}, Điểm chất lượng: {avg_qual:.1f}")
            return final_result

        except Exception as e:
            self.log(f"❌ Lỗi Pipeline tại bước {self.current_step}: {e}")
            update_campaign_status(self.conn, campaign_id, "Draft")
            raise e

    def get_all_logs(self) -> list:
        return self.logs + self.agent1.logs + self.agent2.logs + self.agent3.logs
