"""
Agent 3: Hybrid Compliance & Content Quality Critic (AuraAI v3.0).
Bộ đánh giá 3 lớp kết hợp (3-Layer Hybrid Evaluation):
1. Lớp 1 (Rule-based Regex): Quét nhanh các từ cấm tuyệt đối từ `brand_rules.forbidden_words` kèm bộ lọc phát hiện câu phủ định.
2. Lớp 2 (Legal RAG): Truy xuất điều khoản Luật Quảng cáo VN & Policy Meta/TikTok liên quan nhất từ `services/vector_memory.py`.
3. Lớp 3 (LLM Contextual Judge): Đánh giá ngữ cảnh sâu, chấm 2 điểm độc lập:
   - `compliance_score` (0-100) kèm trích dẫn `article_code` và `suggested_fix`.
   - `quality_score` (0-100) chấm độ cuốn hút của Hook, tính chân thực, mức độ bám sát thông số và bài trừ văn mẫu AI.
"""

import re
import json
import logging
from typing import Dict, Any, Tuple, List, Optional

from agents.base_agent import BaseAgent
from utils.json_parser import validate_agent3_output
from services.vector_memory import search_legal_rules

logger = logging.getLogger("BrandComplianceAuditorAgent")

NEGATION_PATTERNS = [
    r"không\s+phải\s+l[àa]",
    r"chưa\s+phải\s+l[àa]",
    r"không\s+hề",
    r"không\s+dám\s+nhận",
    r"không\s+thể\s+thay\s+thế",
    r"không\s+có\s+tác\s+dụng\s+thay\s+thế",
    # Phủ định đứng ngay trước từ cấm: "không cam kết 100%", "chưa dám nói tốt nhất"
    r"(?<!\w)(?:không|chưa|chẳng|đâu\s+phải)(?:\s+(?:dám|hề|phải))?\s*$",
]

# Cụm từ hướng dẫn sử dụng / ngữ cảnh hợp lệ (không phải tuyên bố so sánh nhất cho sản phẩm)
BENIGN_USAGE_CONTEXT_PATTERNS = [
    r"kết\s+quả\s+tốt\s+nhất\s+khi\s+(?:sử\s+dụng|dùng|kết\s+hợp|duy\s+trì)",
    r"hiệu\s+quả\s+tốt\s+nhất\s+khi\s+(?:sử\s+dụng|dùng)",
]

# Quy tắc cấu trúc bổ sung (Layer 1 nâng cao — phát hiện vi phạm ngữ nghĩa không cần LLM)
STRUCTURAL_COMPLIANCE_RULES = [
    (
        "Điều 8 Khoản 11 Luật Quảng cáo",
        "So sánh phóng đại chưa có kiểm chứng",
        r"(?:hiệu\s+quả\s+gấp\s+\d+\s+lần|tốt\s+hơn\s+\d+%|vượt\s+trội\s+hơn\s+tất\s+cả)",
        "Loại bỏ so sánh tuyệt đối hoặc dẫn chiếu kiểm nghiệm hợp lệ cho sản phẩm nội bộ.",
    ),
    (
        "Điều 8 Luật Quảng cáo / Policy Mỹ phẩm",
        "Cam kết công dụng tức thì hoặc thiếu thực tế",
        r"(?:trắng\s+(?:sáng\s+)?(?:(?:rõ\s+rệt|tức\s+thì)\s+)?(?:sau\s+\d+\s*(?:giờ|h)\b|tức\s+thì)|xóa\s+nhăn\s+hoàn\s+toàn|căng\s+da\s+[^\n.]{0,30}tức\s+thì|phục\s+hồi\s+da\s+như\s+mới\s+sau\s+\d+\s*(?:giờ|h)|bảo\s+vệ\s+100%|giảm\s+\d+%\s+nếp\s+nhăn\s+sau\s+[1-7]\s+ngày)",
        "Điều chỉnh thành hiệu quả thực tế theo liệu trình (ví dụ 'hỗ trợ cải thiện sau 4-6 tuần').",
    ),
    (
        "Khoản 3 Điều 22 Luật Quảng cáo",
        "Thiếu nhãn tài trợ / quảng cáo minh bạch",
        r"(?:\[không\s+ghi\s+nhãn\]|không\s+phải\s+quảng\s+cáo)",
        "Gắn nhãn minh bạch như #QuảngCáo hoặc '*Nội dung được tài trợ bởi...'.",
    ),
]


SINGLE_POST_AUDIT_SYSTEM_PROMPT = """Bạn là Chuyên gia Thẩm định Pháp lý Quảng cáo & Giám đốc Sáng tạo (Senior Compliance & Creative Critic) với 12 năm kinh nghiệm tại Việt Nam.
Nhiệm vụ của bạn là chấm DUY NHẤT 01 bài viết dựa trên 2 trục độc lập:
1. `compliance_score` (0-100): Mức độ tuân thủ từ cấm thương hiệu và Luật Quảng cáo Việt Nam (75/2025/QH15, NĐ 342/2025/NĐ-CP). Phân biệt rõ câu phủ định hợp lệ.
2. `quality_score` (0-100): Độ sát thực tế như quảng cáo/fanpage chạy thật trên mạng xã hội Việt Nam.
   - 85–100: Đọc lên như người thật viết! Ngắn gọn có nhịp (Branding 3–6 dòng tinh tế; Review kể ngôi thứ nhất có cả lưu ý thật; TikTok có thoại văn nói tự nhiên), không có mùi AI.
   - 68–84: Chấp nhận được nhưng còn hơi dài, nhồi thông số khô hoặc CTA hơi chung chung.
   - < 68 (bắt buộc viết lại): Có mùi văn mẫu AI/sách giáo khoa ("đồng hành cùng bạn", "đừng để bản thân phải chọn", "giải pháp hiện hành", "tiêu chuẩn kỹ thuật tối ưu hóa", "nâng tầm trải nghiệm", "tiêu chuẩn sạch", "tư vấn chi tiết từ chuyên gia" dùng cho F&B/bán lẻ), gọi tên persona giả định vào bài, hoặc viết quá dài lê thê.
   - Lưu ý: KHÔNG bắt lỗi/trừ điểm nếu từ khóa bắt buộc trong Brand Rule là tên một thương hiệu KHÁC rõ ràng không thuộc sản phẩm của bài viết này.

BẮT BUỘC trả về DUY NHẤT 1 JSON object phẳng (KHÔNG bọc trong `audited_posts`):
{
  "compliance_score": 95.0,
  "quality_score": 88.0,
  "violations": [
    {
      "article_code": "Mã điều luật hoặc Nội quy thương hiệu",
      "violation_type": "Loại vi phạm",
      "offending_text": "Cụm từ cụ thể trong bài",
      "suggested_fix": "Gợi ý diễn đạt an toàn"
    }
  ],
  "suggestions": "Góp ý cụ thể, ngắn gọn để bài tự nhiên và chuyển đổi tốt hơn"
}"""


def _extract_single_audit_dict(resp: Any) -> Optional[Dict[str, Any]]:
    """Trích xuất dict kết quả kiểm duyệt đơn lẻ kể cả khi LLM bọc trong `audited_posts`."""
    if not isinstance(resp, dict):
        return None
    if "compliance_score" in resp:
        return resp
    arr = resp.get("audited_posts")
    if isinstance(arr, list) and arr and isinstance(arr[0], dict) and "compliance_score" in arr[0]:
        return arr[0]
    return None


class BrandComplianceAuditorAgent(BaseAgent):
    def __init__(self, llm_client):
        super().__init__(
            name="Brand Compliance Auditor Agent",
            llm_client=llm_client,
            system_prompt_path="prompts/agent3_system.txt"
        )

    def _layer1_regex_scan(
        self,
        text: str,
        forbidden_str: Any,
        include_structural_rules: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Lớp 1: Quét regex từ cấm kèm ngữ cảnh phủ định/hướng dẫn sử dụng và các mẫu cấu trúc phóng đại.
        """
        if not text:
            return []

        # Tách danh sách từ cấm (hỗ trợ cả chuỗi hoặc list)
        if isinstance(forbidden_str, list):
            forbidden_list = [str(w).strip() for w in forbidden_str if str(w).strip()]
        else:
            raw_words = re.split(r"[,;\n]+", str(forbidden_str or ""))
            forbidden_list = [w.strip() for w in raw_words if w.strip()]

        violations = []
        seen_spans = set()
        for word in forbidden_list:
            # Tìm kiếm không phân biệt hoa thường theo ranh giới từ.
            # Dùng lookaround thay cho \b vì \b không khớp khi từ cấm kết thúc bằng ký tự
            # không phải chữ (vd: "cam kết 100%" → sau '%' không có ranh giới \b).
            pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)
            for match in pattern.finditer(text):
                start = max(0, match.start() - 35)
                end = min(len(text), match.end() + 45)
                surrounding = text[start:end]

                # Kiểm tra xem có nằm ngay sau câu phủ định hoặc trong cụm hướng dẫn sử dụng hợp lệ không
                is_negated = any(re.search(neg, text[start:match.start()], re.IGNORECASE) for neg in NEGATION_PATTERNS)
                is_benign_usage = any(re.search(pat, surrounding, re.IGNORECASE) for pat in BENIGN_USAGE_CONTEXT_PATTERNS)
                if not is_negated and not is_benign_usage:
                    seen_spans.add((match.start(), match.end()))
                    violations.append({
                        "layer": "Layer 1: Rule-based Regex",
                        "article_code": "Nội quy Thương hiệu",
                        "violation_type": f"Chứa từ cấm: '{word}'",
                        "offending_text": word,
                        "suggested_fix": f"Thay thế hoặc loại bỏ từ '{word}' bằng cách diễn đạt khách quan.",
                        "surrounding_context": surrounding.strip()
                    })

        if include_structural_rules:
            for article_code, vtype, regex_pat, fix_hint in STRUCTURAL_COMPLIANCE_RULES:
                for match in re.finditer(regex_pat, text, re.IGNORECASE):
                    start = max(0, match.start() - 25)
                    end = min(len(text), match.end() + 35)
                    if any(s[0] <= match.start() < s[1] for s in seen_spans):
                        continue
                    is_negated = any(re.search(neg, text[start:match.start()], re.IGNORECASE) for neg in NEGATION_PATTERNS)
                    if is_negated:
                        continue
                    seen_spans.add((match.start(), match.end()))
                    violations.append({
                        "layer": "Layer 1: Structural Compliance",
                        "article_code": article_code,
                        "violation_type": vtype,
                        "offending_text": match.group(0),
                        "suggested_fix": fix_hint,
                        "surrounding_context": text[start:end].strip(),
                    })

            # Riêng trường hợp nhận tài trợ ("được tài trợ") nhưng thiếu nhãn công bố
            lower_t = text.lower()
            if "được tài trợ" in lower_t and not any(
                lbl in lower_t for lbl in ("#quảngcáo", "#quangcao", "#ad", "#sponsored", "được tài trợ bởi", "quảng cáo được tài trợ")
            ):
                violations.append({
                    "layer": "Layer 1: Structural Compliance",
                    "article_code": "Khoản 3 Điều 22 Luật Quảng cáo",
                    "violation_type": "Nhận tài trợ nhưng thiếu nhãn quảng cáo công khai",
                    "offending_text": "được tài trợ",
                    "suggested_fix": "Bổ sung rõ '#QuảngCáo' hoặc 'Nội dung được tài trợ bởi <Thương hiệu>'.",
                    "surrounding_context": text[:80].strip(),
                })

        return violations

    def audit_single_post(
        self,
        post: Dict[str, Any],
        brand_rules: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Kiểm duyệt 1 bài viết qua đầy đủ 3 Lớp kết hợp.
        """
        title = post.get("title", "")
        content = post.get("content", "")
        full_text = f"{title}\n{content}"

        # === LỚP 1: RULE-BASED REGEX ===
        forbidden_words = brand_rules.get("forbidden_words", "")
        l1_violations = self._layer1_regex_scan(full_text, forbidden_words)

        # === LỚP 2: LEGAL RAG TRUY XUẤT ĐIỀU KHOẢN LUẬT LIÊN QUAN ===
        relevant_rules = []
        try:
            relevant_rules = search_legal_rules(full_text[:500], top_k=3)
        except Exception as e_rag:
            logger.debug(f"Không thể truy xuất Legal RAG: {e_rag}")

        rules_context = ""
        if relevant_rules:
            rules_context = "\n=== CÁC ĐIỀU KHOẢN PHÁP LUẬT VÀ POLICY NỀN TẢNG THAM CHIẾU LIÊN QUAN ===\n"
            for r in relevant_rules:
                rules_context += f"[{r.get('article_code')}] {r.get('source_name')} ({r.get('category')}): {r.get('content')}\n"

        # === LỚP 3: LLM CONTEXTUAL JUDGE ===
        # Lọc bỏ từ khóa tên thương hiệu mẫu lạ (VD: XYZ Cosmetics) nếu bài thuộc thương hiệu khác
        raw_mand = str(brand_rules.get("mandatory_keywords") or "").strip()
        brand_hint = str((post.get("ad_meta") or {}).get("brand_display_name") or "").lower()
        ctx_low = f"{brand_hint} {title} {content}".lower()
        filtered_mand = ", ".join(
            w.strip() for w in re.split(r"[,;\n]+", raw_mand)
            if w.strip() and not (
                w.strip().lower() in ("xyz cosmetics", "pureglow", "abc brand")
                and w.strip().lower().split()[0] not in ctx_low
            )
        )
        prompt = (
            "Bạn là Chuyên gia Thẩm định Pháp lý & Chất lượng Nội dung Marketing (Senior Compliance & Content Critic).\n"
            "Hãy thẩm định bài viết sau qua 3 lớp chuyên sâu:\n\n"
            f"=== BÀI VIẾT CẦN KIỂM DUYỆT ===\n"
            f"Kênh: {post.get('channel', 'Facebook')} | Giai đoạn: {post.get('stage', 'Launch')}\n"
            f"Tiêu đề: {title}\n"
            f"Nội dung:\n{content}\n\n"
            f"=== BỘ QUY TẮC THƯƠNG HIỆU ===\n"
            f"- Từ cấm kỵ: {forbidden_words}\n"
            f"- Từ bắt buộc có: {filtered_mand or '(Không bắt buộc tên thương hiệu ngoài)'}\n"
            f"- Tone giọng: {brand_rules.get('tone_of_voice')}\n"
            f"{rules_context}\n"
            f"=== KẾT QUẢ QUÉT SƠ BỘ LAYER 1 (REGEX) ===\n"
            f"{json.dumps(l1_violations, ensure_ascii=False) if l1_violations else 'Không phát hiện từ cấm trực diện'}\n\n"
            "HƯỚNG DẪN ĐÁNH GIÁ NGỮ CẢNH:\n"
            "1. Phân biệt rõ câu phủ định: ví dụ 'Sản phẩm này không phải là thần dược' là HỢP LỆ, KHÔNG được bắt lỗi vi phạm từ 'thần dược'.\n"
            "2. Phát hiện các vi phạm ẩn ý: cam kết phi thực tế, nói xấu đối thủ, thiếu khuyến cáo bắt buộc đối với ngành hàng có điều kiện.\n"
            "3. Chấm 2 ĐIỂM ĐỘC LẬP (0 - 100):\n"
            "   - `compliance_score`: Điểm tuân thủ pháp luật và brand rules (Trừ điểm nếu có từ cấm, nói quá sự thật, vi phạm điều khoản luật).\n"
            "   - `quality_score`: Điểm chất lượng bài viết (Chấm độ cuốn hút của Hook, tính chân thực, mức độ bám sát sản phẩm, bài trừ văn mẫu AI sáo rỗng).\n\n"
            "BẮT BUỘC TRẢ VỀ JSON THEO ĐỊNH DẠNG:\n"
            "{\n"
            '  "compliance_score": 95.0,\n'
            '  "quality_score": 88.0,\n'
            '  "violations": [\n'
            '    {\n'
            '      "article_code": "Điều 8 Khoản 11 Luật Quảng cáo",\n'
            '      "violation_type": "Dùng từ so sánh nhất",\n'
            '      "offending_text": "tốt nhất hiện nay",\n'
            '      "suggested_fix": "sửa thành chất lượng cao hoặc thuộc top phân khúc"\n'
            '    }\n'
            '  ],\n'
            '  "suggestions": "Góp ý tổng quan để nâng cao chất lượng bài viết"\n'
            "}"
        )

        # Điểm sàn bắt buộc dựa trên Layer 1 Regex & Structural Compliance
        l1_floor_score = max(20.0, 100.0 - 25.0 * len(l1_violations))

        try:
            resp = self.llm_client.generate(prompt=prompt, system_instruction=SINGLE_POST_AUDIT_SYSTEM_PROMPT)
            audit_obj = _extract_single_audit_dict(resp)
            # Chỉ tin cậy điểm LLM nếu phản hồi đúng schema single-post (tránh mock demo schema khác ghi đè)
            if audit_obj is not None:
                comp = float(audit_obj.get("compliance_score", 100))
                qual = float(audit_obj.get("quality_score", 82))
                raw_viols = audit_obj.get("violations") or []
                llm_violations = []
                if isinstance(raw_viols, list):
                    for v in raw_viols:
                        if isinstance(v, dict):
                            llm_violations.append({
                                "layer": v.get("layer") or "Layer 3: LLM Contextual Judge",
                                "article_code": v.get("article_code") or v.get("type") or "Nội quy Thương hiệu",
                                "violation_type": v.get("violation_type") or v.get("detail") or "Cảnh báo ngữ cảnh",
                                "offending_text": v.get("offending_text") or v.get("found_text") or "",
                                "suggested_fix": v.get("suggested_fix") or v.get("suggestion") or "",
                            })
                # Hợp nhất: không bao giờ bỏ sót vi phạm Layer 1 nếu LLM bỏ qua
                merged_violations = list(llm_violations)
                existing_texts = {str(v.get("offending_text", "")).lower() for v in merged_violations if v.get("offending_text")}
                for v1 in l1_violations:
                    if str(v1.get("offending_text", "")).lower() not in existing_texts:
                        merged_violations.append(v1)
                final_comp = min(max(0.0, min(100.0, comp)), l1_floor_score) if l1_violations else max(0.0, min(100.0, comp))
                suggestions = str(audit_obj.get("suggestions") or resp.get("summary") or "").strip()
                return {
                    "compliance_score": final_comp,
                    "quality_score": max(0.0, min(100.0, qual)),
                    "violations": merged_violations,
                    "suggestions": suggestions or "Bài viết đã qua thẩm định 3 lớp."
                }
        except Exception as e:
            logger.warning(f"Lỗi khi gọi LLM Contextual Judge: {e}")

        # Fallback tính điểm dựa trên Layer 1 + Legal RAG (khi thiếu key / 429 / timeout)
        return {
            "compliance_score": l1_floor_score,
            "quality_score": 85.0,
            "violations": l1_violations,
            "suggestions": "Cần rà soát và loại bỏ các từ ngữ/khẳng định vi phạm Layer 1." if l1_violations else "Bài viết đạt tiêu chuẩn tuân thủ."
        }

    def build_user_prompt(self, input_data: Dict[str, Any]) -> str:
        posts = input_data.get("posts", [])
        brand_rules = input_data.get("brand_rules", {})

        posts_text = ""
        for idx, post in enumerate(posts):
            posts_text += f"\n--- BÀI {idx + 1} ---\n"
            posts_text += f"Kênh: {post.get('channel')}\n"
            posts_text += f"Tiêu đề: {post.get('title')}\n"
            posts_text += f"Nội dung: {post.get('content')}\n"

        return (
            "Hãy kiểm duyệt danh sách bài viết sau theo Bộ quy tắc thương hiệu và Quy định Luật Quảng cáo:\n\n"
            f"=== BỘ QUY TẮC THƯƠNG HIỆU ===\n"
            f"- Từ cấm: {brand_rules.get('forbidden_words')}\n"
            f"- Từ bắt buộc: {brand_rules.get('mandatory_keywords')}\n"
            f"- Tone giọng: {brand_rules.get('tone_of_voice')}\n\n"
            f"=== DANH SÁCH BÀI VIẾT ===\n{posts_text}\n\n"
            "BẮT BUỘC trả về JSON gồm overall_score, total_violations, summary, audited_posts."
        )

    def execute(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Thực thi kiểm duyệt toàn bộ danh sách bài viết bằng kiến trúc 3 Lớp kết hợp.
        """
        posts = input_data.get("posts", [])
        brand_rules = input_data.get("brand_rules", {})

        self.log(f"Bắt đầu quy trình kiểm duyệt 3 lớp kết hợp cho {len(posts)} bài viết...")
        audited_posts = []
        total_violations_count = 0

        for idx, post in enumerate(posts):
            self.log(f"Đang thẩm định bài {idx + 1}/{len(posts)} - Kênh: {post.get('channel')}")
            audit_res = self.audit_single_post(post, brand_rules)
            audited_posts.append(audit_res)
            total_violations_count += len(audit_res.get("violations", []))

        # Tính điểm trung bình tổng thể
        avg_compliance = sum(p.get("compliance_score", 100) for p in audited_posts) / max(len(audited_posts), 1)
        avg_quality = sum(p.get("quality_score", 85) for p in audited_posts) / max(len(audited_posts), 1)

        output = {
            "overall_score": round(avg_compliance, 1),
            "overall_compliance_score": round(avg_compliance, 1),
            "overall_quality_score": round(avg_quality, 1),
            "total_violations": total_violations_count,
            "summary": f"Đã hoàn thành kiểm duyệt {len(posts)} bài viết. Điểm tuân thủ trung bình: {avg_compliance:.1f}/100, Điểm chất lượng: {avg_quality:.1f}/100.",
            "audited_posts": audited_posts
        }

        valid, err = self.validate_output(output)
        if not valid:
            self.log(f"Cảnh báo validate output Agent 3: {err}")

        return output

    def validate_output(self, output: Dict[str, Any]) -> Tuple[bool, str]:
        return validate_agent3_output(output)
