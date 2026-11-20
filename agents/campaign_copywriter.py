"""
Agent 2: Content Planner & Per-Post Writer (AuraAI v3.0).
Kiến trúc tách rời chuyên sâu:
1. `plan_content_angles`: Lập kế hoạch từng góc độ bài viết độc lập (storytelling, teardown, myth-busting, value comparison, review script).
2. `generate_single_post`: Tạo từng bài viết riêng rẽ, tích hợp Dynamic Few-Shot RAG từ `search_brand_memory()`.
3. `revise_post`: Viết lại và khắc phục lỗi vi phạm dựa trên phản hồi của Agent 03 trong Reflection Loop.
4. Áp dụng quy tắc nghiêm ngặt chống văn mẫu AI sáo rỗng.
"""

import os
import json
import logging
from typing import Dict, Any, Tuple, List, Optional
from datetime import datetime, timedelta

from agents.base_agent import BaseAgent
from utils.json_parser import validate_agent2_output
from services.vector_memory import search_brand_memory

logger = logging.getLogger("CampaignCopywriterAgent")

ANTI_AI_PROMPT_INSTRUCTIONS = """
QUY TẮC BẮT BUỘC CHỐNG VĂN MẪU AI (ANTI-AI CLICHÉ RULES):
1. CẤM TUYỆT ĐỐI mở đầu bằng các cụm từ sáo rỗng: "Trong kỷ nguyên số...", "Khám phá ngay...", "Bạn có biết...", "Chào mừng bạn đến với...", "Hãy cùng chúng tôi...".
2. BẮT BUỘC 2 dòng đầu tiên phải là HOOK trực diện: một con số bất ngờ, một tình huống oái oăm người dùng từng gặp, hoặc một sự thật thẳng thắn.
3. Sử dụng thông số kỹ thuật thật từ bước phân tích thị trường, không viết chung chung vô thưởng vô phạt.
4. Giọng điệu chân thực theo từng kênh:
   - Facebook/Fanpage: Thân thiện, thảo luận, tương tác người thật, dùng icon hợp lý, ngắt dòng thoáng mắt.
   - YouTube/Reels Video Script: Kịch bản phân cảnh thoại ngắn, nhịp điệu nhanh, thu hút chú ý trong 3 giây đầu.
   - TikTok/Instagram: Trẻ trung, bắt trend, ngắn gọn, súc tích.
"""


class CampaignCopywriterAgent(BaseAgent):
    def __init__(self, llm_client):
        super().__init__(
            name="Campaign Copywriter Agent",
            llm_client=llm_client,
            system_prompt_path="prompts/agent2_system.txt"
        )

    def plan_content_angles(self, brief: Dict[str, Any], insights: Dict[str, Any], num_posts: int = 5) -> List[Dict[str, Any]]:
        """
        Bước 1: Lập kế hoạch chiến lược phân bổ góc bài viết riêng biệt.
        """
        self.log(f"Đang lập kế hoạch góc nội dung cho {num_posts} bài viết...")
        channels_str = brief.get("channels", "Facebook")
        channels = [c.strip() for c in channels_str.split(",") if c.strip()] or ["Facebook"]

        prompt = (
            "Bạn là Giám đốc Sáng tạo Nội dung (Creative Director). Dựa trên thông tin chiến dịch:\n"
            f"- Tên chiến dịch: {brief.get('name')}\n"
            f"- Sản phẩm: {brief.get('product_name')}\n"
            f"- Kênh phân phối: {channels_str}\n"
            f"- USP: {insights.get('usp')}\n"
            f"- Thông số sản phẩm: {insights.get('product_specs')}\n"
            f"- Nỗi đau khách hàng: {insights.get('pain_points')}\n"
            f"- Góc truyền thông gợi ý: {insights.get('recommended_angles') or insights.get('communication_angles')}\n\n"
            f"Hãy lên kế hoạch chính xác {num_posts} góc tiếp cận nội dung hoàn toàn khác biệt nhau (không trùng lặp ý).\n"
            "Mỗi góc bài viết thuộc một trong các định dạng sau:\n"
            "1. Kể chuyện tình huống thực tế (Situational Storytelling)\n"
            "2. Bóc tách thông số kỹ thuật chuyên sâu (Spec Teardown)\n"
            "3. Giải đáp hiểu lầm phổ biến của người tiêu dùng (Myth-Busting)\n"
            "4. So sánh giá trị với giải pháp truyền thống (Value Comparison)\n"
            "5. Kịch bản video review ngắn / bóc hộp (Short Review Script)\n\n"
            "BẮT BUỘC trả về JSON danh sách các góc bài viết theo format:\n"
            "{\n"
            '  "content_strategy_summary": "Tóm tắt chiến lược phân bổ phễu và góc tiếp cận",\n'
            '  "angles": [\n'
            '    {"angle_name": "...", "stage": "Teaser/Launch/CTA", "channel": "...", "angle_type": "...", "key_message": "...", "hook_idea": "..."}\n'
            "  ]\n"
            "}"
        )

        try:
            resp = self.llm_client.generate(prompt=prompt, system_instruction=self.system_prompt)
            if isinstance(resp, dict) and "angles" in resp:
                angles = resp.get("angles", [])
                if len(angles) >= 1:
                    return angles[:num_posts]
        except Exception as e:
            self.log(f"Lỗi khi lập kế hoạch angles bằng LLM: {e}, chuyển sang fallback chuẩn hóa.")

        # Fallback kế hoạch angles mặc định chuẩn hóa theo ngành hàng
        stages = ["Teaser", "Launch", "Launch", "CTA", "CTA"]
        types = [
            "Kể chuyện tình huống thực tế",
            "Bóc tách thông số kỹ thuật",
            "Giải đáp hiểu lầm người dùng",
            "So sánh giá trị thực tế",
            "Kịch bản trải nghiệm ngắn"
        ]
        fallback_angles = []
        for i in range(min(num_posts, 5)):
            ch = channels[i % len(channels)]
            fallback_angles.append({
                "angle_name": f"Góc {i+1}: {types[i]}",
                "stage": stages[i],
                "channel": ch,
                "angle_type": types[i],
                "key_message": f"Truyền tải ưu thế vượt trội của {brief.get('product_name')} về {insights.get('usp', 'chất lượng')}",
                "hook_idea": f"Giải quyết trực tiếp vấn đề: {insights.get('pain_points', ['Nhu cầu thị trường'])[0] if isinstance(insights.get('pain_points'), list) and insights.get('pain_points') else 'trải nghiệm người dùng'}"
            })
        return fallback_angles

    def generate_single_post(
        self,
        angle: Dict[str, Any],
        brief: Dict[str, Any],
        channel: str,
        scheduled_date: str = "",
        brand_id: str = "default",
        few_shot_examples: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Bước 2: Sáng tạo một bài viết đơn lẻ với Dynamic Few-Shot RAG từ brand_memory.
        """
        # 1. Truy vấn RAG lấy mẫu học hỏi nếu chưa truyền vào
        if few_shot_examples is None:
            try:
                human_edits = search_brand_memory(brand_id=brand_id, query=angle.get("key_message", ""), channel=channel, memory_type="human_edit", top_k=3)
                top_posts = search_brand_memory(brand_id=brand_id, query=angle.get("key_message", ""), channel=channel, memory_type="top_performing", top_k=2)
                few_shot_examples = human_edits + top_posts
            except Exception as e_rag:
                logger.debug(f"Không thể truy vấn memory RAG: {e_rag}")
                few_shot_examples = []

        # 2. Xây dựng khối Few-Shot
        few_shot_prompt = ""
        if few_shot_examples:
            few_shot_prompt = "\n=== CÁC BÀI VIẾT MẪU ĐƯỢC ĐÁNH GIÁ CAO VÀ DUYỆT BỞI CHUYÊN GIA (HỌC THEO STYLE NÀY) ===\n"
            for idx, ex in enumerate(few_shot_examples[:3], 1):
                few_shot_prompt += f"--- Ví dụ mẫu {idx} ({ex.get('memory_type', 'mẫu chuẩn')}) ---\n"
                if ex.get("feedback_note"):
                    few_shot_prompt += f"Ghi chú kinh nghiệm: {ex.get('feedback_note')}\n"
                few_shot_prompt += f"Nội dung đạt chuẩn: {ex.get('improved_text')}\n\n"

        prompt = (
            f"Hãy sáng tạo MỘT bài viết Marketing đỉnh cao cho chiến dịch '{brief.get('name')}':\n"
            f"- Sản phẩm: {brief.get('product_name')}\n"
            f"- Kênh đăng: {channel}\n"
            f"- Giai đoạn: {angle.get('stage', 'Launch')}\n"
            f"- Định dạng góc độ: {angle.get('angle_type', 'Thông điệp chính')}\n"
            f"- Thông điệp cốt lõi: {angle.get('key_message')}\n"
            f"- Ý tưởng Hook: {angle.get('hook_idea')}\n"
            f"{ANTI_AI_PROMPT_INSTRUCTIONS}\n"
            f"{few_shot_prompt}\n"
            "BẮT BUỘC TRẢ VỀ JSON theo cấu trúc:\n"
            "{\n"
            '  "title": "Tiêu đề cuốn hút có chứa hook",\n'
            '  "content": "Toàn bộ bài viết hoàn chỉnh (có hook 2 dòng đầu, thân bài với số liệu/dẫn chứng, lời kêu gọi hành động)",\n'
            '  "stage": "' + str(angle.get("stage", "Launch")) + '",\n'
            '  "channel": "' + str(channel) + '",\n'
            '  "hashtags": ["#Hashtag1", "#Hashtag2", "#Hashtag3"]\n'
            "}"
        )

        try:
            resp = self.llm_client.generate(prompt=prompt, system_instruction=self.system_prompt)
            if isinstance(resp, dict) and resp.get("content"):
                post = {
                    "stage": resp.get("stage", angle.get("stage", "Launch")),
                    "channel": channel,
                    "title": resp.get("title", f"Khám phá {brief.get('product_name')}"),
                    "content": resp.get("content", ""),
                    "hashtags": resp.get("hashtags", [f"#{brief.get('product_name', 'Tech').replace(' ', '')}"]),
                    "scheduled_date": scheduled_date or brief.get("start_date", "")
                }
                return post
        except Exception as e:
            logger.warning(f"Lỗi khi sinh post bằng LLM: {e}")

        # Fallback post chất lượng cao không văn mẫu
        prod = brief.get("product_name", "Sản phẩm")
        hook = angle.get("hook_idea") or f"3 điểm khác biệt của {prod} khiến thị trường phải chú ý"
        return {
            "stage": angle.get("stage", "Launch"),
            "channel": channel,
            "title": f"{hook[:60]}",
            "content": f"{hook}\n\nThực tế cho thấy hầu hết người dùng đều đang gặp khó khăn với các giải pháp hiện hành. {prod} được thiết kế với tiêu chuẩn kỹ thuật tối ưu hóa giúp tiết kiệm chi phí và nâng tầm trải nghiệm.\n\nNhắn tin ngay để nhận tư vấn chi tiết từ chuyên gia!",
            "hashtags": [f"#{prod.replace(' ', '')}", "#MarketingAI", "#AuraAI"],
            "scheduled_date": scheduled_date or brief.get("start_date", "")
        }

    def revise_post(
        self,
        post: Dict[str, Any],
        violations: List[Dict[str, Any]],
        suggestions: str,
        brand_rule: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Bước 3: Viết lại bài viết khi Agent 03 phát hiện lỗi trong Reflection Loop.
        """
        self.log(f"Đang sửa đổi bài viết theo phản hồi của Brand Auditor ({len(violations)} lỗi)...")
        violations_text = ""
        for v in violations:
            violations_text += f"- Điều khoản: {v.get('article_code', 'Nội quy thương hiệu')} | Lỗi: {v.get('offending_text', v.get('violation_type', 'Vi phạm'))} | Gợi ý sửa: {v.get('suggested_fix', v.get('suggestion', ''))}\n"

        prompt = (
            "Bài viết sau đây đã bị Bộ phận Pháp chế & Kiểm duyệt Thương hiệu (Agent 03) từ chối vì có vi phạm:\n\n"
            f"=== BÀI VIẾT HIỆN TẠI ===\n"
            f"Tiêu đề: {post.get('title')}\n"
            f"Nội dung:\n{post.get('content')}\n\n"
            f"=== DANH SÁCH LỖI VÀ ĐIỀU KHOẢN VI PHẠM ===\n{violations_text}\n"
            f"Gợi ý sửa đổi tổng quát: {suggestions}\n\n"
            f"=== QUY TẮC THƯƠNG HIỆU ===\n"
            f"- Từ cấm kỵ: {brand_rule.get('forbidden_words')}\n"
            f"- Từ bắt buộc: {brand_rule.get('mandatory_keywords')}\n"
            f"- Tone giọng: {brand_rule.get('tone_of_voice')}\n\n"
            f"{ANTI_AI_PROMPT_INSTRUCTIONS}\n\n"
            "NHIỆM VỤ: Hãy viết lại toàn bộ bài viết này sao cho:\n"
            "1. KHẮC PHỤC TRIỆT ĐỂ tất cả các lỗi vi phạm và từ cấm ở trên.\n"
            "2. Giữ trọn vẹn thông điệp bán hàng sắc bén và độ hấp dẫn của Hook.\n"
            "3. Tuyệt đối không dùng văn mẫu AI sáo rỗng.\n\n"
            "BẮT BUỘC trả về JSON:\n"
            "{\n"
            '  "title": "Tiêu đề đã sửa",\n'
            '  "content": "Nội dung bài viết mới đã chuẩn hóa 100% tuân thủ",\n'
            '  "stage": "' + str(post.get("stage", "Launch")) + '",\n'
            '  "channel": "' + str(post.get("channel", "Facebook")) + '",\n'
            '  "hashtags": ' + json.dumps(post.get("hashtags", [])) + '\n'
            "}"
        )

        try:
            resp = self.llm_client.generate(prompt=prompt, system_instruction=self.system_prompt)
            if isinstance(resp, dict) and resp.get("content"):
                revised = dict(post)
                revised["title"] = resp.get("title", post.get("title"))
                revised["content"] = resp.get("content", post.get("content"))
                if resp.get("hashtags"):
                    revised["hashtags"] = resp.get("hashtags")
                return revised
        except Exception as e:
            logger.warning(f"Lỗi khi viết lại post bằng LLM: {e}")

        # Fallback sửa bài bằng cách thay thế các cụm từ cấm
        clean_content = post.get("content", "")
        for v in violations:
            bad_word = v.get("offending_text") or v.get("violation_type")
            fix = v.get("suggested_fix") or "chất lượng cao"
            if bad_word and bad_word in clean_content:
                clean_content = clean_content.replace(bad_word, fix)

        revised = dict(post)
        revised["content"] = clean_content
        return revised

    def build_user_prompt(self, input_data: Dict[str, Any]) -> str:
        """Tương thích với base flow v2.4."""
        brief = input_data.get("brief", {})
        insights = input_data.get("insights", {})

        return (
            "Dựa trên phân tích thị trường từ Agent 1:\n"
            f"- Target Persona: {insights.get('target_persona') or insights.get('target_personas')}\n"
            f"- Pain Points: {insights.get('pain_points')}\n"
            f"- USP: {insights.get('usp')}\n"
            f"- Các góc tiếp cận: {insights.get('communication_angles') or insights.get('recommended_angles')}\n\n"
            f"Chiến dịch: {brief.get('name')} | Sản phẩm: {brief.get('product_name')} | Kênh: {brief.get('channels')}\n\n"
            "Hãy sáng tạo danh sách bài viết phân bổ theo phễu 3 giai đoạn (Teaser -> Launch -> CTA). "
            f"{ANTI_AI_PROMPT_INSTRUCTIONS}\n"
            "BẮT BUỘC trả về chuẩn JSON có key 'posts' và 'content_strategy_summary'."
        )

    def execute(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Thực thi quy trình Per-Post Generation với Dynamic Few-Shot RAG.
        """
        brief = input_data.get("brief", {})
        insights = input_data.get("insights", {})
        num_posts = input_data.get("num_posts", 5)

        self.log(f"Bắt đầu Per-Post Content Engine cho chiến dịch: {brief.get('name')}")

        # 1. Lập kế hoạch angles riêng biệt
        angles = self.plan_content_angles(brief, insights, num_posts=num_posts)
        self.log(f"Đã lập kế hoạch thành công {len(angles)} góc bài viết độc lập.")

        # 2. Sinh từng bài viết riêng rẽ
        posts = []
        start_date_str = brief.get("start_date", "")
        try:
            start_dt = datetime.strptime(start_date_str, "%Y-%m-%d")
        except Exception:
            start_dt = datetime.now()

        for idx, angle in enumerate(angles):
            channel = angle.get("channel", "Facebook")
            post_date = (start_dt + timedelta(days=idx * 2)).strftime("%Y-%m-%d")
            self.log(f"Đang sinh bài {idx + 1}/{len(angles)} - Kênh: {channel} - Góc: {angle.get('angle_name', angle.get('angle_type'))}")
            
            post = self.generate_single_post(
                angle=angle,
                brief=brief,
                channel=channel,
                scheduled_date=post_date,
                brand_id=str(brief.get("id", "default"))
            )
            posts.append(post)

        output = {
            "content_strategy_summary": f"Chiến lược {len(posts)} bài viết đa góc độ từ Teaser đến CTA, cá nhân hóa theo từng kênh và loại bỏ hoàn toàn văn mẫu AI.",
            "posts": posts
        }

        valid, err = self.validate_output(output)
        if not valid:
            self.log(f"Cảnh báo validate output Agent 2: {err}")

        return output

    def validate_output(self, output: Dict[str, Any]) -> Tuple[bool, str]:
        return validate_agent2_output(output)
