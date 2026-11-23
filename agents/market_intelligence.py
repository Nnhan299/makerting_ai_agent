"""
Agent 1: Market & Competitor Intelligence Agent (AuraAI v3.0).
Tích hợp Multi-modal Tool Use:
1. `extract_pdf_brief(file_path)`: Đọc và bóc tách nội dung tài liệu PDF (Brochure, Catalog, Brief).
2. `scrape_product_url(url)`: Cào dữ liệu thông số kỹ thuật thật từ website sản phẩm hoặc đối thủ.
3. Sinh cấu trúc phân tích thị trường chuẩn xác: product_specs, target_personas, pain_points, competitor_gaps, recommended_angles.
"""

import os
import re
import logging
from typing import Dict, Any, Tuple, Optional, List
import httpx
from bs4 import BeautifulSoup
import pypdf

from agents.base_agent import BaseAgent
from utils.json_parser import validate_agent1_output

logger = logging.getLogger("MarketIntelligenceAgent")


def extract_pdf_brief(file_path: str) -> str:
    """Đọc file PDF brochure/catalog/brief bằng pypdf."""
    if not file_path or not os.path.exists(file_path):
        return ""
    try:
        reader = pypdf.PdfReader(file_path)
        texts = []
        for i, page in enumerate(reader.pages[:25]):  # Đọc tối đa 25 trang
            page_text = page.extract_text() or ""
            if page_text.strip():
                texts.append(f"--- Trang {i+1} ---\n{page_text.strip()}")
        extracted = "\n\n".join(texts)
        logger.info(f"Đã trích xuất thành công {len(extracted)} ký tự từ PDF: {file_path}")
        return extracted[:15000]
    except Exception as e:
        logger.warning(f"Lỗi khi đọc file PDF {file_path}: {e}")
        return ""


def scrape_product_url(url: str) -> Dict[str, str]:
    """Tải HTML và lọc thông số kỹ thuật sản phẩm hoặc đối thủ bằng httpx và BeautifulSoup."""
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        return {"title": "", "description": "", "text": "", "url": url}
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        }
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            if resp.status_code != 200:
                logger.warning(f"Không thể cào dữ liệu từ {url}, HTTP status {resp.status_code}")
                return {"title": "", "description": "", "text": "", "url": url}

            soup = BeautifulSoup(resp.text, "html.parser")
            
            # Xóa các thành phần rác
            for element in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
                element.decompose()

            title = soup.title.string.strip() if soup.title and soup.title.string else ""
            meta_desc = ""
            desc_tag = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
            if desc_tag and desc_tag.get("content"):
                meta_desc = desc_tag["content"].strip()

            text_chunks = [p.get_text().strip() for p in soup.find_all(["p", "li", "h1", "h2", "h3", "table"]) if p.get_text().strip()]
            main_text = "\n".join(text_chunks)
            # Rút gọn khoảng trắng
            main_text = re.sub(r"\n{3,}", "\n\n", main_text)

            logger.info(f"Đã cào dữ liệu thành công từ URL: {url} ({len(main_text)} ký tự)")
            return {
                "title": title,
                "description": meta_desc,
                "text": main_text[:6000],
                "url": url
            }
    except Exception as e:
        logger.warning(f"Lỗi khi cào URL {url}: {e}")
        return {"title": "", "description": "", "text": "", "url": url}


class MarketIntelligenceAgent(BaseAgent):
    def __init__(self, llm_client):
        super().__init__(
            name="Market Intelligence Agent",
            llm_client=llm_client,
            system_prompt_path="prompts/agent1_system.txt"
        )

    def build_user_prompt(self, input_data: Dict[str, Any]) -> str:
        campaign_name = input_data.get("name", "")
        product_name = input_data.get("product_name", "")
        target_audience = input_data.get("target_audience", "")
        budget = input_data.get("budget", "")
        channels = input_data.get("channels", "")
        start_date = input_data.get("start_date", "")
        end_date = input_data.get("end_date", "")

        # 1. Kiểm tra tài liệu PDF đính kèm
        pdf_path = input_data.get("pdf_path") or input_data.get("file_path") or input_data.get("attachment")
        pdf_content = ""
        if pdf_path and os.path.exists(str(pdf_path)):
            self.log(f"Đang bóc tách thông tin từ tài liệu PDF: {pdf_path}")
            pdf_content = extract_pdf_brief(str(pdf_path))

        # 2. Kiểm tra URL website sản phẩm / đối thủ
        product_url = input_data.get("product_url") or input_data.get("url") or input_data.get("website")
        scraped_web = {}
        if product_url and isinstance(product_url, str) and product_url.startswith("http"):
            self.log(f"Đang cào dữ liệu từ URL sản phẩm: {product_url}")
            scraped_web = scrape_product_url(product_url)

        prompt_parts = [
            "Hãy phân tích kĩ lưỡng Campaign Brief và dữ liệu sản phẩm thực tế sau đây:\n",
            f"- Tên chiến dịch: {campaign_name}",
            f"- Tên sản phẩm/dịch vụ: {product_name}",
            f"- Đối tượng mục tiêu: {target_audience}",
            f"- Ngân sách: {budget}",
            f"- Kênh xuất bản: {channels}",
            f"- Thời gian thực hiện: Từ {start_date} đến {end_date}"
        ]

        if pdf_content:
            prompt_parts.append(f"\n=== NỘI DUNG TÀI LIỆU PDF ĐÍNH KÈM (CATALOG / BROCHURE) ===\n{pdf_content}")

        if scraped_web.get("text"):
            prompt_parts.append(
                f"\n=== THÔNG SỐ CÀO TỪ WEBSITE SẢN PHẨM ({scraped_web.get('url')}) ===\n"
                f"Tiêu đề: {scraped_web.get('title')}\n"
                f"Mô tả: {scraped_web.get('description')}\n"
                f"Chi tiết thông số & tính năng:\n{scraped_web.get('text')}"
            )

        prompt_parts.append(
            "\nYÊU CẦU ĐẦU RA (BẮT BUỘC TRẢ VỀ JSON CHUẨN):\n"
            "{\n"
            '  "product_specs": "Bóc tách ít nhất 3-5 thông số kỹ thuật cốt lõi",\n'
            '  "target_personas": "Chân dung khách hàng mục tiêu chi tiết (độ tuổi, lối sống, hành vi)",\n'
            '  "pain_points": ["Liệt kê ít nhất 3-5 nỗi đau thực tế của khách hàng"],\n'
            '  "competitor_gaps": "Điểm yếu của đối thủ trên thị trường mà sản phẩm khai thác được",\n'
            '  "recommended_angles": ["Góc 1: Kể chuyện tình huống", "Góc 2: Bóc tách thông số", "Góc 3: Giải đáp hiểu lầm", "Góc 4: So sánh giá trị"],\n'
            '  "usp": "Điểm bán hàng độc nhất (Unique Selling Proposition)",\n'
            '  "market_summary": "Tóm tắt chiến lược thị trường trong 3-5 câu"\n'
            "}"
        )

        return "\n".join(prompt_parts)

    def validate_output(self, output: Dict[str, Any]) -> Tuple[bool, str]:
        # Đồng bộ hóa schema v3.0 và schema v2.4 để bảo toàn 100% tương thích
        if isinstance(output, dict):
            if "target_personas" in output and "target_persona" not in output:
                output["target_persona"] = output["target_personas"]
            elif "target_persona" in output and "target_personas" not in output:
                output["target_personas"] = output["target_persona"]

            if "recommended_angles" in output and "communication_angles" not in output:
                output["communication_angles"] = output["recommended_angles"]
            elif "communication_angles" in output and "recommended_angles" not in output:
                output["recommended_angles"] = output["communication_angles"]

            if "product_specs" not in output:
                output["product_specs"] = output.get("usp", "Thông số tối ưu theo ngành hàng")
            if "competitor_gaps" not in output:
                output["competitor_gaps"] = "Khai thác khoảng trống phân khúc giá và trải nghiệm khách hàng"

        return validate_agent1_output(output)


# =============================================================================
# === PHASE 3A (v3.1): BÁO CÁO PHÂN TÍCH THỊ TRƯỜNG 16 MỤC CÓ NGUỒN ===
# =============================================================================

EVIDENCE_LABELS = {
    "sourced_data": "Dữ liệu có nguồn",
    "user_input": "Người dùng nhập",
    "ai_insight": "Nhận định AI",
    "hypothesis": "Giả thuyết",
}

REPORT_16_SECTIONS = [
    ("executive_summary", "1. Executive Summary (Tóm tắt điều hành)"),
    ("product_analysis", "2. Product Analysis (Phân tích sản phẩm)"),
    ("market_overview", "3. Market Overview (Tổng quan thị trường)"),
    ("target_audience", "4. Target Audience (Khách hàng mục tiêu)"),
    ("customer_personas", "5. Customer Personas (Chân dung khách hàng)"),
    ("pain_points", "6. Pain Points (Nỗi đau & rào cản)"),
    ("competitor_benchmark", "7. Competitor Benchmark (So sánh đối thủ)"),
    ("swot", "8. SWOT Analysis (Ma trận SWOT)"),
    ("usp", "9. USP (Điểm bán hàng độc nhất)"),
    ("positioning", "10. Positioning (Định vị thương hiệu)"),
    ("marketing_opportunities", "11. Marketing Opportunities (Cơ hội tiếp thị)"),
    ("content_gap", "12. Content Gap (Khoảng trống nội dung)"),
    ("recommended_channels", "13. Kênh đề xuất (Recommended Channels)"),
    ("content_angles", "14. Content Angles (Góc độ nội dung)"),
    ("risks", "15. Risk (Rủi ro & tuân thủ)"),
    ("strategic_recommendations", "16. Strategic Recommendations (Khuyến nghị chiến lược)"),
]


def _make_claim(
    statement: str,
    evidence_type: str = "ai_insight",
    confidence: str = "medium",
    source_urls: Optional[List[str]] = None,
    note: str = "",
) -> Dict[str, Any]:
    ev = evidence_type if evidence_type in EVIDENCE_LABELS else "ai_insight"
    conf = confidence if confidence in ("high", "medium", "low") else "medium"
    return {
        "statement": str(statement or "").strip(),
        "evidence_type": ev,
        "evidence_label": EVIDENCE_LABELS[ev],
        "confidence": conf,
        "source_urls": list(source_urls or []),
        "note": str(note or "").strip(),
    }


def _collect_missing_inputs(input_payload: Dict[str, Any], sources: List[Dict[str, Any]]) -> List[str]:
    """Liệt kê trung thực những trường dữ liệu còn thiếu để người dùng bổ sung (không tự bịa)."""
    missing: List[str] = []
    biz = input_payload.get("business") or {}
    prod = input_payload.get("product") or {}
    aud = input_payload.get("audience") or {}
    comps = [c for c in (input_payload.get("competitors") or []) if isinstance(c, dict) and (c.get("name") or "").strip()]
    mkt = input_payload.get("market") or {}

    if not (biz.get("name") or "").strip():
        missing.append("Thiếu tên doanh nghiệp / thương hiệu.")
    if not (biz.get("industry") or "").strip():
        missing.append("Thiếu ngành hàng hoạt động.")
    if not (prod.get("name") or "").strip():
        missing.append("Thiếu tên sản phẩm / dịch vụ trọng tâm.")
    if not (prod.get("price") or "").strip():
        missing.append("Thiếu giá bán sản phẩm (cần để định vị phân khúc giá & biên lợi nhuận).")
    if not (prod.get("ingredients_or_specs") or prod.get("description") or "").strip():
        missing.append("Thiếu mô tả chi tiết thành phần / thông số kỹ thuật sản phẩm.")
    if not (prod.get("usp") or "").strip():
        missing.append("Chưa nhập điểm khác biệt (USP) cốt lõi từ doanh nghiệp.")

    personas = [p for p in (aud.get("personas") or []) if isinstance(p, dict) and any(str(v).strip() for v in p.values())]
    if not personas and not (aud.get("age_range") or aud.get("needs") or aud.get("pain_points")):
        missing.append("Chưa cung cấp dữ liệu khách hàng mục tiêu hoặc Customer Persona cụ thể.")

    if not comps:
        missing.append("Chưa cung cấp danh sách đối thủ cạnh tranh (hệ thống không tự bịa số liệu đối thủ; hãy bổ sung tên, giá và kênh của đối thủ).")

    if not (mkt.get("trends") or mkt.get("seasonality") or mkt.get("opportunities")) and not sources:
        missing.append("Chưa có dữ liệu xu hướng thị trường hoặc nguồn tài liệu/web đi kèm.")

    return missing


def _sanitize_claims_against_sources(
    claims: List[Dict[str, Any]],
    valid_urls: set,
) -> List[Dict[str, Any]]:
    """
    Hậu kiểm chống bịa nguồn:
    - Nếu một nhận định gắn `sourced_data` nhưng `source_urls` không nằm trong tập URL thật đã thu thập,
      hạ cấp về `ai_insight` hoặc `hypothesis` và xóa URL giả.
    """
    cleaned = []
    for raw in (claims or []):
        if isinstance(raw, str):
            cleaned.append(_make_claim(raw, "ai_insight", "medium"))
            continue
        if not isinstance(raw, dict):
            continue
        stmt = str(raw.get("statement") or raw.get("text") or "").strip()
        if not stmt:
            continue
        ev = str(raw.get("evidence_type") or "ai_insight").strip()
        conf = str(raw.get("confidence") or "medium").strip()
        urls = [str(u).strip() for u in (raw.get("source_urls") or []) if isinstance(u, str) and str(u).strip() in valid_urls]
        if ev == "sourced_data" and not urls:
            ev = "ai_insight"
            if conf == "high":
                conf = "medium"
        cleaned.append(_make_claim(stmt, ev, conf, urls, raw.get("note", "")))
    return cleaned


def _build_deterministic_16_section_report(
    input_payload: Dict[str, Any],
    sources: List[Dict[str, Any]],
    missing_info: List[str],
) -> Dict[str, Any]:
    """
    Xây dựng khung báo cáo 16 mục chuẩn hóa 100% từ dữ liệu người dùng nhập & nguồn thật đã thu thập.
    Dùng làm nền tảng cấu trúc chắc chắn (và fallback sạch khi offline/testing hoặc hết quota LLM),
    cam kết TUYỆT ĐỐI KHÔNG tự bịa số liệu đối thủ hay thị trường.
    """
    biz = input_payload.get("business") or {}
    prod = input_payload.get("product") or {}
    aud = input_payload.get("audience") or {}
    comps = [c for c in (input_payload.get("competitors") or []) if isinstance(c, dict) and (c.get("name") or "").strip()]
    mkt = input_payload.get("market") or {}
    goals = input_payload.get("analysis_goals") or []

    biz_name = (biz.get("name") or "Doanh nghiệp chưa đặt tên").strip()
    industry = (biz.get("industry") or "Đa ngành").strip()
    region = (biz.get("target_market") or biz.get("region") or "Việt Nam").strip()
    prod_name = (prod.get("name") or "Sản phẩm mục tiêu").strip()
    price = (prod.get("price") or "").strip()
    cost = (prod.get("cost_price") or "").strip()
    margin = (prod.get("profit_margin") or "").strip()
    specs = (prod.get("ingredients_or_specs") or prod.get("description") or "").strip()
    benefits = (prod.get("benefits") or "").strip()
    usp_in = (prod.get("usp") or "").strip()
    pros = (prod.get("pros") or "").strip()
    cons = (prod.get("cons") or "").strip()

    web_sources = [s for s in sources if s.get("url") and s.get("source_type") in ("web_search", "web_news", "web_reference", "user_url")]
    doc_sources = [s for s in sources if s.get("source_type") == "uploaded_document"]

    # 1. Executive Summary
    exec_items = [
        _make_claim(
            f"Báo cáo phân tích cho '{prod_name}' thuộc thương hiệu {biz_name} (ngành {industry}, thị trường {region}).",
            "user_input", "high",
        ),
    ]
    if goals:
        exec_items.append(_make_claim(f"Mục tiêu phân tích trọng tâm: {', '.join(str(g) for g in goals)}.", "user_input", "high"))
    if web_sources:
        exec_items.append(_make_claim(
            f"Đã thu thập {len(web_sources)} nguồn trực tuyến thực tế (kèm URL và thời điểm truy cập) để đối chiếu bối cảnh thị trường.",
            "sourced_data", "high", [s["url"] for s in web_sources[:3]],
        ))
    else:
        exec_items.append(_make_claim(
            "Chưa có dữ liệu tra cứu web ngoài; các nhận định bối cảnh thị trường chủ yếu dựa trên dữ liệu đầu vào của người dùng.",
            "hypothesis", "low",
        ))
    if missing_info:
        exec_items.append(_make_claim(
            f"Hiện còn {len(missing_info)} hạng mục dữ liệu đầu vào cần bổ sung để tăng độ chính xác định lượng.",
            "ai_insight", "high",
        ))

    # 2. Product Analysis
    prod_items = []
    if specs:
        prod_items.append(_make_claim(f"Thành phần / Thông số cốt lõi: {specs}", "user_input", "high"))
    if benefits:
        prod_items.append(_make_claim(f"Công dụng chính: {benefits}", "user_input", "high"))
    if price:
        margin_note = f" | Giá vốn: {cost}" if cost else ""
        margin_note += f" | Biên LN: {margin}" if margin else ""
        prod_items.append(_make_claim(f"Mức giá bán: {price}{margin_note}", "user_input", "high"))
    if pros:
        prod_items.append(_make_claim(f"Ưu điểm nội tại: {pros}", "user_input", "high"))
    if cons:
        prod_items.append(_make_claim(f"Nhược điểm cần lưu ý: {cons}", "user_input", "high"))
    if doc_sources:
        prod_items.append(_make_claim(
            f"Thông tin sản phẩm được đối chiếu thêm từ {len(doc_sources)} tài liệu người dùng tải lên ({', '.join(d.get('title', '') for d in doc_sources[:3])}).",
            "user_input", "high",
        ))
    if not prod_items:
        prod_items.append(_make_claim("Chưa có dữ liệu chi tiết về sản phẩm; cần bổ sung mô tả, thành phần/thông số và giá bán.", "hypothesis", "low"))

    # 3. Market Overview
    mkt_items = []
    if mkt.get("scope") or mkt.get("timeframe"):
        mkt_items.append(_make_claim(
            f"Phạm vi thị trường: {mkt.get('scope') or region} | Khung thời gian: {mkt.get('timeframe') or 'Chưa chỉ định'}.",
            "user_input", "high",
        ))
    if mkt.get("trends"):
        mkt_items.append(_make_claim(f"Xu hướng ngành / tiêu dùng người dùng ghi nhận: {mkt['trends']}", "user_input", "high"))
    if mkt.get("seasonality"):
        mkt_items.append(_make_claim(f"Yếu tố mùa vụ: {mkt['seasonality']}", "user_input", "high"))
    for ws in web_sources[:4]:
        mkt_items.append(_make_claim(
            f"Ghi nhận từ nguồn công khai ({ws.get('provider', 'web')}): {ws.get('title')} — {ws.get('snippet', '')[:180]}",
            "sourced_data", "medium", [ws["url"]],
            note=f"Truy cập lúc {ws.get('accessed_at', '')}",
        ))
    if not mkt_items:
        mkt_items.append(_make_claim(
            f"Chưa có số liệu quy mô thị trường đã kiểm chứng cho ngành {industry} tại {region}; không tự ước đoán thị phần.",
            "hypothesis", "low",
        ))

    # 4. Target Audience & 5. Customer Personas
    aud_items = []
    aud_summary_bits = []
    for k, lbl in (
        ("age_range", "Độ tuổi"), ("gender", "Giới tính"), ("location", "Khu vực"),
        ("income", "Thu nhập"), ("occupation", "Nghề nghiệp"),
        ("buying_behavior", "Hành vi mua"), ("decision_factors", "Yếu tố quyết định"),
    ):
        if aud.get(k):
            aud_summary_bits.append(f"{lbl}: {aud[k]}")
    if aud_summary_bits:
        aud_items.append(_make_claim("Hồ sơ khách hàng mục tiêu: " + " • ".join(aud_summary_bits), "user_input", "high"))
    if aud.get("motivations"):
        aud_items.append(_make_claim(f"Động lực mua hàng: {aud['motivations']}", "user_input", "high"))
    if aud.get("barriers"):
        aud_items.append(_make_claim(f"Rào cản chuyển đổi: {aud['barriers']}", "user_input", "high"))
    if not aud_items:
        aud_items.append(_make_claim("Chưa nhập thông tin nhân khẩu học & hành vi mua của khách hàng mục tiêu.", "hypothesis", "low"))

    raw_personas = [p for p in (aud.get("personas") or []) if isinstance(p, dict) and any(str(v).strip() for v in p.values())]
    personas_structured = []
    persona_items = []
    for idx, p in enumerate(raw_personas, 1):
        p_obj = {
            "id": p.get("id") or f"persona_{idx}",
            "name": (p.get("name") or f"Persona #{idx}").strip(),
            "age_range": p.get("age_range") or aud.get("age_range") or "",
            "occupation": p.get("occupation") or aud.get("occupation") or "",
            "location": p.get("location") or aud.get("location") or region,
            "income": p.get("income") or aud.get("income") or "",
            "needs": p.get("needs") or aud.get("needs") or "",
            "pain_points": p.get("pain_points") or aud.get("pain_points") or "",
            "buying_triggers": p.get("buying_triggers") or aud.get("motivations") or "",
            "barriers": p.get("barriers") or aud.get("barriers") or "",
            "preferred_channels": p.get("preferred_channels") or p.get("channels") or "",
            "evidence_type": "user_input",
            "confidence": "high",
        }
        personas_structured.append(p_obj)
        persona_items.append(_make_claim(
            f"{p_obj['name']} ({p_obj['age_range'] or 'Chưa rõ tuổi'}): Nhu cầu '{p_obj['needs'] or 'Chưa nhập'}'; Nỗi đau '{p_obj['pain_points'] or 'Chưa nhập'}'.",
            "user_input", "high",
        ))
    if not personas_structured:
        # Không bịa persona ảo có tên người thật nếu người dùng chưa nhập; đề xuất 1 khung giả thuyết rõ nhãn
        hyp_p = {
            "id": "persona_hypothesis_1",
            "name": f"Nhóm khách hàng giả thuyết cho {prod_name}",
            "age_range": aud.get("age_range") or "Chưa xác định",
            "occupation": aud.get("occupation") or "Chưa xác định",
            "location": aud.get("location") or region,
            "income": aud.get("income") or "Chưa xác định",
            "needs": aud.get("needs") or benefits or "Cần người dùng bổ sung nhu cầu thực tế",
            "pain_points": aud.get("pain_points") or "Cần khảo sát thực tế từ khách hàng",
            "buying_triggers": aud.get("motivations") or "Chưa xác định",
            "barriers": aud.get("barriers") or "Chưa xác định",
            "preferred_channels": ", ".join(biz.get("social_channels") or []) or "Chưa xác định",
            "evidence_type": "hypothesis",
            "confidence": "low",
        }
        personas_structured.append(hyp_p)
        persona_items.append(_make_claim(
            "Chưa có Customer Persona từ người dùng; đã tạo 1 khung giả thuyết tạm thời (mức tin cậy thấp) để bổ sung sau.",
            "hypothesis", "low",
        ))

    # 6. Pain Points
    pp_items = []
    if aud.get("pain_points"):
        for line in re.split(r"[\n;•]+", str(aud["pain_points"])):
            if line.strip():
                pp_items.append(_make_claim(line.strip(), "user_input", "high"))
    for p in raw_personas:
        if p.get("pain_points"):
            pp_items.append(_make_claim(f"[{p.get('name', 'Persona')}] {p['pain_points']}", "user_input", "high"))
    if aud.get("barriers"):
        pp_items.append(_make_claim(f"Rào cản mua hàng: {aud['barriers']}", "user_input", "high"))
    if not pp_items:
        pp_items.append(_make_claim(
            f"Chưa có dữ liệu nỗi đau khách hàng từ khảo sát/người dùng; cần bổ sung feedback thực tế trước khi viết hook bán hàng cho {prod_name}.",
            "hypothesis", "low",
        ))

    # 7. Competitor Benchmark — TUYỆT ĐỐI KHÔNG BỊA SỐ LIỆU ĐỐI THỦ KHI BỎ TRỐNG!
    comp_items = []
    comp_table = []
    if comps:
        for c in comps:
            c_entry = {
                "name": c.get("name", "").strip(),
                "website": c.get("website", ""),
                "social_channels": c.get("social_channels", ""),
                "competing_product": c.get("competing_product", ""),
                "price": c.get("price") or "Chưa có dữ liệu",
                "strengths": c.get("strengths") or "Chưa có dữ liệu",
                "weaknesses": c.get("weaknesses") or "Chưa có dữ liệu",
                "positioning": c.get("positioning") or "Chưa có dữ liệu",
                "evidence_type": "user_input",
            }
            comp_table.append(c_entry)
            comp_items.append(_make_claim(
                f"Đối thủ '{c_entry['name']}' (Giá: {c_entry['price']} | Định vị: {c_entry['positioning']}): Điểm mạnh: {c_entry['strengths']}; Điểm yếu: {c_entry['weaknesses']}.",
                "user_input", "high",
            ))
    else:
        comp_items.append(_make_claim(
            "Chưa có dữ liệu đối thủ cạnh tranh từ người dùng. Hệ thống KHÔNG tự tạo tên đối thủ, giá bán, thị phần hay lượt theo dõi giả định. Vui lòng bổ sung ít nhất 2–3 đối thủ trực tiếp ở Bước 4.",
            "hypothesis", "low",
            note="Thiếu dữ liệu đối thủ (missing_data)",
        ))

    # 8. SWOT
    swot_struct = {
        "strengths": [_make_claim(pros or usp_in or f"Thông số sản phẩm: {specs[:180]}", "user_input", "high")] if (pros or usp_in or specs) else [_make_claim("Chưa nhập điểm mạnh sản phẩm/doanh nghiệp.", "hypothesis", "low")],
        "weaknesses": [_make_claim(cons, "user_input", "high")] if cons else [_make_claim("Chưa có dữ liệu điểm yếu nội tại (ví dụ: nhận diện thương hiệu, chi phí, phân phối).", "hypothesis", "low")],
        "opportunities": (
            [_make_claim(mkt["opportunities"], "user_input", "high")] if mkt.get("opportunities") else []
        ) + (
            [_make_claim(f"Tín hiệu xu hướng thị trường từ nguồn web: {web_sources[0]['title']}", "sourced_data", "medium", [web_sources[0]["url"]])]
            if web_sources else [_make_claim("Chưa có dữ liệu cơ hội thị trường được xác thực.", "hypothesis", "low")]
        ),
        "threats": [_make_claim(mkt["risks"], "user_input", "high")] if mkt.get("risks") else [
            _make_claim("Rủi ro cạnh tranh giá và yêu cầu tuân thủ chặt Luật Quảng cáo / chính sách nền tảng.", "ai_insight", "medium")
        ],
    }
    swot_items = swot_struct["strengths"] + swot_struct["weaknesses"] + swot_struct["opportunities"] + swot_struct["threats"]

    # 9. USP
    usp_text = usp_in or (f"{prod_name} nổi bật với {pros}" if pros else f"Cần làm rõ điểm khác biệt kiểm chứng được của {prod_name}")
    usp_items = [
        _make_claim(usp_text, "user_input" if usp_in else "ai_insight", "high" if usp_in else "medium"),
    ]

    # 10. Positioning
    pos_items = [
        _make_claim(
            f"Định vị đề xuất cho {prod_name} ({biz_name}): tập trung giải quyết trực diện nhu cầu cốt lõi tại thị trường {region}"
            + (f" ở tầm giá {price}" if price else "") + ".",
            "ai_insight", "medium",
        ),
    ]

    # 11. Marketing Opportunities
    opp_items = []
    if mkt.get("opportunities"):
        opp_items.append(_make_claim(mkt["opportunities"], "user_input", "high"))
    if web_sources:
        opp_items.append(_make_claim(
            f"Khai thác nội dung giáo dục khách hàng bám sát tin tức ngành hàng mới nhất ({web_sources[0].get('title', '')}).",
            "sourced_data", "medium", [web_sources[0]["url"]],
        ))
    opp_items.append(_make_claim(
        f"Kết hợp bằng chứng thông số/công dụng minh bạch của {prod_name} với nội dung video ngắn (Reels/TikTok) để tăng niềm tin.",
        "ai_insight", "medium",
    ))

    # 12. Content Gap
    gap_items = []
    if comps:
        weak_notes = [f"{c['name']}: {c['weaknesses']}" for c in comp_table if c["weaknesses"] != "Chưa có dữ liệu"]
        if weak_notes:
            gap_items.append(_make_claim("Khoảng trống rút ra từ điểm yếu đối thủ: " + "; ".join(weak_notes[:3]), "user_input", "high"))
    gap_items.append(_make_claim(
        "Nội dung giải thích bằng chứng rõ ràng, không phóng đại công dụng và hướng dẫn sử dụng thực tế theo từng bối cảnh khách hàng.",
        "ai_insight", "medium",
    ))

    # 13. Recommended Channels
    user_socials = [s for s in (biz.get("social_channels") or []) if str(s).strip()]
    rec_channels = user_socials if user_socials else ["TikTok", "Facebook", "Instagram"]
    ch_items = [
        _make_claim(
            f"Kênh hiện có của doanh nghiệp: {', '.join(user_socials)}." if user_socials else "Doanh nghiệp chưa khai báo kênh sẵn có; đề xuất thử nghiệm TikTok, Facebook và Instagram ở ngân sách nhỏ trước khi mở rộng.",
            "user_input" if user_socials else "hypothesis",
            "high" if user_socials else "low",
        )
    ]

    # 14. Content Angles
    angle_strings = [
        f"Giải quyết nỗi đau trực diện bằng thông số/công dụng thực tế của {prod_name}",
        f"Minh bạch thành phần / cách hoạt động & hướng dẫn sử dụng {prod_name} đúng cách",
        f"Giải đáp hiểu lầm thường gặp trong ngành {industry} (giáo dục thị trường)",
        f"Trải nghiệm thực tế / UGC chứng minh giá trị sử dụng hằng ngày của {prod_name}",
    ]
    angle_items = [_make_claim(a, "ai_insight", "medium") for a in angle_strings]

    # 15. Risks
    risk_items = []
    if mkt.get("risks"):
        risk_items.append(_make_claim(mkt["risks"], "user_input", "high"))
    risk_items.append(_make_claim(
        "Rủi ro pháp lý quảng cáo (Luật Quảng cáo VN & chính sách Meta/TikTok): tránh tuyên bố tuyệt đối ('100%', 'số 1', 'chữa khỏi') khi không có hồ sơ kiểm định.",
        "ai_insight", "high",
    ))
    if not comps:
        risk_items.append(_make_claim(
            "Rủi ro mù thông tin cạnh tranh do chưa có dữ liệu đối thủ thực tế trong hồ sơ phân tích.",
            "ai_insight", "high",
        ))

    # 16. Strategic Recommendations
    strat_items = [
        _make_claim("Hoàn thiện các trường thông tin còn thiếu (đặc biệt dữ liệu đối thủ & giá bán) trước khi chốt ngân sách lớn.", "ai_insight", "high"),
        _make_claim(f"Chuyển trực tiếp chân dung khách hàng & USP của {prod_name} sang Campaign Builder để lập kế hoạch phân bổ ngân sách 100% và chạy thử nghiệm nội dung đa kênh.", "ai_insight", "high"),
        _make_claim("Áp dụng kiểm duyệt Brand Auditor 3 lớp cho toàn bộ bài viết, hình ảnh và kịch bản video trước khi đăng.", "ai_insight", "high"),
    ]

    sections = {
        "executive_summary": {"title": REPORT_16_SECTIONS[0][1], "summary": exec_items[0]["statement"], "items": exec_items},
        "product_analysis": {"title": REPORT_16_SECTIONS[1][1], "summary": prod_items[0]["statement"], "items": prod_items},
        "market_overview": {"title": REPORT_16_SECTIONS[2][1], "summary": mkt_items[0]["statement"], "items": mkt_items},
        "target_audience": {"title": REPORT_16_SECTIONS[3][1], "summary": aud_items[0]["statement"], "items": aud_items},
        "customer_personas": {"title": REPORT_16_SECTIONS[4][1], "summary": f"{len(personas_structured)} Customer Persona(s)", "items": persona_items, "personas": personas_structured},
        "pain_points": {"title": REPORT_16_SECTIONS[5][1], "summary": pp_items[0]["statement"], "items": pp_items},
        "competitor_benchmark": {
            "title": REPORT_16_SECTIONS[6][1],
            "summary": f"{len(comp_table)} đối thủ được phân tích" if comp_table else "Thiếu dữ liệu đối thủ — không tự bịa số liệu",
            "status": "ok" if comp_table else "insufficient_data",
            "competitors": comp_table,
            "items": comp_items,
        },
        "swot": {"title": REPORT_16_SECTIONS[7][1], "summary": f"Ma trận SWOT cho {prod_name}", "matrix": swot_struct, "items": swot_items},
        "usp": {"title": REPORT_16_SECTIONS[8][1], "summary": usp_text, "items": usp_items},
        "positioning": {"title": REPORT_16_SECTIONS[9][1], "summary": pos_items[0]["statement"], "items": pos_items},
        "marketing_opportunities": {"title": REPORT_16_SECTIONS[10][1], "summary": opp_items[0]["statement"], "items": opp_items},
        "content_gap": {"title": REPORT_16_SECTIONS[11][1], "summary": gap_items[0]["statement"], "items": gap_items},
        "recommended_channels": {"title": REPORT_16_SECTIONS[12][1], "summary": ", ".join(rec_channels), "channels": rec_channels, "items": ch_items},
        "content_angles": {"title": REPORT_16_SECTIONS[13][1], "summary": f"{len(angle_strings)} góc độ nội dung đề xuất", "angles": angle_strings, "items": angle_items},
        "risks": {"title": REPORT_16_SECTIONS[14][1], "summary": risk_items[0]["statement"], "items": risk_items},
        "strategic_recommendations": {"title": REPORT_16_SECTIONS[15][1], "summary": strat_items[0]["statement"], "items": strat_items},
    }

    return {
        "schema_version": "3.1",
        "sections_order": [k for k, _ in REPORT_16_SECTIONS],
        "sections": sections,
        "missing_information": missing_info,
        "sources": sources,
        # Giữ tương thích ngược 100% với định dạng JSON v3.0
        "product_specs": specs or benefits or prod_name,
        "target_persona": personas_structured[0]["needs"] if personas_structured else "",
        "target_personas": personas_structured,
        "pain_points": [it["statement"] for it in pp_items],
        "competitor_gaps": (
            "; ".join(f"{c['name']}: {c['weaknesses']}" for c in comp_table if c["weaknesses"] != "Chưa có dữ liệu")
            if comp_table else "Chưa có dữ liệu đối thủ (cần bổ sung để phân tích khoảng trống cạnh tranh)."
        ),
        "recommended_angles": angle_strings,
        "usp": usp_text,
        "market_summary": exec_items[0]["statement"],
    }


def run_structured_market_analysis(
    input_payload: Dict[str, Any],
    collected: Dict[str, Any],
    llm_client=None,
) -> Dict[str, Any]:
    """
    Chạy phân tích thị trường có cấu trúc 16 mục (Phase 3A).
    - Nền tảng dữ liệu thực & chống bịa số liệu đối thủ.
    - Làm giàu sâu bằng Gemini LLM (nếu có key và không ở chế độ TESTING=1), kèm hậu kiểm lọc URL giả.
    """
    sources = collected.get("sources") or []
    extracted_context = collected.get("extracted_context") or ""
    missing_info = _collect_missing_inputs(input_payload, sources)
    report = _build_deterministic_16_section_report(input_payload, sources, missing_info)
    report["web_search_used"] = bool(collected.get("web_search_used"))
    report["provider_trace"] = collected.get("provider_trace") or []
    report["llm_enhanced"] = False

    has_competitors_input = bool(
        [c for c in (input_payload.get("competitors") or []) if isinstance(c, dict) and (c.get("name") or "").strip()]
    )
    valid_urls = {str(s.get("url")).strip() for s in sources if s.get("url")}

    if llm_client and getattr(llm_client, "is_configured", False) and os.getenv("TESTING") != "1":
        sys_prompt = (
            "Bạn là Giám đốc Nghiên cứu Thị trường (Market Research Director) chuẩn kiểm toán dữ liệu.\n"
            "QUY TẮC TUYỆT ĐỐI:\n"
            "1. KHÔNG ĐƯỢC BỊA SỐ LIỆU (doanh thu, thị phần, giá đối thủ, lượng follower, tỷ lệ tăng trưởng) nếu không có trong dữ liệu đầu vào hoặc nguồn đã thu thập.\n"
            "2. Nếu danh sách đối thủ trống, mục `competitor_benchmark` PHẢI ghi nhận thiếu dữ liệu, tuyệt đối không tự nêu tên đối thủ hay số liệu đối thủ.\n"
            "3. Mỗi nhận định PHẢI gắn `evidence_type` thuộc một trong 4 loại: `sourced_data` | `user_input` | `ai_insight` | `hypothesis`, và `confidence`: `high` | `medium` | `low`.\n"
            "4. Chỉ dùng URL có thật trong danh sách NGUỒN ĐÃ THU THẬP cho `source_urls`.\n"
            "5. Trả về duy nhất JSON hợp lệ bằng tiếng Việt."
        )
        sources_summary = "\n".join(
            f"- [{s.get('source_type')}] {s.get('title')} | URL: {s.get('url')} | Truy cập: {s.get('accessed_at')} | Trích đoạn: {s.get('snippet', '')[:200]}"
            for s in sources[:12]
        ) or "(Không có nguồn ngoài)"

        user_prompt = (
            f"=== DỮ LIỆU NGƯỜI DÙNG NHẬP ===\n{__import__('json').dumps(input_payload, ensure_ascii=False)[:6000]}\n\n"
            f"=== NGUỒN ĐÃ THU THẬP THẬT ===\n{sources_summary}\n\n"
            f"=== TRÍCH XUẤT NỘI DUNG TÀI LIỆU / WEB ===\n{extracted_context[:4500]}\n\n"
            f"=== THÔNG TIN ĐANG THIẾU ===\n{', '.join(missing_info) if missing_info else 'Đầy đủ cơ bản'}\n\n"
            f"Lưu ý quan trọng về đối thủ: has_competitors_input = {has_competitors_input}.\n"
            "Hãy trả về JSON nâng cao cho các mục sau (mỗi mục có `summary` và `items`: danh sách `{statement, evidence_type, confidence, source_urls}`):\n"
            "{\n"
            '  "executive_summary": {"summary": "...", "items": [...]},\n'
            '  "product_analysis": {"summary": "...", "items": [...]},\n'
            '  "market_overview": {"summary": "...", "items": [...]},\n'
            '  "target_audience": {"summary": "...", "items": [...]},\n'
            '  "pain_points": {"summary": "...", "items": [...]},\n'
            '  "usp": {"summary": "...", "items": [...]},\n'
            '  "positioning": {"summary": "...", "items": [...]},\n'
            '  "marketing_opportunities": {"summary": "...", "items": [...]},\n'
            '  "content_gap": {"summary": "...", "items": [...]},\n'
            '  "recommended_channels": {"summary": "...", "channels": [...], "items": [...]},\n'
            '  "content_angles": {"summary": "...", "angles": [...], "items": [...]},\n'
            '  "risks": {"summary": "...", "items": [...]},\n'
            '  "strategic_recommendations": {"summary": "...", "items": [...]},\n'
            '  "additional_missing_information": ["..."]\n'
            "}"
        )
        try:
            llm_out = llm_client.call_json(sys_prompt, user_prompt)
            if isinstance(llm_out, dict):
                merge_keys = [
                    "executive_summary", "product_analysis", "market_overview", "target_audience",
                    "pain_points", "usp", "positioning", "marketing_opportunities", "content_gap",
                    "recommended_channels", "content_angles", "risks", "strategic_recommendations",
                ]
                updated_sections = 0
                for k in merge_keys:
                    sec_in = llm_out.get(k)
                    if isinstance(sec_in, dict):
                        sanitized_items = _sanitize_claims_against_sources(sec_in.get("items") or [], valid_urls)
                        if sanitized_items:
                            report["sections"][k]["items"] = sanitized_items
                            updated_sections += 1
                        if sec_in.get("summary"):
                            report["sections"][k]["summary"] = str(sec_in["summary"]).strip()
                        if k == "recommended_channels" and isinstance(sec_in.get("channels"), list) and sec_in["channels"]:
                            report["sections"][k]["channels"] = [str(c).strip() for c in sec_in["channels"] if str(c).strip()]
                        if k == "content_angles" and isinstance(sec_in.get("angles"), list) and sec_in["angles"]:
                            angles_clean = [str(a).strip() for a in sec_in["angles"] if str(a).strip()]
                            report["sections"][k]["angles"] = angles_clean
                            report["recommended_angles"] = angles_clean
                if isinstance(llm_out.get("additional_missing_information"), list):
                    for m in llm_out["additional_missing_information"]:
                        ms = str(m).strip()
                        if ms and ms not in report["missing_information"]:
                            report["missing_information"].append(ms)
                if updated_sections > 0:
                    # Đồng bộ lại v3 keys khi thực sự nhận được phản hồi cấu trúc 16 mục từ LLM
                    report["usp"] = report["sections"]["usp"]["summary"]
                    report["market_summary"] = report["sections"]["executive_summary"]["summary"]
                    report["pain_points"] = [it["statement"] for it in report["sections"]["pain_points"]["items"]]
                    report["llm_enhanced"] = True
        except Exception as e:
            logger.warning(f"LLM nâng cao báo cáo 16 mục thất bại (giữ báo cáo có cấu trúc từ nguồn thật): {e}")

    return report

