"""
Quantitative Marketing & Entity Intelligence Engine.
Trí tuệ nhân tạo phân tích thị trường chiến lược cấp cao (Chief Marketing Officer Level).
Kết hợp trích xuất dữ liệu thực tế đầu vào với tình báo thị trường bên ngoài, đối thủ cạnh tranh thực tế,
tâm lý hành vi tiêu dùng, bài toán tài chính ngành và kế hoạch tác chiến GTM thực thi cụ thể.
"""

import re
from typing import Dict, Any, List, Optional


class QuantitativeMarketingEngine:
    """
    Bộ động cơ phân tích thị trường chiến lược & tình báo cạnh tranh chuyên sâu.
    Tự động nhận diện ngành hàng, phân tích bối cảnh thị trường thực tế tại Việt Nam,
    giải mã rào cản tâm lý người mua và đề xuất kế hoạch tác chiến Go-To-Market cụ thể.
    """

    @classmethod
    def extract_entities_from_text(cls, text: str) -> Dict[str, Any]:
        """Quét và trích xuất tất cả các thực thể số học, giá cả, và thông số từ văn bản thô."""
        entities = {
            "prices": [],
            "specs": [],
            "percentages": [],
            "budgets": [],
            "quantities": [],
            "brands_tech": []
        }

        if not text:
            return entities

        # 1. Trích xuất giá cả
        price_patterns = [
            r"(\d{1,3}(?:\.\d{3}){1,3})\s*(?:vnđ|vnd|đ|đồng)?",
            r"(\d+(?:[.,]\d+)?)\s*(?:triệu|trieu|tr)\b",
            r"(\d+(?:[.,]\d+)?)\s*(?:nghìn|ngan|k)\b",
            r"\$\s*(\d+(?:[.,]\d+)?)",
            r"(\d+(?:[.,]\d+)?)\s*usd\b"
        ]
        for pat in price_patterns:
            matches = re.finditer(pat, text, re.IGNORECASE)
            for m in matches:
                raw_str = m.group(0).strip()
                val_str = m.group(1).replace(".", "").replace(",", ".")
                try:
                    num_val = float(val_str)
                    if "triệu" in raw_str.lower() or "tr" in raw_str.lower():
                        num_val *= 1000000
                    elif "nghìn" in raw_str.lower() or "k" in raw_str.lower():
                        num_val *= 1000
                    elif "$" in raw_str or "usd" in raw_str.lower():
                        num_val *= 25400
                    entities["prices"].append({"raw": raw_str, "value_vnd": num_val})
                except ValueError:
                    pass

        # 2. Trích xuất thông số kỹ thuật
        spec_patterns = [
            (r"(\d+(?:[.,]\d+)?)\s*(?:nits|nit)\b", "Độ sáng màn hình"),
            (r"(\d+(?:[.,]\d+)?)\s*(?:nano\s*mét|nanomet|nm)\b", "Tiến trình bán dẫn / Kích thước"),
            (r"(\d+(?:[.,]\d+)?)\s*(?:mb|mp|megapixel)\b", "Cảm biến hình ảnh / Dung lượng"),
            (r"(\d+)\s*(?:bộ|bộ lọc|filter)\b", "Bộ lọc / Biến thể"),
            (r"(\d+(?:[.,]\d+)?)\s*(?:mah|wh)\b", "Dung lượng pin"),
            (r"(\d+(?:[.,]\d+)?)\s*(?:w|watt)\b", "Công suất sạc"),
            (r"(\d+(?:[.,]\d+)?)\s*(?:hz)\b", "Tần số quét"),
            (r"(\d+(?:[.,]\d+)?)\s*(?:gb|tb)\b", "Bộ nhớ lưu trữ"),
            (r"(\d+(?:[.,]\d+)?)\s*(?:ml|g|kg)\b", "Dung tích / Trọng lượng"),
            (r"(\d+(?:[.,]\d+)?)\s*%", "Tỷ lệ / Nồng độ hoạt chất"),
            (r"(\d+)\s*(?:ngày|ngay|tuần|tháng)\b", "Thời gian / Chu kỳ")
        ]
        for pat, desc in spec_patterns:
            matches = re.finditer(pat, text, re.IGNORECASE)
            for m in matches:
                entities["specs"].append({
                    "raw": m.group(0).strip(),
                    "category": desc,
                    "value": m.group(1)
                })

        # 3. Trích xuất tên công nghệ, thương hiệu
        tech_keywords = [
            "harman/kardon", "harman kardon", "leica", "xpring", "niacinamide", "panthenol",
            "ceramide", "retinol", "b5", "zeiss", "snapdragon", "oled", "amoled", "apple", "samsung", "xiaomi"
        ]
        for kw in tech_keywords:
            if kw in text.lower():
                entities["brands_tech"].append(kw.upper() if "/" in kw else kw.title())

        # 4. Trích xuất số lượng mục tiêu / ngân sách
        qty_match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:đơn|máy|chiếc|cái|sản phẩm|hộp|tuýp|khách)\b", text, re.IGNORECASE)
        if qty_match:
            try:
                entities["quantities"].append(float(qty_match.group(1).replace(".", "").replace(",", ".")))
            except ValueError:
                pass

        budget_match = re.search(r"(?:ngân sách|budget|chi phí|vốn)\s*[:=]?\s*([^\n,;.]+)", text, re.IGNORECASE)
        if budget_match:
            entities["budgets"].append(budget_match.group(1).strip())

        return entities

    @classmethod
    def detect_industry(cls, text: str) -> str:
        """Tự động phân loại ngành hàng dựa trên ngữ cảnh từ khóa."""
        t = text.lower()
        tech_indicators = ["điện thoại", "smartphone", "flagship", "camera", "nits", "chip", "loa", "harman", "leica", "snapdragon", "oled", "pin", "mah", "ram", "gb", "mb", "mp"]
        cosmetics_indicators = ["serum", "kem", "da", "niacinamide", "panthenol", "b5", "mụn", "phục hồi", "mỹ phẩm", "skincare", "ẩm", "chống nắng"]
        fnb_indicators = ["cà phê", "trà sữa", "nhà hàng", "quán", "món ăn", "ẩm thực", "menu", "đồ uống"]
        fashion_indicators = ["thời trang", "áo", "quần", "túi xách", "giày", "bộ sưu tập", "luxury", "vải"]

        tech_score = sum(1 for k in tech_indicators if k in t)
        cos_score = sum(1 for k in cosmetics_indicators if k in t)
        fnb_score = sum(1 for k in fnb_indicators if k in t)
        fas_score = sum(1 for k in fashion_indicators if k in t)

        scores = [("tech_flagship", tech_score), ("cosmetics", cos_score), ("fnb", fnb_score), ("fashion", fas_score)]
        scores.sort(key=lambda x: x[1], reverse=True)
        if scores[0][1] > 0:
            return scores[0][0]
        return "general"

    @classmethod
    def analyze_swot_quantitative(cls, swot_data: Dict[str, Any], budget_str: str = "", target_orders: Optional[int] = None) -> str:
        """
        Báo cáo Tình báo Thị trường & Kế hoạch Tác chiến GTM (Go-To-Market) cấp cao.
        Kết hợp dữ liệu đầu vào với bối cảnh thị trường thực tế tại Việt Nam, đối thủ trực diện,
        phân tích rào cản tâm lý người mua và đề xuất chiến dịch hành động cụ thể.
        """
        strengths = str(swot_data.get("strengths", "")).strip()
        weaknesses = str(swot_data.get("weaknesses", "")).strip()
        opportunities = str(swot_data.get("opportunities", "")).strip()
        threats = str(swot_data.get("threats", "")).strip()

        combined_text = f"{strengths} {weaknesses} {opportunities} {threats}"
        extracted = cls.extract_entities_from_text(combined_text)
        industry = cls.detect_industry(combined_text)

        # Chỉ sử dụng giá trị tiền tệ người dùng thực sự nhập (KHÔNG tự gán cứng giá giả)
        primary_price = None
        if extracted["prices"]:
            primary_price = max(p["value_vnd"] for p in extracted["prices"])

        return cls._generate_grounded_swot_report(
            industry=industry,
            strengths=strengths,
            weaknesses=weaknesses,
            opportunities=opportunities,
            threats=threats,
            primary_price=primary_price,
            budget_str=budget_str,
            target_orders=target_orders,
            extracted=extracted,
        )

    @classmethod
    def _generate_grounded_swot_report(
        cls,
        industry: str,
        strengths: str,
        weaknesses: str,
        opportunities: str,
        threats: str,
        primary_price: Optional[float],
        budget_str: str,
        target_orders: Optional[int],
        extracted: Dict[str, Any],
    ) -> str:
        """
        Tổng hợp SWOT dựa 100% trên dữ liệu người dùng nhập + thực thể trích xuất tự động.
        Tuyệt đối KHÔNG bịa thị phần, giá đối thủ hay chỉ số benchmark ngành chưa có nguồn.
        """
        industry_labels = {
            "tech_flagship": "Công nghệ / Thiết bị điện tử",
            "cosmetics": "Mỹ phẩm & Chăm sóc da",
            "fnb": "Ẩm thực & Đồ uống (F&B)",
            "fashion": "Thời trang & Phụ kiện",
            "general": "Đa ngành / Tổng quát",
        }
        ind_label = industry_labels.get(industry, "Đa ngành / Tổng quát")
        price_display = f"{primary_price:,.0f} VNĐ [Do người dùng nhập]" if primary_price else "Chưa cung cấp"
        specs_list = [s["raw"] for s in extracted.get("specs", [])]
        brands_list = extracted.get("brands_tech", [])
        specs_str = ", ".join(dict.fromkeys(specs_list)) if specs_list else "Chưa ghi nhận thông số định lượng cụ thể"
        brands_str = ", ".join(dict.fromkeys(brands_list)) if brands_list else "Chưa ghi nhận từ khóa công nghệ/hoạt chất nổi bật"

        missing_items = []
        if not strengths:
            missing_items.append("Điểm mạnh (Strengths) của sản phẩm/thương hiệu")
        if not weaknesses:
            missing_items.append("Điểm yếu (Weaknesses) nội tại cần khắc phục")
        if not opportunities:
            missing_items.append("Cơ hội thị trường (Opportunities)")
        if not threats:
            missing_items.append("Thách thức / Đối thủ cụ thể (Threats)")
        if not primary_price:
            missing_items.append("Giá bán niêm yết để tính toán điểm hòa vốn & phân khúc")
        if not budget_str:
            missing_items.append("Ngân sách dự kiến cho chiến dịch")
        missing_str = "\n".join(f"  - {m}" for m in missing_items) if missing_items else "  - Đã có đủ 4 nhóm dữ liệu SWOT cơ bản từ người dùng."

        s_txt = strengths or "Chưa cung cấp dữ liệu đầu vào."
        w_txt = weaknesses or "Chưa cung cấp dữ liệu đầu vào."
        o_txt = opportunities or "Chưa cung cấp dữ liệu đầu vào."
        t_txt = threats or "Chưa cung cấp dữ liệu đầu vào."

        return (
            f"🧠 [Agent 01 - Market Intelligence] BÁO CÁO PHÂN TÍCH SWOT TRUNG THỰC (KHÔNG BỊA SỐ LIỆU)\n"
            f"Ngành nhận diện: {ind_label} | Giá tham chiếu đầu vào: {price_display}\n"
            f"{'='*75}\n\n"
            f"1. TỔNG HỢP DỮ LIỆU ĐẦU VÀO [Do người dùng nhập]:\n"
            f"• Điểm mạnh (S): {s_txt}\n"
            f"• Điểm yếu (W): {w_txt}\n"
            f"• Cơ hội (O): {o_txt}\n"
            f"• Thách thức (T): {t_txt}\n"
            f"• Thông số trích xuất được: {specs_str}\n"
            f"• Thành phần / Công nghệ ghi nhận: {brands_str}\n"
            f"• Ngân sách đầu vào: {budget_str or 'Chưa cung cấp'} | Mục tiêu đơn hàng: {target_orders or 'Chưa cung cấp'}\n\n"
            f"2. MA TRẬN PHỐI HỢP CHIẾN LƯỢC TOWS [Nhận định AI / Giả thuyết cần kiểm chứng]:\n"
            f"• CHIẾN LƯỢC S-O (Phát huy lợi thế): Tập trung nội dung xoay quanh ưu thế đã xác nhận ({s_txt[:140]}) để đón nhóm nhu cầu ({o_txt[:120]}).\n"
            f"• CHIẾN LƯỢC W-O (Khắc phục hạn chế): Bù đắp điểm yếu ({w_txt[:140]}) bằng bằng chứng trải nghiệm thật, đánh giá minh bạch và chính sách hỗ trợ rõ ràng.\n"
            f"• CHIẾN LƯỢC S-T (Phòng thủ cạnh tranh): Khác biệt hóa thông điệp dựa trên thông số thật ({specs_str}) thay vì chạy đua giảm giá trực diện trước thách thức ({t_txt[:120]}).\n"
            f"• CHIẾN LƯỢC W-T (Giảm thiểu rủi ro): Chạy thử nghiệm A/B ngân sách nhỏ trước khi mở rộng để đo lường thực tế thay vì dựa trên giả định.\n\n"
            f"3. DỮ LIỆU CÒN THIẾU CẦN BỔ SUNG ĐỂ LẬP BENCHMARK CHÍNH XÁC [Thiếu dữ liệu]:\n"
            f"{missing_str}\n"
            f"• Lưu ý tuân thủ: Hệ thống không tự ước đoán thị phần đối thủ hay CVR/CAC ngành khi chưa có tài liệu kiểm chứng. "
            f"Hãy dùng tính năng 'Phân tích Thị trường 16 mục' có dẫn nguồn PDF/URL/Web Grounding để bổ sung dữ liệu có nguồn."
        )
