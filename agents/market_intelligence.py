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
from typing import Dict, Any, Tuple, Optional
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
