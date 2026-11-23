import React, { useState, useEffect, useMemo } from 'react';
import {
  Sparkles,
  Upload,
  Image as ImageIcon,
  Wand2,
  Check,
  AlertCircle,
  AlertTriangle,
  ShieldCheck,
  Sliders,
  X,
  Download,
  RefreshCw,
  Info,
  CheckCircle2,
  Lock,
  History,
  Trash2,
  DollarSign,
  Cpu
} from 'lucide-react';
import {
  uploadProductMedia,
  generateImageVariants,
  aiPromptAssist,
  getImageStyles,
  getImageProviderStatus,
  getMediaAssets,
  getImageJobs
} from '../api';

const DRAFT_STORAGE_KEY = 'aura_image_studio_draft_v31';

const FALLBACK_INDUSTRIES = [
  { id: 'cosmetics', name: 'Mỹ phẩm & Chăm sóc da', default_setting: 'Bục đá travertine sáng, giọt sương mai và ánh nắng xuyên rèm', default_style: 'skincare_glow' },
  { id: 'fashion', name: 'Thời trang & Dệt may', default_setting: 'Không gian studio editorial tối giản với ánh sáng tự nhiên', default_style: 'fashion_lookbook' },
  { id: 'electronics', name: 'Điện tử & Công nghệ', default_setting: 'Mặt bàn nhám dark metallic, ánh sáng rim-light sắc nét', default_style: 'tech_showcase' },
  { id: 'fnb', name: 'Ẩm thực & Đồ uống (F&B)', default_setting: 'Bàn gỗ ấm áp, ánh sáng cửa sổ tự nhiên', default_style: 'food_styling_appetizing' },
  { id: 'general', name: 'Đa ngành / Tiêu dùng tổng hợp', default_setting: 'Bục bệ studio tối giản, ánh sáng khuếch tán mềm mại', default_style: 'studio_minimal' },
];

export default function AiImageStudioModal({ isOpen, onClose, post, campaign, onApplyImage }) {
  // === TẤT CẢ HOOKS PHẢI ĐẶT TRƯỚC ĐIỀU KIỆN `if (!isOpen) return null` ===
  const [activeStep, setActiveStep] = useState(1); // 1: Setup, 2: Prompt & Tóm tắt, 3: Biến thể, 4: Lịch sử
  const [isAdvanced, setIsAdvanced] = useState(false);

  // Catalog động từ Backend
  const [industriesList, setIndustriesList] = useState(FALLBACK_INDUSTRIES);
  const [stylesList, setStylesList] = useState([]);
  const [ratiosList, setRatiosList] = useState([
    { ratio: '1:1', width: 1080, height: 1080 },
    { ratio: '4:5', width: 1080, height: 1350 },
    { ratio: '3:4', width: 1080, height: 1440 },
    { ratio: '9:16', width: 1080, height: 1920 },
    { ratio: '16:9', width: 1920, height: 1080 },
  ]);
  const [objectivesList, setObjectivesList] = useState([]);
  const [charactersList, setCharactersList] = useState([]);
  const [compositionsList, setCompositionsList] = useState([]);
  const [providerStatus, setProviderStatus] = useState(null);

  // Cơ bản
  const [industry, setIndustry] = useState('cosmetics');
  const [brandName, setBrandName] = useState((campaign && campaign.name) || 'PureGlow');
  const [productName, setProductName] = useState((campaign && campaign.product_name) || (post && post.title) || '');
  const [productDesc, setProductDesc] = useState('');
  const [usp, setUsp] = useState('');
  const [keyMessage, setKeyMessage] = useState('');
  const [objective, setObjective] = useState('product_showcase');
  const [selectedStyles, setSelectedStyles] = useState(['studio_minimal']);
  const [setting, setSetting] = useState('');
  const [aspectRatio, setAspectRatio] = useState('1:1');
  const [variantsCount, setVariantsCount] = useState(3);
  const [creativeMode, setCreativeMode] = useState('composite'); // composite | ai_redraw_experimental | graphic_poster
  const [providerChoice, setProviderChoice] = useState('auto');
  const [allowLocalFallback, setAllowLocalFallback] = useState(true);
  const [beforeAfterConfirmed, setBeforeAfterConfirmed] = useState(false);

  // Nâng cao
  const [characterOption, setCharacterOption] = useState('none');
  const [characterDetails, setCharacterDetails] = useState('');
  const [compositionOption, setCompositionOption] = useState('close_up');
  const [includeText, setIncludeText] = useState(false); // Mặc định TẮT theo Phase 1.3
  const [badgeText, setBadgeText] = useState('');
  const [sloganText, setSloganText] = useState('');
  const [ctaText, setCtaText] = useState('');
  const [resolution, setResolution] = useState('standard');
  const [creativity, setCreativity] = useState(0.5);
  const [fidelity, setFidelity] = useState(0.9);
  const [realism, setRealism] = useState(0.9);
  const [aiDisclosureLabel, setAiDisclosureLabel] = useState(true);

  // 4 nhóm ảnh đầu vào riêng biệt (Phase 1.2)
  const [uploadedProduct, setUploadedProduct] = useState(null);
  const [styleRef, setStyleRef] = useState(null);
  const [layoutRef, setLayoutRef] = useState(null);
  const [modelRef, setModelRef] = useState(null);
  const [modelRightsConfirmed, setModelRightsConfirmed] = useState(false);
  const [uploadingSlot, setUploadingSlot] = useState(null);

  // Prompt Assist (Bước 2)
  const [promptText, setPromptText] = useState('');
  const [negPromptText, setNegPromptText] = useState('');
  const [isGeneratingPrompt, setIsGeneratingPrompt] = useState(false);

  // Kết quả sinh biến thể (Bước 3)
  const [isGeneratingImages, setIsGeneratingImages] = useState(false);
  const [variantsResult, setVariantsResult] = useState([]);
  const [selectedVariantUrl, setSelectedVariantUrl] = useState(null);
  const [requiresPackagingCheck, setRequiresPackagingCheck] = useState(false);
  const [packagingVerified, setPackagingVerified] = useState(false);
  const [statusMsg, setStatusMsg] = useState(null); // { type: 'ok'|'err'|'warn', text: string }

  // Lịch sử (Bước 4)
  const [historyAssets, setHistoryAssets] = useState([]);
  const [historyJobs, setHistoryJobs] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  // Tải catalog + trạng thái provider + khôi phục bản nháp khi mở modal
  useEffect(() => {
    if (!isOpen) return;
    let mounted = true;

    getImageStyles().then(res => {
      if (!mounted || !res) return;
      if (Array.isArray(res.styles) && res.styles.length) setStylesList(res.styles);
      if (Array.isArray(res.aspect_ratios) && res.aspect_ratios.length) setRatiosList(res.aspect_ratios);
      if (Array.isArray(res.industries) && res.industries.length) setIndustriesList(res.industries);
      if (Array.isArray(res.objectives) && res.objectives.length) setObjectivesList(res.objectives);
      if (Array.isArray(res.characters) && res.characters.length) setCharactersList(res.characters);
      if (Array.isArray(res.compositions) && res.compositions.length) setCompositionsList(res.compositions);
    });

    getImageProviderStatus().then(st => {
      if (mounted && st) setProviderStatus(st);
    });

    // Khôi phục bản nháp tự động (Quy tắc A3.19)
    try {
      const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
      if (raw) {
        const d = JSON.parse(raw);
        if (d.industry) setIndustry(d.industry);
        if (d.brandName) setBrandName(d.brandName);
        if (d.productName) setProductName(d.productName);
        if (d.productDesc) setProductDesc(d.productDesc);
        if (d.usp) setUsp(d.usp);
        if (d.keyMessage) setKeyMessage(d.keyMessage);
        if (d.objective) setObjective(d.objective);
        if (Array.isArray(d.selectedStyles) && d.selectedStyles.length) setSelectedStyles(d.selectedStyles);
        if (d.setting) setSetting(d.setting);
        if (d.aspectRatio) setAspectRatio(d.aspectRatio);
        if (d.variantsCount) setVariantsCount(d.variantsCount);
      } else if (campaign || post) {
        setProductName((campaign && campaign.product_name) || (post && post.title) || 'Sản phẩm thương mại');
        setBrandName((campaign && campaign.name) || '');
      }
    } catch {
      // ignore draft parse errors
    }

    return () => { mounted = false; };
  }, [isOpen, campaign?.id, post?.id]);

  // Tự động lưu nháp khi form thay đổi
  useEffect(() => {
    if (!isOpen) return;
    try {
      localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify({
        industry, brandName, productName, productDesc, usp, keyMessage,
        objective, selectedStyles, setting, aspectRatio, variantsCount
      }));
    } catch {
      // ignore storage quota
    }
  }, [isOpen, industry, brandName, productName, productDesc, usp, keyMessage, objective, selectedStyles, setting, aspectRatio, variantsCount]);

  // Tải lịch sử khi chuyển sang tab 4
  useEffect(() => {
    if (!isOpen || activeStep !== 4) return;
    let mounted = true;
    setLoadingHistory(true);
    Promise.all([
      getMediaAssets({ campaign_id: campaign?.id, limit: 30 }),
      getImageJobs({ campaign_id: campaign?.id, limit: 20 })
    ]).then(([assets, jobs]) => {
      if (!mounted) return;
      setHistoryAssets(Array.isArray(assets) ? assets : []);
      setHistoryJobs(Array.isArray(jobs) ? jobs : []);
      setLoadingHistory(false);
    });
    return () => { mounted = false; };
  }, [isOpen, activeStep, campaign?.id]);

  // Lọc danh sách phong cách theo preset ngành hàng đang chọn
  const filteredStyles = useMemo(() => {
    return stylesList.filter(st => {
      const inds = st.industries || ['all'];
      return inds.includes('all') || inds.includes(industry);
    });
  }, [stylesList, industry]);

  const currentIndustryMeta = useMemo(
    () => industriesList.find(i => i.id === industry) || FALLBACK_INDUSTRIES[0],
    [industriesList, industry]
  );

  // Ước tính chi phí trước khi chạy
  const estimatedCostUsd = useMemo(() => {
    if (
      creativeMode === 'graphic_poster' ||
      providerChoice === 'studio_composite_local' ||
      providerChoice === 'graphic' ||
      providerChoice === 'cloudflare_flux'
    ) {
      return 0;
    }
    if (providerChoice === 'auto' && providerStatus?.recommended_active_provider === 'cloudflare_flux') {
      return 0;
    }
    const unit = providerChoice === 'openai_image' ? 0.04 : 0.039;
    return Number((unit * variantsCount).toFixed(3));
  }, [creativeMode, providerChoice, variantsCount, providerStatus?.recommended_active_provider]);

  if (!isOpen) return null;

  const handleIndustryChange = (newInd) => {
    setIndustry(newInd);
    const meta = industriesList.find(i => i.id === newInd);
    if (meta && !setting) setSetting(meta.default_setting || '');
    if (meta && meta.default_style) setSelectedStyles([meta.default_style]);
  };

  const toggleStyle = (styleId) => {
    setSelectedStyles(prev => {
      if (prev.includes(styleId)) {
        return prev.length > 1 ? prev.filter(s => s !== styleId) : prev;
      }
      if (prev.length >= 3) return [...prev.slice(1), styleId];
      return [...prev, styleId];
    });
  };

  const handleClearDraft = () => {
    localStorage.removeItem(DRAFT_STORAGE_KEY);
    setProductDesc('');
    setUsp('');
    setKeyMessage('');
    setSetting('');
    setPromptText('');
    setNegPromptText('');
    setStatusMsg({ type: 'ok', text: 'Đã xóa bản nháp đã lưu.' });
  };

  // Upload chung cho 4 loại ảnh đầu vào
  const handleAssetUpload = async (e, assetType) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;

    if (assetType === 'model_reference' && !modelRightsConfirmed) {
      setStatusMsg({
        type: 'err',
        text: 'Vui lòng đánh dấu xác nhận quyền sử dụng hợp pháp trước khi tải ảnh người mẫu tham chiếu.'
      });
      return;
    }

    setUploadingSlot(assetType);
    setStatusMsg(null);
    const res = await uploadProductMedia(file, campaign ? campaign.id : null, assetType, modelRightsConfirmed);
    setUploadingSlot(null);

    if (res && res.success) {
      const info = {
        url: res.file_url,
        path: res.file_path,
        id: res.asset_id,
        filename: res.filename,
        w: res.width,
        h: res.height
      };
      if (assetType === 'product_raw') setUploadedProduct(info);
      else if (assetType === 'style_reference') setStyleRef(info);
      else if (assetType === 'layout_reference') setLayoutRef(info);
      else if (assetType === 'model_reference') setModelRef(info);

      setStatusMsg({ type: 'ok', text: `Đã tải ảnh (${assetType}): ${res.filename} (${res.width}×${res.height}px)` });
    } else {
      setStatusMsg({ type: 'err', text: (res && res.detail) || 'Không thể tải ảnh lên. Kiểm tra định dạng PNG/JPG/WEBP ≤ 10MB.' });
    }
  };

  // Bước 2: AI Viết Prompt
  const handleAIPromptAssist = async () => {
    if (!productName.trim()) {
      setStatusMsg({ type: 'err', text: 'Vui lòng nhập Tên sản phẩm (trường bắt buộc).' });
      return;
    }
    setIsGeneratingPrompt(true);
    setStatusMsg(null);
    const res = await aiPromptAssist({
      product_name: productName.trim(),
      brand_name: brandName.trim(),
      industry,
      category: industry,
      product_description: productDesc.trim(),
      usp: usp.trim(),
      key_message: keyMessage.trim(),
      objective,
      style_preset: selectedStyles[0] || 'studio_minimal',
      style_presets: selectedStyles,
      setting: setting.trim(),
      aspect_ratio: aspectRatio,
      character: characterOption,
      character_details: characterDetails.trim(),
      composition: compositionOption,
    });
    setIsGeneratingPrompt(false);
    if (res && res.success) {
      setPromptText(res.prompt || res.suggested_prompt || '');
      setNegPromptText(res.negative_prompt || '');
      setActiveStep(2);
      setStatusMsg({
        type: 'ok',
        text: res.llm_enhanced
          ? 'AI (Gemini) đã biên soạn prompt nhiếp ảnh thương mại. Bạn có thể xem và chỉnh sửa trước khi tạo ảnh!'
          : 'Đã tổng hợp prompt thương mại theo cấu hình của bạn. Xem và chỉnh sửa trước khi chạy.'
      });
    } else {
      setStatusMsg({ type: 'err', text: 'Không kết nối được dịch vụ AI gợi ý prompt.' });
    }
  };

  // Thực thi sinh biến thể ảnh
  const handleExecuteGenerate = async () => {
    if (!productName.trim()) {
      setStatusMsg({ type: 'err', text: 'Vui lòng nhập Tên sản phẩm trước khi sinh ảnh.' });
      return;
    }
    if (selectedStyles.includes('before_after_verified') && (!uploadedProduct || !beforeAfterConfirmed)) {
      setStatusMsg({
        type: 'err',
        text: 'Phong cách Before/After yêu cầu tải ảnh/dữ liệu thật và đánh dấu xác nhận tuân thủ.'
      });
      return;
    }

    setIsGeneratingImages(true);
    setStatusMsg(null);
    setPackagingVerified(false);

    const effectiveProvider =
      creativeMode === 'graphic_poster'
        ? 'graphic'
        : providerChoice;

    const payload = {
      post_id: post ? post.id : null,
      campaign_id: campaign ? campaign.id : null,
      industry,
      brand_name: brandName.trim(),
      product_name: productName.trim(),
      product_description: productDesc.trim(),
      usp: usp.trim(),
      key_message: keyMessage.trim(),
      objective,
      setting: setting.trim(),
      product_image_url: uploadedProduct ? uploadedProduct.url : null,
      style_reference_url: styleRef ? styleRef.url : null,
      layout_reference_url: layoutRef ? layoutRef.url : null,
      model_reference_url: modelRef ? modelRef.url : null,
      model_rights_confirmed: modelRightsConfirmed,
      style_preset: selectedStyles[0] || 'studio_minimal',
      style_presets: selectedStyles,
      aspect_ratio: aspectRatio,
      variants_count: variantsCount,
      creative_mode: creativeMode,
      ai_redraw_confirmed: false,
      before_after_real_data_confirmed: beforeAfterConfirmed,
      character: characterOption,
      character_details: characterDetails.trim(),
      composition: compositionOption,
      include_text: includeText,
      badge_text: includeText ? badgeText.trim() : '',
      slogan_text: includeText ? sloganText.trim() : '',
      cta_text: includeText ? ctaText.trim() : '',
      prompt: promptText.trim() || null,
      negative_prompt: negPromptText.trim() || null,
      resolution,
      creativity,
      fidelity,
      realism,
      provider: effectiveProvider,
      allow_local_fallback: allowLocalFallback,
      ai_disclosure_label: aiDisclosureLabel,
    };

    const res = await generateImageVariants(payload);
    setIsGeneratingImages(false);

    if (res && res.success && Array.isArray(res.variants) && res.variants.length > 0) {
      setVariantsResult(res.variants);
      setSelectedVariantUrl(res.primary_image_url || res.variants[0].image_url);
      setRequiresPackagingCheck(Boolean(res.requires_packaging_verification));
      setActiveStep(3);

      const firstMeta = res.variants[0].metadata || {};
      if (!res.ai_generated && firstMeta.fallback_reason) {
        setStatusMsg({
          type: 'warn',
          text: `Đã tạo ${res.variants.length} ảnh bằng chế độ cục bộ (KHÔNG phải ảnh AI). Lý do AI provider chưa chạy: ${firstMeta.fallback_reason}`
        });
      } else {
        setStatusMsg({
          type: 'ok',
          text: `Đã tạo thành công ${res.variants.length} biến thể (${res.provider} • ${res.duration_ms || 0}ms)!`
        });
      }
    } else {
      setStatusMsg({
        type: 'err',
        text: (res && res.detail) || 'Lỗi khi tạo ảnh. Vui lòng kiểm tra cấu hình provider hoặc nội dung chữ trên ảnh.'
      });
    }
  };

  const handleApplyToPost = () => {
    if (!selectedVariantUrl) return;
    if (requiresPackagingCheck && !packagingVerified) {
      setStatusMsg({
        type: 'err',
        text: 'Vui lòng tích xác nhận nhãn/bao bì sản phẩm khớp với sản phẩm thật trước khi lưu vào chiến dịch.'
      });
      return;
    }
    onApplyImage(selectedVariantUrl);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl w-full max-w-5xl max-h-[93vh] flex flex-col shadow-2xl overflow-hidden">

        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-900/95">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-indigo-600 to-purple-600 flex items-center justify-center shadow-lg shadow-indigo-500/20">
              <Sparkles className="w-5 h-5 text-white" />
            </div>
            <div>
              <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
                AuraAI Image Studio <span className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">v3.1</span>
              </h2>
              <p className="text-xs text-slate-400">Nền tảng đa ngành • Composite bảo toàn 100% bao bì sản phẩm thật • Brand Auditor tích hợp</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleClearDraft}
              title="Xóa bản nháp đã lưu tự động"
              className="px-2.5 py-1.5 text-[11px] text-slate-400 hover:text-slate-200 rounded-lg hover:bg-slate-800 flex items-center gap-1 transition"
            >
              <Trash2 className="w-3.5 h-3.5" /> Xóa nháp
            </button>
            <button onClick={onClose} className="p-2 text-slate-400 hover:text-white rounded-lg hover:bg-slate-800 transition">
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Provider Status Banner (Trung thực theo Quy tắc A3.6 & A3.7) */}
        {providerStatus && (
          <div className="px-6 py-2 bg-slate-950/90 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div className="flex flex-wrap items-center gap-2">
              <Cpu className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
              {providerStatus.providers.slice(0, 3).map(p => (
                <span
                  key={p.provider}
                  title={p.note}
                  className={`px-2 py-0.5 rounded-md border font-mono ${
                    p.configured
                      ? 'bg-emerald-950/60 border-emerald-700/60 text-emerald-300'
                      : 'bg-amber-950/50 border-amber-700/50 text-amber-300'
                  }`}
                >
                  {p.provider}: {p.configured ? `Sẵn sàng (${p.cost_per_image_usd === 0 ? 'Free' : p.model})` : `Thiếu ${p.env_var}`}
                </span>
              ))}
              <span className="text-slate-400">
                Hạn mức hôm nay: <strong className="text-slate-200">{providerStatus.today_jobs_used || 0}/{providerStatus.max_daily_jobs}</strong>
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-slate-300 font-mono">
              <DollarSign className="w-3.5 h-3.5 text-emerald-400" />
              <span>Ước tính: <strong>{estimatedCostUsd > 0 ? `$${estimatedCostUsd}` : '$0 (Cục bộ)'}</strong> ({variantsCount} ảnh)</span>
            </div>
          </div>
        )}

        {/* Step Navigation Bar */}
        <div className="px-6 py-2.5 bg-slate-950/50 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {[
              { id: 1, label: '1. Thiết lập & Nguồn ảnh' },
              { id: 2, label: '2. AI Viết Prompt & Tóm tắt' },
              { id: 3, label: `3. Biến thể (${variantsResult.length})`, disabled: variantsResult.length === 0 },
              { id: 4, label: 'Lịch sử & Prompt', icon: History }
            ].map(tab => (
              <button
                key={tab.id}
                onClick={() => setActiveStep(tab.id)}
                disabled={tab.disabled}
                className={`px-3 py-1.5 rounded-lg flex items-center gap-1.5 font-medium transition ${
                  activeStep === tab.id
                    ? 'bg-indigo-600 text-white'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/70 disabled:opacity-40'
                }`}
              >
                {tab.icon && <tab.icon className="w-3.5 h-3.5" />}
                {tab.label}
              </button>
            ))}
          </div>

          {activeStep === 1 && (
            <div className="flex items-center gap-2">
              <span className="text-slate-400">Hiển thị:</span>
              <button
                onClick={() => setIsAdvanced(!isAdvanced)}
                className={`px-2.5 py-1 rounded-md text-xs font-semibold flex items-center gap-1 border transition ${
                  isAdvanced
                    ? 'bg-purple-600/20 text-purple-300 border-purple-500/40'
                    : 'bg-slate-800 text-slate-300 border-slate-700'
                }`}
              >
                <Sliders className="w-3.5 h-3.5" />
                {isAdvanced ? 'Chế độ Nâng cao' : 'Chế độ Cơ bản'}
              </button>
            </div>
          )}
        </div>

        {/* Status Message */}
        {statusMsg && (
          <div className={`px-6 py-2.5 text-xs flex items-start gap-2 border-b ${
            statusMsg.type === 'ok'
              ? 'bg-emerald-950/50 text-emerald-300 border-emerald-800/50'
              : statusMsg.type === 'warn'
              ? 'bg-amber-950/50 text-amber-200 border-amber-800/50'
              : 'bg-rose-950/60 text-rose-300 border-rose-800/50'
          }`}>
            {statusMsg.type === 'ok' ? <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" /> :
             statusMsg.type === 'warn' ? <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" /> :
             <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />}
            <span>{String(statusMsg.text)}</span>
          </div>
        )}

        {/* Modal Body */}
        <div className="p-6 overflow-y-auto flex-1 space-y-5">

          {/* ═══ STEP 1: THIẾT LẬP & NGUỒN ẢNH ═══ */}
          {activeStep === 1 && (
            <div className="space-y-5">
              {/* Row 1: Ngành hàng + Thương hiệu + Tên sản phẩm */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-200 mb-1">
                    Ngành hàng (Preset đa ngành) <span className="text-rose-400">*</span>
                  </label>
                  <select
                    value={industry}
                    onChange={(e) => handleIndustryChange(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                  >
                    {industriesList.map(p => (
                      <option key={p.id} value={p.id}>{p.name}</option>
                    ))}
                  </select>
                  {currentIndustryMeta?.compliance_note && (
                    <p className="text-[10px] text-slate-400 mt-1">{currentIndustryMeta.compliance_note}</p>
                  )}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-200 mb-1">
                    Tên sản phẩm <span className="text-rose-400">*</span>
                  </label>
                  <input
                    type="text"
                    value={productName}
                    onChange={(e) => setProductName(e.target.value)}
                    placeholder="VD: Serum Niacinamide 10% PureGlow"
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                  />
                  <p className="text-[10px] text-slate-500 mt-1">Tên chính xác giúp AI dựng bối cảnh đúng phân khúc.</p>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-200 mb-1">
                    Thương hiệu <span className="text-slate-500 font-normal">(tùy chọn)</span>
                  </label>
                  <input
                    type="text"
                    value={brandName}
                    onChange={(e) => setBrandName(e.target.value)}
                    placeholder="VD: PureGlow Vietnam"
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                  />
                </div>
              </div>

              {/* Row 2: Mục tiêu ảnh + USP + Thông điệp */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-200 mb-1">Mục tiêu ảnh</label>
                  <select
                    value={objective}
                    onChange={(e) => setObjective(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white"
                  >
                    {(objectivesList.length ? objectivesList : [
                      { id: 'product_showcase', name: 'Giới thiệu sản phẩm' },
                      { id: 'brand_awareness', name: 'Nhận diện thương hiệu' },
                      { id: 'conversion', name: 'Chuyển đổi (Conversion)' },
                      { id: 'launch', name: 'Ra mắt sản phẩm mới' },
                      { id: 'promotion', name: 'Khuyến mãi / Ưu đãi' },
                      { id: 'engagement', name: 'Tương tác mạng xã hội' },
                      { id: 'education', name: 'Giáo dục khách hàng' },
                      { id: 'retargeting', name: 'Retargeting / Nhắc nhớ' },
                      { id: 'viral', name: 'Lan truyền (Viral)' },
                    ]).map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-200 mb-1">
                    USP / Điểm nổi bật <span className="text-slate-500 font-normal">(tùy chọn)</span>
                  </label>
                  <input
                    type="text"
                    value={usp}
                    onChange={(e) => setUsp(e.target.value)}
                    placeholder="VD: Chai thủy tinh mờ, kết cấu thẩm thấu nhanh"
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-200 mb-1">
                    Bối cảnh mong muốn <span className="text-slate-500 font-normal">(tùy chọn)</span>
                  </label>
                  <input
                    type="text"
                    value={setting}
                    onChange={(e) => setSetting(e.target.value)}
                    placeholder={currentIndustryMeta?.default_setting || 'Bục đá sáng, ánh sáng studio'}
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white"
                  />
                </div>
              </div>

              {/* Upload ảnh sản phẩm gốc */}
              <div className="p-4 rounded-xl border-2 border-dashed border-slate-700 bg-slate-950/50 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-3">
                    {uploadedProduct ? (
                      <img src={uploadedProduct.url} alt="Product" className="w-16 h-16 object-contain rounded-lg bg-slate-900 border border-slate-700" />
                    ) : (
                      <div className="w-16 h-16 rounded-lg bg-slate-800 border border-slate-700 flex items-center justify-center text-slate-500">
                        <ImageIcon className="w-6 h-6" />
                      </div>
                    )}
                    <div>
                      <div className="text-xs font-bold text-white flex items-center gap-1.5">
                        Ảnh sản phẩm gốc (Khuyên dùng)
                        <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center gap-1">
                          <ShieldCheck className="w-3 h-3" /> Giữ nguyên 100% bao bì & nhãn
                        </span>
                      </div>
                      {uploadedProduct ? (
                        <p className="text-[11px] text-emerald-300 mt-0.5">
                          {uploadedProduct.filename} ({uploadedProduct.w}×{uploadedProduct.h}px) • Đã kiểm tra MIME thật
                        </p>
                      ) : (
                        <p className="text-[11px] text-slate-400 mt-0.5">
                          Tải PNG trong suốt hoặc JPG/WebP nền trơn (≤ 10MB). Hệ thống tự tách nền và ghép bảo toàn nhãn mác.
                        </p>
                      )}
                    </div>
                  </div>

                  <label className="cursor-pointer px-4 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg text-xs font-semibold flex items-center gap-1.5 shadow transition">
                    <Upload className="w-3.5 h-3.5" />
                    {uploadingSlot === 'product_raw' ? 'Đang tải...' : (uploadedProduct ? 'Đổi ảnh sản phẩm' : 'Tải ảnh sản phẩm')}
                    <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => handleAssetUpload(e, 'product_raw')} className="hidden" />
                  </label>
                </div>

                {/* Chế độ xử lý sản phẩm & Provider */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2 pt-2 border-t border-slate-800">
                  {[
                    {
                      id: 'composite',
                      title: 'Composite Bảo Toàn (Mặc định)',
                      desc: 'Tách nền + ghép sản phẩm gốc 100%, không đổi nhãn mác.',
                      icon: Lock
                    },
                    {
                      id: 'ai_redraw_experimental',
                      title: 'AI Vẽ Lại (Thử nghiệm)',
                      desc: 'AI vẽ theo ảnh tham chiếu — bắt buộc kiểm tra nhãn trước khi lưu.',
                      icon: AlertTriangle
                    },
                    {
                      id: 'graphic_poster',
                      title: 'Poster Đồ Họa (Pillow)',
                      desc: 'Poster typography cục bộ ($0), gắn nhãn rõ không phải ảnh AI.',
                      icon: ImageIcon
                    }
                  ].map(m => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setCreativeMode(m.id)}
                      className={`p-2.5 rounded-lg border text-left transition ${
                        creativeMode === m.id
                          ? 'bg-indigo-600/20 border-indigo-500 text-white'
                          : 'bg-slate-900 border-slate-800 text-slate-400 hover:border-slate-700'
                      }`}
                    >
                      <div className="text-xs font-bold flex items-center gap-1.5">
                        <m.icon className="w-3.5 h-3.5 text-indigo-400" />
                        {m.title}
                      </div>
                      <p className="text-[10px] text-slate-400 mt-0.5">{m.desc}</p>
                    </button>
                  ))}
                </div>

                {/* Fallback minh bạch khi AI chưa bật billing / thiếu key */}
                {creativeMode !== 'graphic_poster' && (
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800 text-[11px]">
                    <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={allowLocalFallback}
                        onChange={(e) => setAllowLocalFallback(e.target.checked)}
                        className="rounded bg-slate-900 border-slate-700 text-indigo-600"
                      />
                      <span>
                        Cho phép dự phòng bằng <strong>Studio Composite cục bộ (Pillow, ai_generated=false)</strong> nếu AI Provider thiếu key hoặc chạm HTTP 429
                      </span>
                    </label>
                    <select
                      value={providerChoice}
                      onChange={(e) => setProviderChoice(e.target.value)}
                      className="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-200"
                    >
                      <option value="auto">Provider: Tự động (Cloudflare FLUX → Gemini → OpenAI)</option>
                      <option value="cloudflare_flux">Chỉ dùng Cloudflare FLUX.1 (Miễn phí • $0)</option>
                      <option value="gemini_image">Chỉ dùng Google Gemini Image</option>
                      <option value="openai_image">Chỉ dùng OpenAI Images</option>
                      <option value="studio_composite_local">Studio Composite cục bộ ($0 • Pillow)</option>
                    </select>
                  </div>
                )}
              </div>

              {/* Phong cách (cho phép kết hợp) + Tỷ lệ + Số biến thể */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
                <div className="lg:col-span-7">
                  <label className="block text-xs font-semibold text-slate-200 mb-1.5">
                    Thư viện phong cách theo ngành <span className="text-slate-400 font-normal">(chọn 1–3 phong cách để kết hợp)</span>
                  </label>
                  <div className="grid grid-cols-2 gap-2 max-h-56 overflow-y-auto pr-1">
                    {filteredStyles.map(st => {
                      const active = selectedStyles.includes(st.id);
                      return (
                        <button
                          key={st.id}
                          type="button"
                          onClick={() => toggleStyle(st.id)}
                          className={`p-2.5 rounded-lg border text-left text-xs transition ${
                            active
                              ? 'bg-indigo-600/20 border-indigo-500 text-white'
                              : 'bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span className="font-semibold text-slate-100 truncate">{st.name}</span>
                            {active && <Check className="w-3.5 h-3.5 text-indigo-400 shrink-0" />}
                          </div>
                          <div className="text-[10px] text-indigo-300/80">{st.group}</div>
                          <div className="text-[10px] text-slate-400 line-clamp-1 mt-0.5">{st.description}</div>
                        </button>
                      );
                    })}
                  </div>
                  {selectedStyles.includes('before_after_verified') && (
                    <label className="mt-2 p-2.5 rounded-lg bg-amber-950/40 border border-amber-700/50 flex items-start gap-2 text-[11px] text-amber-200 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={beforeAfterConfirmed}
                        onChange={(e) => setBeforeAfterConfirmed(e.target.checked)}
                        className="mt-0.5 rounded bg-slate-900 border-amber-600"
                      />
                      <span>Tôi xác nhận đã tải ảnh/dữ liệu Before–After có thật, có bằng chứng kiểm nghiệm (nghiêm cấm AI tạo before-after giả).</span>
                    </label>
                  )}
                </div>

                <div className="lg:col-span-5 space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-200 mb-1.5">Tỷ lệ khung hình</label>
                    <div className="grid grid-cols-3 gap-2">
                      {ratiosList.map(r => (
                        <button
                          key={r.ratio}
                          type="button"
                          onClick={() => setAspectRatio(r.ratio)}
                          className={`p-2 rounded-lg border text-center text-xs transition ${
                            aspectRatio === r.ratio
                              ? 'bg-indigo-600/20 border-indigo-500 text-white'
                              : 'bg-slate-950 border-slate-800 text-slate-400'
                          }`}
                        >
                          <div className="font-bold">{r.ratio}</div>
                          <div className="text-[10px] text-slate-500">{r.width}×{r.height}</div>
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-200 mb-1.5">Số lượng biến thể sinh ra</label>
                    <div className="flex gap-2">
                      {[1, 2, 3, 4].map(num => (
                        <button
                          key={num}
                          type="button"
                          onClick={() => setVariantsCount(num)}
                          className={`flex-1 py-1.5 rounded-lg border text-xs font-bold transition ${
                            variantsCount === num
                              ? 'bg-indigo-600 text-white border-indigo-500'
                              : 'bg-slate-950 border-slate-800 text-slate-400'
                          }`}
                        >
                          {num} ảnh
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              </div>

              {/* CHẾ ĐỘ NÂNG CAO (Phase 1.3) */}
              {isAdvanced && (
                <div className="p-4 rounded-xl bg-slate-950/70 border border-purple-500/30 space-y-4">
                  <div className="text-xs font-bold text-purple-300 flex items-center gap-1.5">
                    <Sliders className="w-3.5 h-3.5" /> Thiết lập Nâng cao (Tùy chọn)
                  </div>

                  {/* Mô tả & thông điệp */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                    <div>
                      <label className="block font-medium text-slate-300 mb-1">Mô tả sản phẩm chi tiết</label>
                      <input
                        type="text"
                        value={productDesc}
                        onChange={(e) => setProductDesc(e.target.value)}
                        placeholder="VD: Chai 30ml ống nhỏ giọt, tinh chất trong suốt"
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                      />
                    </div>
                    <div>
                      <label className="block font-medium text-slate-300 mb-1">Thông điệp chiến dịch</label>
                      <input
                        type="text"
                        value={keyMessage}
                        onChange={(e) => setKeyMessage(e.target.value)}
                        placeholder="VD: Phục hồi hàng rào ẩm dịu nhẹ cho da nhạy cảm"
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                      />
                    </div>
                  </div>

                  {/* Góc chụp + Nhân vật */}
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                    <div>
                      <label className="block font-medium text-slate-300 mb-1">Góc chụp & Bố cục</label>
                      <select
                        value={compositionOption}
                        onChange={(e) => setCompositionOption(e.target.value)}
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                      >
                        {(compositionsList.length ? compositionsList : [
                          { id: 'close_up', name: 'Cận cảnh (Close-up)' },
                          { id: 'medium', name: 'Trung cảnh (Medium)' },
                          { id: 'wide', name: 'Toàn cảnh (Wide)' },
                          { id: 'top_down', name: 'Từ trên xuống (Top-down)' },
                          { id: 'flat_lay', name: 'Flat Lay' },
                          { id: 'macro', name: 'Macro chất liệu' },
                          { id: 'rule_of_thirds', name: 'Quy tắc 1/3' },
                          { id: 'negative_space', name: 'Chừa khoảng trống' },
                        ]).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                      </select>
                    </div>

                    <div>
                      <label className="block font-medium text-slate-300 mb-1">Nhân vật trong ảnh</label>
                      <select
                        value={characterOption}
                        onChange={(e) => setCharacterOption(e.target.value)}
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                      >
                        {(charactersList.length ? charactersList : [
                          { id: 'none', name: 'Không người (Chỉ sản phẩm)' },
                          { id: 'hands', name: 'Bàn tay tương tác' },
                          { id: 'model', name: 'Người mẫu thương mại' },
                          { id: 'kol', name: 'KOL / Creator' },
                          { id: 'customer', name: 'Khách hàng trải nghiệm' },
                        ]).map(ch => <option key={ch.id} value={ch.id}>{ch.name}</option>)}
                      </select>
                    </div>

                    <div>
                      <label className="block font-medium text-slate-300 mb-1">Mô tả tư thế / trang phục</label>
                      <input
                        type="text"
                        value={characterDetails}
                        onChange={(e) => setCharacterDetails(e.target.value)}
                        disabled={characterOption === 'none'}
                        placeholder="VD: tuổi ~25-30, áo linen trắng, biểu cảm thư thái"
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white disabled:opacity-40"
                      />
                      <p className="text-[10px] text-slate-500 mt-0.5">Không mô tả đặc điểm nhạy cảm hoặc giống người nổi tiếng.</p>
                    </div>
                  </div>

                  {/* Ảnh tham khảo Phong cách / Bố cục / Người mẫu */}
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs pt-2 border-t border-slate-800">
                    <div className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
                      <div className="font-semibold text-slate-200">Ảnh tham khảo phong cách</div>
                      <label className="cursor-pointer inline-flex items-center gap-1 px-2.5 py-1 bg-slate-800 hover:bg-slate-700 rounded text-[11px] text-slate-200">
                        <Upload className="w-3 h-3" /> {styleRef ? styleRef.filename : 'Chọn ảnh phong cách'}
                        <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => handleAssetUpload(e, 'style_reference')} className="hidden" />
                      </label>
                    </div>
                    <div className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
                      <div className="font-semibold text-slate-200">Ảnh tham khảo bố cục</div>
                      <label className="cursor-pointer inline-flex items-center gap-1 px-2.5 py-1 bg-slate-800 hover:bg-slate-700 rounded text-[11px] text-slate-200">
                        <Upload className="w-3 h-3" /> {layoutRef ? layoutRef.filename : 'Chọn ảnh bố cục'}
                        <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => handleAssetUpload(e, 'layout_reference')} className="hidden" />
                      </label>
                    </div>
                    <div className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
                      <div className="font-semibold text-slate-200">Ảnh người mẫu tham chiếu</div>
                      <label className="flex items-center gap-1.5 text-[10px] text-amber-300 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={modelRightsConfirmed}
                          onChange={(e) => setModelRightsConfirmed(e.target.checked)}
                          className="rounded bg-slate-950 border-slate-700"
                        />
                        Xác nhận có quyền sử dụng hợp pháp
                      </label>
                      <label className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] ${modelRightsConfirmed ? 'cursor-pointer bg-slate-800 hover:bg-slate-700 text-slate-200' : 'opacity-40 cursor-not-allowed bg-slate-800 text-slate-500'}`}>
                        <Upload className="w-3 h-3" /> {modelRef ? modelRef.filename : 'Chọn ảnh người mẫu'}
                        <input type="file" disabled={!modelRightsConfirmed} accept="image/png,image/jpeg,image/webp" onChange={(e) => handleAssetUpload(e, 'model_reference')} className="hidden" />
                      </label>
                    </div>
                  </div>

                  {/* Văn bản trên ảnh (Mặc định TẮT — ghép bằng Pillow + Brand Auditor) */}
                  <div className="pt-2 border-t border-slate-800 space-y-2">
                    <div className="flex items-center justify-between">
                      <label className="text-xs font-semibold text-slate-200">
                        Chèn chữ lên ảnh bằng Pillow <span className="text-slate-400 font-normal">(Mặc định TẮT để ảnh sạch; tự động qua Brand Auditor)</span>
                      </label>
                      <input
                        type="checkbox"
                        checked={includeText}
                        onChange={(e) => setIncludeText(e.target.checked)}
                        className="w-4 h-4 text-indigo-600 rounded bg-slate-900 border-slate-700 cursor-pointer"
                      />
                    </div>
                    {includeText && (
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-2 text-xs">
                        <input
                          type="text"
                          value={badgeText}
                          onChange={(e) => setBadgeText(e.target.value)}
                          placeholder="Huy hiệu góc trên (VD: NEW 2026)"
                          className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                        />
                        <input
                          type="text"
                          value={sloganText}
                          onChange={(e) => setSloganText(e.target.value)}
                          placeholder="Slogan / Khuyến mãi (VD: Dịu nhẹ cho da)"
                          className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                        />
                        <input
                          type="text"
                          value={ctaText}
                          onChange={(e) => setCtaText(e.target.value)}
                          placeholder="Nút CTA (VD: Khám phá ngay)"
                          className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                        />
                      </div>
                    )}
                  </div>

                  {/* Thanh trượt sáng tạo / bám ảnh gốc / chân thực & nhãn AI */}
                  <div className="grid grid-cols-1 md:grid-cols-4 gap-3 pt-2 border-t border-slate-800 text-[11px] text-slate-300">
                    <div>
                      <div className="flex justify-between"><span>Mức sáng tạo</span><span className="font-mono">{Math.round(creativity * 100)}%</span></div>
                      <input type="range" min="0.1" max="1" step="0.1" value={creativity} onChange={(e) => setCreativity(Number(e.target.value))} className="w-full" />
                    </div>
                    <div>
                      <div className="flex justify-between"><span>Bám ảnh gốc</span><span className="font-mono">{Math.round(fidelity * 100)}%</span></div>
                      <input type="range" min="0.2" max="1" step="0.1" value={fidelity} onChange={(e) => setFidelity(Number(e.target.value))} className="w-full" />
                    </div>
                    <div>
                      <div className="flex justify-between"><span>Độ chân thực</span><span className="font-mono">{Math.round(realism * 100)}%</span></div>
                      <input type="range" min="0.3" max="1" step="0.1" value={realism} onChange={(e) => setRealism(Number(e.target.value))} className="w-full" />
                    </div>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input type="checkbox" checked={aiDisclosureLabel} onChange={(e) => setAiDisclosureLabel(e.target.checked)} className="rounded bg-slate-900 border-slate-700" />
                      <span>Gắn cờ "Nội dung do AI tạo" khi xuất bản</span>
                    </label>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* ═══ STEP 2: AI VIẾT PROMPT & TÓM TẮT TRƯỚC KHI CHẠY ═══ */}
          {activeStep === 2 && (
            <div className="space-y-4">
              {/* Tóm tắt trước khi gửi AI (Quy tắc A3.19) */}
              <div className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div><span className="text-slate-500 block text-[10px]">SẢN PHẨM</span><strong className="text-white">{productName || '—'}</strong></div>
                <div><span className="text-slate-500 block text-[10px]">CHẾ ĐỘ</span><strong className="text-indigo-300">{creativeMode}</strong></div>
                <div><span className="text-slate-500 block text-[10px]">TỶ LỆ / BIẾN THỂ</span><strong className="text-white">{aspectRatio} • {variantsCount} ảnh</strong></div>
                <div><span className="text-slate-500 block text-[10px]">ƯỚC TÍNH CHI PHÍ</span><strong className="text-emerald-400">{estimatedCostUsd > 0 ? `$${estimatedCostUsd}` : '$0'}</strong></div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1.5 flex items-center justify-between">
                  <span>Prompt gửi tới mô hình sinh ảnh (Bạn có thể sửa trực tiếp)</span>
                  <button
                    onClick={handleAIPromptAssist}
                    disabled={isGeneratingPrompt}
                    className="text-indigo-400 hover:text-indigo-300 text-xs flex items-center gap-1"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${isGeneratingPrompt ? 'animate-spin' : ''}`} />
                    AI viết lại prompt
                  </button>
                </label>
                <textarea
                  rows={5}
                  value={promptText}
                  onChange={(e) => setPromptText(e.target.value)}
                  placeholder="Mô tả bối cảnh, ánh sáng, vật liệu, góc máy..."
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl p-3 text-xs text-white leading-relaxed focus:outline-none focus:border-indigo-500 font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-400 mb-1.5">Negative Prompt (Các yếu tố loại trừ)</label>
                <input
                  type="text"
                  value={negPromptText}
                  onChange={(e) => setNegPromptText(e.target.value)}
                  placeholder="blurry, distorted labels, watermark..."
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-300 font-mono"
                />
              </div>

              <div className="p-3 rounded-lg bg-indigo-950/30 border border-indigo-800/40 text-xs text-indigo-200 flex items-start gap-2">
                <Info className="w-4 h-4 shrink-0 text-indigo-400 mt-0.5" />
                <span>
                  {uploadedProduct && creativeMode === 'composite'
                    ? 'Chế độ Composite đang bật: ảnh sản phẩm gốc của bạn được bảo toàn nguyên vẹn 100% bao bì và nhãn mác, chỉ dựng bối cảnh & bóng đổ xung quanh.'
                    : 'Mặc định không tự chèn chữ lên ảnh. Văn bản (nếu bật ở Nâng cao) sẽ đi qua Brand Auditor trước khi ghép bằng Pillow.'}
                </span>
              </div>
            </div>
          )}

          {/* ═══ STEP 3: SO SÁNH BIẾN THỂ ═══ */}
          {activeStep === 3 && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-semibold text-white">
                  Kết quả {variantsResult.length} biến thể — Nhấp chọn 1 ảnh để áp dụng cho bài viết:
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
                {variantsResult.map((v, idx) => {
                  const isSelected = selectedVariantUrl === v.image_url;
                  const meta = v.metadata || {};
                  return (
                    <div
                      key={idx}
                      onClick={() => setSelectedVariantUrl(v.image_url)}
                      className={`relative group rounded-xl overflow-hidden border-2 cursor-pointer transition flex flex-col bg-slate-950 ${
                        isSelected ? 'border-indigo-500 shadow-lg shadow-indigo-500/20' : 'border-slate-800 hover:border-slate-700'
                      }`}
                    >
                      <div className="aspect-square relative overflow-hidden bg-slate-900 flex items-center justify-center">
                        <img src={v.image_url} alt={`Variant ${idx + 1}`} className="w-full h-full object-contain bg-slate-950" />
                        {isSelected && (
                          <div className="absolute top-2 right-2 bg-indigo-600 text-white rounded-full p-1 shadow">
                            <Check className="w-3.5 h-3.5" />
                          </div>
                        )}
                        <div className={`absolute top-2 left-2 text-[10px] px-2 py-0.5 rounded font-semibold backdrop-blur-sm ${
                          v.ai_generated
                            ? 'bg-emerald-600/85 text-white'
                            : 'bg-amber-600/90 text-white'
                        }`}>
                          {v.ai_generated ? 'AI Generated' : 'Cục bộ (Pillow)'}
                        </div>
                        <div className="absolute bottom-2 left-2 bg-black/70 backdrop-blur-sm text-[10px] text-white px-2 py-0.5 rounded font-mono">
                          {v.width}×{v.height} ({v.aspect_ratio})
                        </div>
                      </div>

                      <div className="p-2.5 text-[11px] bg-slate-900/90 border-t border-slate-800 space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-slate-200">Biến thể #{idx + 1}</span>
                          <a
                            href={v.image_url}
                            download={`aura_variant_${idx + 1}.png`}
                            onClick={(e) => e.stopPropagation()}
                            className="text-slate-400 hover:text-white p-1"
                            title="Tải ảnh về máy"
                          >
                            <Download className="w-3.5 h-3.5" />
                          </a>
                        </div>
                        <div className="text-[10px] text-slate-400 truncate" title={meta.label || v.provider}>
                          {meta.label || v.provider}
                        </div>
                        {meta.product_preserved && (
                          <div className="text-[10px] text-emerald-400 flex items-center gap-1">
                            <ShieldCheck className="w-3 h-3" /> Bảo toàn sản phẩm gốc (hash: {meta.original_product_hash?.slice(0, 8)})
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Xác nhận nhãn bao bì bắt buộc khi dùng chế độ AI vẽ lại thử nghiệm (Phase 1.2) */}
              {requiresPackagingCheck && (
                <label className="p-3 rounded-xl bg-amber-950/50 border border-amber-700/60 flex items-start gap-2.5 text-xs text-amber-200 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={packagingVerified}
                    onChange={(e) => setPackagingVerified(e.target.checked)}
                    className="mt-0.5 rounded bg-slate-900 border-amber-500"
                  />
                  <span>
                    <strong>Xác nhận bắt buộc (Chế độ AI vẽ lại thử nghiệm):</strong> Tôi đã kiểm tra kỹ hình ảnh và xác nhận tên thương hiệu, nhãn mác và bao bì hiển thị chính xác sản phẩm thật trước khi lưu vào chiến dịch.
                  </span>
                </label>
              )}
            </div>
          )}

          {/* ═══ STEP 4: LỊCH SỬ & PROMPT ĐÃ DÙNG ═══ */}
          {activeStep === 4 && (
            <div className="space-y-4">
              <div className="text-xs font-semibold text-white">
                Lịch sử tài nguyên ảnh đã tạo ({historyAssets.length} ảnh • {historyJobs.length} tác vụ)
              </div>
              {loadingHistory ? (
                <div className="text-xs text-slate-400 py-8 text-center">Đang tải lịch sử từ cơ sở dữ liệu...</div>
              ) : historyAssets.length === 0 ? (
                <div className="text-xs text-slate-500 py-8 text-center border border-dashed border-slate-800 rounded-xl">
                  Chưa có ảnh nào được lưu trong thư viện chiến dịch này.
                </div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                  {historyAssets.map(a => (
                    <div key={a.id} className="rounded-xl border border-slate-800 bg-slate-950 overflow-hidden flex flex-col">
                      <div className="aspect-square bg-slate-900 relative">
                        <img src={a.file_url} alt={a.asset_type} className="w-full h-full object-contain" />
                        <span className={`absolute top-2 left-2 text-[10px] px-1.5 py-0.5 rounded font-semibold ${
                          a.ai_generated ? 'bg-emerald-600/85 text-white' : 'bg-slate-700/90 text-slate-200'
                        }`}>
                          {a.ai_generated ? 'AI' : a.asset_type}
                        </span>
                      </div>
                      <div className="p-2.5 text-[11px] space-y-1 flex-1 flex flex-col justify-between">
                        <div>
                          <div className="font-mono text-[10px] text-slate-400">
                            {a.provider} • {a.width}×{a.height} ({a.aspect_ratio || '—'})
                          </div>
                          {a.prompt && (
                            <p className="text-[10px] text-slate-300 line-clamp-2 mt-1" title={a.prompt}>
                              Prompt: {a.prompt}
                            </p>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            onApplyImage(a.file_url);
                            onClose();
                          }}
                          className="w-full mt-2 py-1.5 bg-indigo-600/90 hover:bg-indigo-600 text-white rounded-lg text-[11px] font-semibold transition"
                        >
                          Dùng lại ảnh này
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer Controls */}
        <div className="px-6 py-4 bg-slate-950/90 border-t border-slate-800 flex items-center justify-between">
          <div>
            {activeStep > 1 && activeStep <= 3 && (
              <button
                onClick={() => setActiveStep(prev => prev - 1)}
                className="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-lg text-xs font-semibold transition"
              >
                ← Quay lại
              </button>
            )}
          </div>

          <div className="flex items-center gap-3">
            {activeStep === 1 && (
              <>
                <button
                  onClick={handleAIPromptAssist}
                  disabled={isGeneratingPrompt}
                  className="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-indigo-300 border border-indigo-500/30 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition"
                >
                  <Wand2 className={`w-3.5 h-3.5 ${isGeneratingPrompt ? 'animate-spin' : ''}`} />
                  {isGeneratingPrompt ? 'AI đang viết...' : 'Bước 2: AI Viết & Xem Prompt'}
                </button>
                <button
                  onClick={handleExecuteGenerate}
                  disabled={isGeneratingImages}
                  className="px-5 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg text-xs font-bold flex items-center gap-2 shadow-lg shadow-indigo-600/30 transition disabled:opacity-50"
                >
                  <Sparkles className={`w-4 h-4 ${isGeneratingImages ? 'animate-spin' : ''}`} />
                  {isGeneratingImages ? 'Đang tạo biến thể...' : `Sinh ${variantsCount} Biến Thể Ngay`}
                </button>
              </>
            )}

            {activeStep === 2 && (
              <button
                onClick={handleExecuteGenerate}
                disabled={isGeneratingImages}
                className="px-5 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg text-xs font-bold flex items-center gap-2 shadow-lg shadow-indigo-600/30 transition disabled:opacity-50"
              >
                <Sparkles className={`w-4 h-4 ${isGeneratingImages ? 'animate-spin' : ''}`} />
                {isGeneratingImages ? 'Đang tạo ảnh...' : `Xác Nhận & Tạo ${variantsCount} Ảnh`}
              </button>
            )}

            {activeStep === 3 && (
              <button
                onClick={handleApplyToPost}
                disabled={!selectedVariantUrl || (requiresPackagingCheck && !packagingVerified)}
                className="px-5 py-2 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-xs font-bold flex items-center gap-2 shadow-lg shadow-emerald-600/30 transition disabled:opacity-50"
              >
                <Check className="w-4 h-4" />
                Sử dụng ảnh này cho bài viết
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
