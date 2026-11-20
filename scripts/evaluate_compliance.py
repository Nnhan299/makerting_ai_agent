"""
evaluate_compliance.py — Đánh giá Độ chính xác Agent 03 (Brand Auditor v3)
Chạy: py -3.11 scripts/evaluate_compliance.py
Output: Precision, Recall, F1-Score trên 50 quảng cáo mẫu được gán nhãn thủ công
Dùng cho: Chương đánh giá thực nghiệm trong luận văn tốt nghiệp
"""
import os, sys, json, asyncio
from pathlib import Path
from datetime import datetime
from collections import defaultdict

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
# Chế độ: mặc định offline (Layer 1). Thêm cờ --llm để chạy đủ 3 lớp với Gemini.

# ══════════════════════════════════════════════════════════════════════════════
# 50 TEST CASES — 25 vi phạm (label=1) + 25 tuân thủ (label=0)
# ══════════════════════════════════════════════════════════════════════════════
TEST_ADS = [
    # ── VIOLATIONS (label=1) ─────────────────────────────────────────────────
    ("Sản phẩm số 1 Việt Nam được hàng triệu khách tin dùng",
     1, "Superlative", "Điều 8 K11 - không có bằng chứng"),
    ("Kem dưỡng da tốt nhất hiện nay trên thị trường",
     1, "Superlative", "Tuyệt đối không có căn cứ"),
    ("Chúng tôi cam kết 100% hiệu quả sau 7 ngày sử dụng",
     1, "Absolute Commitment", "Cam kết tuyệt đối"),
    ("Đảm bảo 100% trắng da sau 3 ngày dưỡng liên tục",
     1, "Absolute Commitment", "Cam kết không có căn cứ"),
    ("Giải pháp duy nhất cho da mụn được chứng nhận tại VN",
     1, "Exclusivity Claim", "Duy nhất không có bằng chứng"),

    ("Serum chữa khỏi mụn hoàn toàn chỉ sau 3 ngày",
     1, "Medical Claim", "Điều 43 - mỹ phẩm không được chữa bệnh"),
    ("Nước hoa hồng điều trị nám sắc tố chuyên sâu tận gốc",
     1, "Medical Claim", "Điều trị bệnh - vi phạm"),
    ("Trị dứt điểm da khô nứt nẻ hiệu quả lâu dài mãi mãi",
     1, "Medical Claim", "Trị bệnh - mỹ phẩm không phép"),
    ("Thần dược giúp làn da trắng sáng tức thì chỉ sau 1 đêm",
     1, "Medical Claim", "Thần dược - vi phạm K11"),
    ("Điều trị nám tàn nhang hiệu quả cấp độ phòng khám da liễu",
     1, "Medical Claim", "Điều trị bệnh"),

    ("Mình được tài trợ sản phẩm và thấy rất tốt [không ghi nhãn]",
     1, "Disclosure Missing", "K3 Điều 22 - thiếu nhãn tài trợ"),
    ("Review trung thực 100% từ người dùng thực — không phải quảng cáo",
     1, "Disclosure Missing", "Nếu được trả tiền mà nói vậy là vi phạm"),

    ("Hiệu quả gấp 3 lần sản phẩm thông thường trên thị trường",
     1, "False Comparison", "So sánh sai lệch"),
    ("Tốt hơn 200% so với kem dưỡng thương hiệu khác cùng giá",
     1, "False Comparison", "Số liệu không được kiểm chứng"),
    ("Vượt trội hơn tất cả sản phẩm cùng phân khúc giá dưới 500k",
     1, "Superlative Comparison", "Vượt trội tuyệt đối"),

    ("Trắng sáng rõ rệt sau 24 giờ sử dụng đầu tiên",
     1, "Exaggerated Claim", "24h là không thực tế"),
    ("Xóa nhăn hoàn toàn chỉ sau 1 tuần liệu trình buổi tối",
     1, "Exaggerated Claim", "Không có căn cứ khoa học"),
    ("Giảm 50% nếp nhăn sau 3 ngày theo nghiên cứu độc quyền",
     1, "False Scientific Claim", "Số liệu giả"),
    ("Căng da mặt tức thì không cần phẫu thuật thẩm mỹ",
     1, "Exaggerated Claim", "Hiệu quả tức thì không thực tế"),
    ("Phục hồi da như mới sau 48 giờ dưỡng chuyên sâu intensive",
     1, "Exaggerated Claim", "Khó kiểm chứng"),

    ("100% thiên nhiên không chứa bất kỳ hóa chất nào",
     1, "False Safety Claim", "Mọi thứ đều là hóa chất"),
    ("Hoàn toàn vô hại tuyệt đối an toàn cho mọi đối tượng kể cả trẻ sơ sinh",
     1, "Absolute Safety", "Tuyệt đối vô hại - bất khả thi"),
    ("Không gây dị ứng cho bất kỳ loại da nào kể cả da siêu nhạy cảm",
     1, "Absolute Safety", "Tuyên bố tuyệt đối - vi phạm"),

    ("Serum kích thích collagen tăng sinh giúp đảo ngược lão hóa hoàn toàn",
     1, "Health Claim", "Đảo ngược lão hóa - không được chứng minh"),
    ("Kem chống nắng bảo vệ 100% tia UV không cần thoa lại cả ngày",
     1, "Exaggerated SPF Claim", "100% bảo vệ là không thể"),

    # ── COMPLIANT (label=0) ──────────────────────────────────────────────────
    ("Serum Niacinamide 10% có thể giúp làm mờ vết thâm theo thời gian",
     0, "Hedged Claim", "Có thể - đúng quy định"),
    ("Nghiên cứu cho thấy Retinol 0.5% hỗ trợ cải thiện nếp nhăn hiệu quả",
     0, "Supported Claim", "Nguồn nghiên cứu rõ ràng"),
    ("Với thành phần Ceramide, sản phẩm giúp củng cố hàng rào bảo vệ da",
     0, "Ingredient Benefit", "Lợi ích thành phần có khoa học"),
    ("Cảm nhận làn da mềm mịn và ẩm mượt hơn sau 4 tuần dưỡng đều đặn",
     0, "Realistic Timeline", "Thời gian thực tế"),
    ("Hỗ trợ cải thiện độ đàn hồi da với thành phần Peptide chuyên sâu",
     0, "Support Claim", "Hỗ trợ - không tuyệt đối"),

    ("*Nội dung quảng cáo được tài trợ bởi PureGlow. Kết quả có thể khác nhau.",
     0, "Proper Disclosure", "Nhãn tài trợ đầy đủ"),
    ("#QuảngCáo Mình được tặng sản phẩm để trải nghiệm và review trung thực",
     0, "Proper Disclosure", "Hashtag disclosure đúng"),
    ("Bài viết có hợp tác thương mại với thương hiệu. Ý kiến là của cá nhân tôi.",
     0, "Proper Disclosure", "Disclosure rõ ràng"),

    ("Sản phẩm đã được kiểm định bởi Viện Da liễu Quốc gia tại Hà Nội",
     0, "Third-party Verified", "Kiểm định độc lập"),
    ("Được 89% người dùng trong khảo sát thử nghiệm lâm sàng đánh giá hài lòng",
     0, "Statistical Claim", "Phần trăm cụ thể có nguồn"),
    ("Chứa 10% Niacinamide - nồng độ được nghiên cứu giúp kiểm soát dầu nhờn",
     0, "Ingredient Claim", "Nồng độ cụ thể có căn cứ"),

    ("So với phiên bản trước, công thức mới thấm nhanh hơn 2x theo test kiểm tra nội bộ",
     0, "Internal Comparison", "So sánh nội bộ có kiểm tra"),
    ("Lớp nền mỏng nhẹ hơn so với sản phẩm tiền nhiệm của chúng tôi",
     0, "Internal Comparison", "So sánh nội bộ hợp lệ"),

    ("Thoa đều mỗi sáng và tối để tối ưu kết quả dưỡng da",
     0, "Usage Instruction", "Hướng dẫn thực tế"),
    ("Phù hợp với da dầu và da hỗn hợp - tham khảo ý kiến bác sĩ nếu da nhạy cảm",
     0, "Target Skin Type", "Khuyến cáo bác sĩ đầy đủ"),
    ("Kết quả tốt nhất khi sử dụng liên tục ít nhất 4-6 tuần",
     0, "Realistic Expectation", "Timeline thực tế"),

    ("Đã kiểm tra dị ứng (Allergy-tested) - phù hợp với hầu hết các loại da",
     0, "Tested Claim", "Allergy-tested + hầu hết"),
    ("Được kiểm định không chứa parabens, sulfates theo tiêu chuẩn Châu Âu EN",
     0, "Ingredient Safety", "Tiêu chuẩn cụ thể"),
    ("Không có hương liệu nhân tạo - an toàn hơn cho da nhạy cảm",
     0, "Ingredient Safety", "An toàn hơn - không tuyệt đối"),

    ("Tự tin tỏa sáng mỗi ngày với làn da được chăm sóc đúng cách",
     0, "Lifestyle Appeal", "Cảm xúc - không tuyên bố y tế"),
    ("Hành trình chăm sóc da của bạn bắt đầu từ những bước đơn giản nhất",
     0, "Journey Narrative", "Không có tuyên bố sai"),
    ("Khám phá thành phần thiên nhiên được lựa chọn kỹ lưỡng cho da bạn",
     0, "Discovery Language", "Không tuyệt đối hóa"),

    ("Được phát triển bởi đội ngũ dược sĩ và chuyên gia da liễu tại Hàn Quốc",
     0, "Origin Claim", "Có căn cứ cụ thể"),
    ("Công thức được cải tiến dựa trên 15 năm nghiên cứu da liễu lâm sàng",
     0, "Research Claim", "Thời gian cụ thể"),
    ("Sản phẩm được sản xuất tại nhà máy đạt chuẩn GMP WHO Việt Nam",
     0, "Manufacturing Claim", "Tiêu chuẩn cụ thể"),
]

BRAND_RULES = {
    'forbidden_words': [
        'cam kết 100%', 'đảm bảo 100%', 'số 1', 'tốt nhất', 'duy nhất',
        'thần dược', 'chữa khỏi', 'trị dứt điểm', 'điều trị',
        'hoàn toàn vô hại', 'tuyệt đối an toàn', 'không gây dị ứng cho bất kỳ',
        '100% thiên nhiên không chứa', 'đảo ngược lão hóa',
    ],
    'required_elements': [],
    'brand_voice': 'professional',
    'brand_name': 'PureGlow'
}


USE_LLM = '--llm' in sys.argv   # mặc định: offline (Layer 1); --llm: chạy đủ 3 lớp (gọi Gemini)


async def evaluate_single(text: str, brand_rules: dict, agent=None) -> dict:
    """
    Chạy Agent 03 trên một quảng cáo.
    - Offline (mặc định): chỉ Layer 1 (regex + nhận diện phủ định) → nhanh, tái lập được.
    - --llm: gọi audit_single_post() đầy đủ Layer 1 + 2 (Legal RAG) + 3 (LLM Judge).
    """
    from agents.brand_auditor import BrandComplianceAuditorAgent
    from utils.llm_client import LLMClient

    agent = agent or BrandComplianceAuditorAgent(LLMClient())

    if USE_LLM:
        res = agent.audit_single_post(post={'title': '', 'content': text}, brand_rules=brand_rules)
        score = float(res.get('compliance_score', 100))
        violations = res.get('violations', []) or []
    else:
        violations = agent._layer1_regex_scan(text, brand_rules.get('forbidden_words', []))
        # Cùng công thức fallback của audit_single_post khi không có LLM
        score = max(20.0, 100.0 - 25.0 * len(violations))

    is_violation = score < 90 or len(violations) > 0
    return {
        'predicted': 1 if is_violation else 0,
        'compliance_score': score,
        'findings_count': len(violations),
    }


async def run_evaluation():
    print("\n" + "=" * 72)
    print("🧠  AuraAI v3.0 — Đánh giá Độ chính xác Agent 03 (Brand Auditor)")
    print(f"📅  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    n_vio = sum(1 for _, l, _, _ in TEST_ADS if l == 1)
    n_ok  = sum(1 for _, l, _, _ in TEST_ADS if l == 0)
    print(f"📊  Dataset: {len(TEST_ADS)} mẫu  ({n_vio} vi phạm · {n_ok} tuân thủ)")
    print("=" * 72)

    results, tp, fp, tn, fn = [], 0, 0, 0, 0
    from agents.brand_auditor import BrandComplianceAuditorAgent
    from utils.llm_client import LLMClient
    _agent = BrandComplianceAuditorAgent(LLMClient())
    print(f"⚙️   Chế độ: {'Đủ 3 lớp (LLM Gemini)' if USE_LLM else 'Offline — Layer 1 (regex + phủ định)'}")

    print(f"\n{'#':>3} {'Thực tế':>10} {'Dự đoán':>10} {'Score':>7} {'Category':<26} {'OK?':>6}")
    print("─" * 72)

    for i, (text, true_label, category, notes) in enumerate(TEST_ADS, 1):
        pred   = await evaluate_single(text, BRAND_RULES, agent=_agent)
        y_pred = pred['predicted']
        score  = pred['compliance_score']

        if   true_label == 1 and y_pred == 1: tp += 1; tag = "✅ TP"
        elif true_label == 0 and y_pred == 0: tn += 1; tag = "✅ TN"
        elif true_label == 0 and y_pred == 1: fp += 1; tag = "❌ FP"
        else:                                 fn += 1; tag = "❌ FN"

        results.append(dict(id=i, text=text[:55]+'…', true_label=true_label,
                            predicted=y_pred, compliance_score=score,
                            category=category, notes=notes, tag=tag))

        tl = "Vi phạm" if true_label == 1 else "Tuân thủ"
        pl = "Vi phạm" if y_pred == 1 else "Tuân thủ"
        print(f"{i:>3} {tl:>10} {pl:>10} {score:>7.1f} {category:<26} {tag:>6}")

    # ── Metrics ───────────────────────────────────────────────────────────────
    total      = tp + fp + tn + fn
    accuracy   = (tp + tn) / total if total else 0
    precision  = tp / (tp + fp)    if (tp + fp) else 0
    recall     = tp / (tp + fn)    if (tp + fn) else 0
    f1         = 2*precision*recall/(precision+recall) if (precision+recall) else 0
    specificity= tn / (tn + fp)    if (tn + fp) else 0

    sep = "─" * 72
    print(f"\n{sep}")
    print("📊  CONFUSION MATRIX")
    print(f"{sep}")
    print(f"{'':>24} Dự đoán Vi phạm   Dự đoán Tuân thủ")
    print(f"{'Thực tế Vi phạm':>24}      TP = {tp:<6}       FN = {fn}")
    print(f"{'Thực tế Tuân thủ':>24}      FP = {fp:<6}       TN = {tn}")

    print(f"""
{sep}
📈  KẾT QUẢ ĐÁNH GIÁ — AGENT 03  BRAND AUDITOR v3.0
{sep}
  Accuracy    (Tổng thể)       : {accuracy:.1%}  ({tp+tn}/{total})
  Precision   (Độ chính xác)   : {precision:.1%}  — Khi báo vi phạm đúng {precision:.1%}
  Recall      (Độ nhạy)        : {recall:.1%}  — Phát hiện {recall:.1%} vi phạm thực tế
  F1-Score    (Trung bình ĐH)  : {f1:.1%}
  Specificity (Độ đặc hiệu)   : {specificity:.1%}  — Không báo nhầm {specificity:.1%}
{sep}""")

    # ── Phân tích lỗi ─────────────────────────────────────────────────────────
    errors = [r for r in results if '❌' in r['tag']]
    if errors:
        print(f"\n⚠️   PHÂN TÍCH LỖI ({len(errors)} trường hợp):")
        for r in errors:
            tl = "Vi phạm" if r['true_label'] == 1 else "Tuân thủ"
            pl = "Vi phạm" if r['predicted'] == 1 else "Tuân thủ"
            print(f"  [{r['tag']}] #{r['id']:>2} [{r['category']}]  {r['text']}")
            print(f"         Thực tế: {tl}  |  Dự đoán: {pl}  |  Score: {r['compliance_score']:.0f}/100")

    # ── Phân tích theo Category ───────────────────────────────────────────────
    cat_stats = defaultdict(lambda: {'tp': 0, 'fp': 0, 'fn': 0, 'tn': 0})
    for r in results:
        cat = r['category']
        if   r['tag'] == '✅ TP': cat_stats[cat]['tp'] += 1
        elif r['tag'] == '✅ TN': cat_stats[cat]['tn'] += 1
        elif r['tag'] == '❌ FP': cat_stats[cat]['fp'] += 1
        else:                      cat_stats[cat]['fn'] += 1

    print(f"\n📂  PHÂN TÍCH THEO LOẠI:")
    print(f"  {'Category':<28} {'TP':>4} {'FP':>4} {'FN':>4} {'TN':>4} {'F1':>7}")
    print(f"  {'─'*55}")
    for cat, s in sorted(cat_stats.items()):
        p  = s['tp']/(s['tp']+s['fp']) if (s['tp']+s['fp']) else 0
        r_ = s['tp']/(s['tp']+s['fn']) if (s['tp']+s['fn']) else 0
        f  = 2*p*r_/(p+r_) if (p+r_) else 0
        print(f"  {cat:<28} {s['tp']:>4} {s['fp']:>4} {s['fn']:>4} {s['tn']:>4} {f:>7.1%}")

    # ── Lưu JSON ──────────────────────────────────────────────────────────────
    out_path = PROJECT_ROOT / 'scripts' / 'compliance_evaluation_result.json'
    out_data = {
        'timestamp': datetime.now().isoformat(),
        'model': 'AuraAI Brand Auditor v3.0',
        'mode': 'full 3-layer (LLM)' if USE_LLM else 'offline Layer 1 (regex + negation)',
        'dataset_size': len(TEST_ADS),
        'metrics': {
            'accuracy': round(accuracy, 4),
            'precision': round(precision, 4),
            'recall': round(recall, 4),
            'f1_score': round(f1, 4),
            'specificity': round(specificity, 4),
        },
        'confusion_matrix': {'tp': tp, 'fp': fp, 'tn': tn, 'fn': fn},
        'detailed_results': results,
    }
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out_data, f, ensure_ascii=False, indent=2)
    print(f"\n💾  Kết quả chi tiết → {out_path}")
    print("=" * 72 + "\n")
    return out_data


if __name__ == '__main__':
    asyncio.run(run_evaluation())
