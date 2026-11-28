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
        num_posts: int = 5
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
                self.log(f"✅ Đã tái sử dụng báo cáo Market Analysis có nguồn (#{linked_market_report.get('id')}).")
            else:
                insights = self.agent1.execute(brief)

            # Bổ sung định hướng từ kế hoạch đã xác nhận (content pillars, key message, kênh) vào insights & brief
            if confirmed_strategy:
                cplan = confirmed_strategy.get("confirmed_plan") or confirmed_strategy.get("ai_plan") or {}
                bpay = confirmed_strategy.get("builder_payload") or {}
                pillars = [
                    p.get("pillar") if isinstance(p, dict) else str(p)
                    for p in (cplan.get("content_pillars") or [])
                    if (p.get("pillar") if isinstance(p, dict) else str(p))
                ]
                if pillars:
                    insights["recommended_angles"] = pillars
                    insights["communication_angles"] = pillars
                creative_cfg = bpay.get("creative") or {}
                if creative_cfg.get("key_message"):
                    insights["usp"] = creative_cfg["key_message"]
                if cplan.get("overall_strategy", {}).get("summary"):
                    insights["market_summary"] = cplan["overall_strategy"]["summary"]
                brief = dict(brief)
                brief["confirmed_plan"] = cplan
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

            input_agent2 = {"brief": brief, "insights": insights, "num_posts": num_posts}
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
                            brand_rule=brand_rule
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
                    "title": post.get("title", ""),
                    "content": post.get("content", ""),
                    "hashtags": post.get("hashtags", []),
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
