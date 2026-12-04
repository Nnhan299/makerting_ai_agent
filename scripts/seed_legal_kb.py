"""
Script nạp dữ liệu tri thức Pháp lý và Chính sách Quảng cáo (Legal Knowledge Base Seed).
Bao gồm hơn 20 điều khoản chuẩn:
1. Luật Quảng cáo Việt Nam 2012 (Điều 8: Hành vi cấm, từ ngữ so sánh nhất/tuyệt đối).
2. Nghị định 181/2013/NĐ-CP (Quy định chi tiết thi hành Luật Quảng cáo).
3. Nghị định 38/2021/NĐ-CP (Xử phạt vi phạm hành chính trong lĩnh vực văn hóa và quảng cáo).
4. Thông tư 06/2011/TT-BYT & Nghị định 15/2018/NĐ-CP (Quảng cáo Mỹ phẩm, Thực phẩm bảo vệ sức khỏe).
5. Meta Advertising Standards (Chính sách quảng cáo Facebook/Instagram về tuyên bố sai lệch, trước/sau).
6. TikTok Commercial Content Policy (Chính sách nội dung thương mại trên TikTok).
"""

import sys
import os

# Thêm root vào sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.connection import get_connection, get_db_type
from services.vector_memory import save_legal_chunk

LEGAL_RULES = [
    {
        "source_name": "Luật Quảng cáo 2012",
        "article_code": "Điều 8 Khoản 11",
        "category": "Từ ngữ tuyệt đối & So sánh",
        "content": "Nghiêm cấm quảng cáo có sử dụng các từ ngữ 'nhất', 'duy nhất', 'tốt nhất', 'số một' hoặc từ ngữ có ý nghĩa tương tự mà không có tài liệu hợp pháp chứng minh theo quy định của Bộ Văn hóa, Thể thao và Du lịch."
    },
    {
        "source_name": "Luật Quảng cáo 2012",
        "article_code": "Điều 8 Khoản 9",
        "category": "Thông tin sai sự thật",
        "content": "Quảng cáo không đúng hoặc gây nhầm lẫn về khả năng kinh doanh, khả năng cung cấp sản phẩm, hàng hóa, dịch vụ; về số lượng, chất lượng, giá, công dụng, kiểu dáng, bao bì, nhãn hiệu, xuất xứ, chủng loại."
    },
    {
        "source_name": "Luật Quảng cáo 2012",
        "article_code": "Điều 8 Khoản 10",
        "category": "Cạnh tranh không lành mạnh",
        "content": "Quảng cáo bằng cách sử dụng phương pháp so sánh trực tiếp về giá cả, chất lượng, hiệu quả sử dụng sản phẩm, hàng hóa, dịch vụ của mình với sản phẩm, hàng hóa, dịch vụ cùng loại của tổ chức, cá nhân khác."
    },
    {
        "source_name": "Nghị định 38/2021/NĐ-CP",
        "article_code": "Điều 34 Khoản 2",
        "category": "Xử phạt hành chính",
        "content": "Phạt tiền từ 10.000.000 đồng đến 20.000.000 đồng đối với hành vi quảng cáo có sử dụng các từ ngữ 'nhất', 'duy nhất', 'tốt nhất', 'số một' hoặc từ ngữ có ý nghĩa tương tự mà không có tài liệu hợp pháp chứng minh."
    },
    {
        "source_name": "Nghị định 181/2013/NĐ-CP",
        "article_code": "Điều 4",
        "category": "Quảng cáo Mỹ phẩm",
        "content": "Nội dung quảng cáo mỹ phẩm phải phù hợp với Phiếu công bố sản phẩm mỹ phẩm theo quy định của pháp luật về dược. Không được quảng cáo mỹ phẩm gây hiểu nhầm sản phẩm đó là thuốc."
    },
    {
        "source_name": "Thông tư 06/2011/TT-BYT",
        "article_code": "Điều 4 Phụ lục 03-MP",
        "category": "Từ ngữ cấm trong Mỹ phẩm",
        "content": "Cấm sử dụng các cụm từ gây nhầm lẫn mỹ phẩm với thuốc chữa bệnh như: 'trị dứt điểm', 'đặc trị', 'chữa lành', 'tái tạo tế bào gốc vĩnh viễn', 'xóa sổ mụn tận gốc'."
    },
    {
        "source_name": "Nghị định 15/2018/NĐ-CP",
        "article_code": "Điều 27",
        "category": "Quảng cáo Thực phẩm chức năng",
        "content": "Quảng cáo thực phẩm bảo vệ sức khỏe bắt buộc phải có câu khuyến cáo: 'Thực phẩm này không phải là thuốc và không có tác dụng thay thế thuốc chữa bệnh'. Đọc hoặc thể hiện rõ ràng, dễ nhìn."
    },
    {
        "source_name": "Nghị định 181/2013/NĐ-CP",
        "article_code": "Điều 5 Khoản 2",
        "category": "Quảng cáo TPCN & Dược phẩm",
        "content": "Không được sử dụng hình ảnh, uy tín, thư tín, thư cảm ơn của các đơn vị, cơ sở y tế, bác sĩ, dược sĩ, nhân viên y tế để quảng cáo thực phẩm chức năng, thực phẩm bảo vệ sức khỏe."
    },
    {
        "source_name": "Luật Bảo vệ Quyền lợi Người tiêu dùng 2023",
        "article_code": "Điều 10",
        "category": "Minh bạch giá & Khuyến mại",
        "content": "Cấm lừa dối hoặc gây nhầm lẫn cho người tiêu dùng thông qua việc cung cấp thông tin không đầy đủ, sai lệch, không chính xác về giá bán, giảm giá ảo hoặc điều kiện áp dụng khuyến mại."
    },
    {
        "source_name": "Nghị định 81/2018/NĐ-CP",
        "article_code": "Điều 7",
        "category": "Hạn mức khuyến mại",
        "content": "Mức giảm giá tối đa đối với hàng hóa, dịch vụ được khuyến mại không được vượt quá 50% giá hàng hóa, dịch vụ đó ngay trước thời gian khuyến mại (trừ các chương trình khuyến mại tập trung theo quy định)."
    },
    {
        "source_name": "Meta Advertising Standards",
        "article_code": "Section 4.1 Misleading Claims",
        "category": "Meta Ads Policy",
        "content": "Quảng cáo không được chứa các tuyên bố sai sự thật, lừa đảo hoặc gây hiểu nhầm về đặc tính sản phẩm, bao gồm các cam kết phi thực tế như 'giảm 10kg trong 3 ngày' hoặc 'kiếm 100 triệu mỗi tuần không cần vốn'."
    },
    {
        "source_name": "Meta Advertising Standards",
        "article_code": "Section 4.2 Before and After Images",
        "category": "Meta Ads Policy",
        "content": "Nghiêm cấm quảng cáo hiển thị hình ảnh 'Trước và Sau' (Before-and-After) mang tính giật gân, phóng đại hiệu quả giảm cân, làm trắng da hoặc trị sẹo gây cảm giác tiêu cực về ngoại hình cơ thể."
    },
    {
        "source_name": "Meta Advertising Standards",
        "article_code": "Section 4.7 Personal Attributes",
        "category": "Meta Ads Policy",
        "content": "Nội dung quảng cáo không được khẳng định hoặc ngụ ý về các đặc điểm cá nhân của người xem, bao gồm chủng tộc, tôn giáo, tuổi tác, xu hướng tính dục, tình trạng khuyết tật hoặc tình trạng bệnh lý."
    },
    {
        "source_name": "TikTok Commercial Content Policy",
        "article_code": "Section 3.2 Exaggerated Claims",
        "category": "TikTok Ads Policy",
        "content": "Nghiêm cấm các video quảng cáo có chứa tuyên bố phóng đại quá mức về hiệu quả của sản phẩm điện tử, công nghệ, gia dụng mà không có kiểm chứng thực tế trong video."
    },
    {
        "source_name": "TikTok Commercial Content Policy",
        "article_code": "Section 5.1 Intellectual Property",
        "category": "TikTok Ads Policy",
        "content": "Cấm sử dụng logo, nhãn hiệu hoặc hình ảnh sản phẩm của bên thứ ba trái phép để so sánh dìm hàng hoặc tạo cảm giác thương hiệu đó liên kết, tài trợ cho video quảng cáo."
    },
    {
        "source_name": "Luật An toàn Thông tin Mạng 2015",
        "article_code": "Điều 7",
        "category": "Spam & Quyền riêng tư",
        "content": "Nghiêm cấm gửi tin nhắn quảng cáo, thư điện tử quảng cáo hoặc thực hiện cuộc gọi quảng cáo khi chưa được sự đồng ý của người nhận hoặc gửi tin nhắn quảng cáo trái quy định."
    },
    {
        "source_name": "Nghị định 91/2020/NĐ-CP",
        "article_code": "Điều 9",
        "category": "Chống tin nhắn rác & Cuộc gọi rác",
        "content": "Mọi tin nhắn, bài đăng quảng cáo trực tiếp qua SMS hoặc OTT phải có chức năng từ chối nhận quảng cáo và chỉ được gửi trong khung giờ quy định từ 07 giờ 00 đến 22 giờ 00."
    },
    {
        "source_name": "Luật Dược 2016",
        "article_code": "Điều 126",
        "category": "Quảng cáo Thuốc & Y tế",
        "content": "Chỉ được quảng cáo thuốc thuộc danh mục thuốc không kê đơn do Bộ Y tế ban hành. Nghiêm cấm quảng cáo thuốc kê đơn, thuốc bị hạn chế sử dụng hoặc thuốc đang trong giai đoạn theo dõi lâm sàng."
    },
    {
        "source_name": "Nghị định 38/2021/NĐ-CP",
        "article_code": "Điều 52",
        "category": "Xử phạt vi phạm TPCN",
        "content": "Phạt tiền từ 20.000.000 đồng đến 30.000.000 đồng đối với hành vi quảng cáo thực phẩm chức năng không có thông tin khuyến cáo 'Sản phẩm này không phải là thuốc và không có tác dụng thay thế thuốc chữa bệnh'."
    },
    {
        "source_name": "Luật Thương mại 2005",
        "article_code": "Điều 109",
        "category": "Các quảng cáo thương mại bị cấm",
        "content": "Cấm quảng cáo thương mại nhằm cạnh tranh không lành mạnh; quảng cáo sai sự thật; quảng cáo xúc phạm danh dự, uy tín của tổ chức, danh dự, nhân phẩm của cá nhân khác."
    },
    {
        "source_name": "Luật Quảng cáo 2012",
        "article_code": "Điều 19",
        "category": "Yêu cầu về nội dung quảng cáo",
        "content": "Nội dung quảng cáo phải bảo đảm trung thực, chính xác, rõ ràng; không gây thiệt hại cho người sản xuất, kinh doanh và người tiếp nhận quảng cáo. Tài liệu chứng minh chất lượng phải có sẵn khi cơ quan chức năng yêu cầu."
    },
    {
        "source_name": "Luật Quảng cáo sửa đổi 75/2025/QH15",
        "article_code": "Điều 15a Khoản 1-2 (Hiệu lực 01/01/2026)",
        "category": "Trách nhiệm KOL/KOC & Người chuyển tải quảng cáo",
        "content": "Người chuyển tải sản phẩm quảng cáo (KOL, KOC, người có ảnh hưởng, reviewer, streamer) có nghĩa vụ xác minh độ tin cậy của người quảng cáo và kiểm tra tài liệu hợp pháp về sản phẩm, hàng hóa, dịch vụ trước khi quảng cáo; chịu trách nhiệm pháp lý liên đới nếu giới thiệu sai sự thật về công dụng, chất lượng sản phẩm."
    },
    {
        "source_name": "Luật Quảng cáo sửa đổi 75/2025/QH15",
        "article_code": "Điều 15a Khoản 3 (Hiệu lực 01/01/2026)",
        "category": "Trải nghiệm thực tế & Gắn nhãn tài trợ KOL/KOC",
        "content": "Người có ảnh hưởng khi chuyển tải sản phẩm quảng cáo không được giới thiệu sản phẩm nếu chưa sử dụng hoặc chưa hiểu rõ về sản phẩm; bắt buộc phải thông báo rõ ràng, công khai về việc nội dung là quảng cáo hoặc được tài trợ (nhãn #QuảngCáo, Được tài trợ, #Ad) trước và trong khi thực hiện."
    },
    {
        "source_name": "Luật Quảng cáo sửa đổi 75/2025/QH15",
        "article_code": "Điều 23 (Sửa đổi 2025)",
        "category": "Quảng cáo trên mạng & Mạng xã hội",
        "content": "Hoạt động quảng cáo trên mạng bao gồm báo điện tử, trang thông tin điện tử, mạng xã hội, ứng dụng trực tuyến và nền tảng số phải có dấu hiệu nhận diện rõ ràng bằng chữ số, chữ viết, ký hiệu hoặc hình ảnh phân biệt nội dung quảng cáo với nội dung thông thường; phải lưu giữ hồ sơ xác minh nội dung quảng cáo."
    },
    {
        "source_name": "Nghị định 342/2025/NĐ-CP",
        "article_code": "Điều 17 (Hiệu lực 15/02/2026)",
        "category": "Thời gian chờ tắt quảng cáo mạng & Trải nghiệm người dùng",
        "content": "Quảng cáo không ở vùng cố định trên mạng (video, pop-up, chuyển cảnh) phải thiết kế biểu tượng và tính năng cho phép người dùng tắt quảng cáo dễ dàng; thời gian chờ tắt quảng cáo tối đa không vượt quá 05 giây đối với quảng cáo hình ảnh chuyển động/video theo quy định chi tiết hướng dẫn Luật Quảng cáo sửa đổi."
    },
    {
        "source_name": "Nghị định 342/2025/NĐ-CP",
        "article_code": "Điều 19 (Hiệu lực 15/02/2026)",
        "category": "Cơ chế ngăn chặn & Gỡ bỏ quảng cáo vi phạm trên mạng",
        "content": "Người kinh doanh dịch vụ quảng cáo, người phát hành và nền tảng số phải có cơ chế tiếp nhận báo cáo và thực hiện ngăn chặn, gỡ bỏ nội dung quảng cáo vi phạm pháp luật theo yêu cầu của cơ quan nhà nước có thẩm quyền đúng thời hạn; không đặt quảng cáo vào nội dung vi phạm pháp luật."
    }
]


def seed_legal_knowledge_base():
    """Nạp bổ sung (idempotent) các điều khoản luật còn thiếu vào legal_knowledge_chunks."""
    conn = get_connection()
    cursor = conn.cursor()
    existing_keys = set()
    try:
        cursor.execute("SELECT source_name, article_code FROM legal_knowledge_chunks")
        for r in cursor.fetchall():
            if isinstance(r, dict):
                existing_keys.add((str(r.get("source_name") or ""), str(r.get("article_code") or "")))
            else:
                existing_keys.add((str(r[0] or ""), str(r[1] or "")))
    finally:
        conn.close()

    missing = [r for r in LEGAL_RULES if (r["source_name"], r["article_code"]) not in existing_keys]
    if not missing:
        print(f"[INFO] Bang legal_knowledge_chunks da co du {len(existing_keys)} dieu khoan (bao gom Luat 75/2025 & ND 342/2025).")
        return len(existing_keys)

    print(f"[*] Bat dau nap bo sung {len(missing)}/{len(LEGAL_RULES)} dieu khoan phap ly vao legal_knowledge_chunks...")
    added = 0
    for idx, rule in enumerate(missing, 1):
        try:
            save_legal_chunk(
                source_name=rule["source_name"],
                article_code=rule["article_code"],
                category=rule["category"],
                content=rule["content"]
            )
            added += 1
            print(f"  [+] ({idx}/{len(missing)}) Da nap: [{rule['article_code']}] {rule['source_name']}")
        except Exception as e:
            print(f"  [-] Loi khi nap {rule['article_code']}: {e}")

    print(f"[OK] Da nap thanh cong {added}/{len(missing)} dieu khoan phap ly moi vao vector database.")
    return added


if __name__ == "__main__":
    seed_legal_knowledge_base()
