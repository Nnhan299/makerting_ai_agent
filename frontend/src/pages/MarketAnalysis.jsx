import React, { useState, useEffect } from 'react';
import {
  callAiJobApi,
  fetchMarketAnalysisApi,
  saveMarketAnalysisApi,
  getMarketResearchProviders,
  listMarketReports,
  getMarketReport,
  saveMarketReportDraft,
  uploadMarketResearchDoc,
  analyzeMarketReportV31,
  deleteMarketReportApi,
} from '../api';
import {
  BarChart2,
  Plus,
  Trash2,
  Download,
  Sparkles,
  X,
  User,
  Globe,
  Target,
  Loader2,
  Zap,
  AlertTriangle,
  TrendingUp,
  ShieldCheck,
  Check,
  Copy,
  FileUp,
  Save,
  ArrowRight,
  ExternalLink,
  Search,
  CheckCircle2,
  FileText,
  Clock,
  Info,
  Sliders,
} from 'lucide-react';

const ANALYSIS_GOAL_OPTIONS = [
  'Nghiên cứu thị trường mới',
  'Đánh giá sản phẩm',
  'Phân tích đối thủ',
  'Tìm khách hàng tiềm năng',
  'Định vị thương hiệu',
  'Tìm USP',
  'Content Gap',
  'Cơ hội quảng cáo',
  'Chuẩn bị ra mắt',
  'Xây dựng chiến lược',
];

const SOCIAL_CHANNEL_CHOICES = ['Facebook', 'TikTok', 'Instagram', 'YouTube', 'Shopee/TMĐT', 'Website', 'Zalo', 'LinkedIn'];

const EVIDENCE_BADGE = {
  sourced_data: { label: 'Dữ liệu có nguồn', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  user_input: { label: 'Người dùng nhập', cls: 'bg-sky-50 text-sky-700 border-sky-200' },
  ai_insight: { label: 'Nhận định AI', cls: 'bg-indigo-50 text-indigo-700 border-indigo-200' },
  hypothesis: { label: 'Giả thuyết', cls: 'bg-amber-50 text-amber-800 border-amber-200' },
};

const CONFIDENCE_BADGE = {
  high: { label: 'Tin cậy: Cao', cls: 'text-emerald-700 bg-emerald-50' },
  medium: { label: 'Tin cậy: Trung bình', cls: 'text-indigo-700 bg-indigo-50' },
  low: { label: 'Tin cậy: Thấp', cls: 'text-amber-700 bg-amber-50' },
};

function createEmptyInputPayload(currentCampaign = null) {
  return {
    business: {
      name: '',
      brand_name: '',
      industry: '',
      size: 'SME',
      website: '',
      social_channels: [],
      region: 'Việt Nam',
      target_market: 'Việt Nam',
    },
    product: {
      name: currentCampaign?.product_name || '',
      category: '',
      description: '',
      ingredients_or_specs: '',
      benefits: '',
      price: '',
      cost_price: '',
      profit_margin: '',
      usp: '',
      pros: '',
      cons: '',
      direct_competitors_note: '',
      product_url: '',
    },
    audience: {
      age_range: '',
      gender: '',
      location: 'Việt Nam',
      income: '',
      occupation: '',
      interests: '',
      buying_behavior: '',
      needs: '',
      pain_points: '',
      motivations: '',
      barriers: '',
      decision_factors: '',
      personas: [],
    },
    competitors: [],
    market: {
      scope: 'Việt Nam',
      timeframe: '2026',
      trends: '',
      seasonality: '',
      factors: '',
      opportunities: '',
      risks: '',
      reference_urls: [],
    },
    analysis_goals: ['Nghiên cứu thị trường mới', 'Tìm USP', 'Content Gap'],
    uploaded_docs: [],
  };
}

// =====================================================================
// TAB CHÍNH (PHASE 3A): PHÂN TÍCH THỊ TRƯỜNG 360° (6 BƯỚC + 16 MỤC)
// =====================================================================
function StructuredMarketAnalysisTab({ currentCampaign, currentUser, onSendToCampaignBuilder }) {
  const [step, setStep] = useState(1);
  const [mode, setMode] = useState('basic'); // 'basic' | 'advanced'
  const [form, setForm] = useState(() => createEmptyInputPayload(currentCampaign));
  const [reportTitle, setReportTitle] = useState('');
  const [activeReportId, setActiveReportId] = useState(null);
  const [savedReports, setSavedReports] = useState([]);
  const [activeReport, setActiveReport] = useState(null);
  const [providersInfo, setProvidersInfo] = useState(null);
  const [enableWebSearch, setEnableWebSearch] = useState(true);
  const [refUrlInput, setRefUrlInput] = useState('');

  const [uploadingDoc, setUploadingDoc] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [notice, setNotice] = useState(null);
  const [viewMode, setViewMode] = useState('wizard'); // 'wizard' | 'report'

  const DRAFT_LS_KEY = 'aura_market_analysis_autosave_v32';

  const showNotice = (type, text) => {
    setNotice({ type, text });
    setTimeout(() => setNotice(null), 5000);
  };

  // Tự động khôi phục bản nháp chưa lưu từ localStorage khi mở lại trang
  useEffect(() => {
    try {
      const cached = localStorage.getItem(DRAFT_LS_KEY);
      if (cached) {
        const parsed = JSON.parse(cached);
        if (parsed && parsed.form && !reportId) {
          setForm(prev => ({ ...prev, ...parsed.form }));
          if (parsed.reportTitle) setReportTitle(parsed.reportTitle);
        }
      }
    } catch {}
  }, []);

  // Tự động lưu nháp mỗi khi người dùng thay đổi dữ liệu form (chống mất dữ liệu khi F5/đóng tab)
  useEffect(() => {
    try {
      localStorage.setItem(DRAFT_LS_KEY, JSON.stringify({ form, reportTitle, savedAt: Date.now() }));
    } catch {}
  }, [form, reportTitle]);

  const refreshSavedReports = async () => {
    const list = await listMarketReports();
    setSavedReports(Array.isArray(list) ? list : []);
  };

  useEffect(() => {
    refreshSavedReports();
    getMarketResearchProviders().then(info => {
      if (info) setProvidersInfo(info);
    });
  }, []);

  const updateSection = (sec, field, val) => {
    setForm(prev => ({ ...prev, [sec]: { ...prev[sec], [field]: val } }));
  };

  const toggleSocialChannel = (ch) => {
    setForm(prev => {
      const cur = prev.business.social_channels || [];
      const next = cur.includes(ch) ? cur.filter(x => x !== ch) : [...cur, ch];
      return { ...prev, business: { ...prev.business, social_channels: next } };
    });
  };

  const toggleGoal = (g) => {
    setForm(prev => {
      const cur = prev.analysis_goals || [];
      const next = cur.includes(g) ? cur.filter(x => x !== g) : [...cur, g];
      return { ...prev, analysis_goals: next };
    });
  };

  const addPersona = () => {
    setForm(prev => ({
      ...prev,
      audience: {
        ...prev.audience,
        personas: [
          ...(prev.audience.personas || []),
          { id: `p_${Date.now()}`, name: '', age_range: '', occupation: '', income: '', location: '', needs: '', pain_points: '', buying_triggers: '', barriers: '', preferred_channels: '' },
        ],
      },
    }));
  };

  const updatePersona = (idx, field, val) => {
    setForm(prev => {
      const list = [...(prev.audience.personas || [])];
      list[idx] = { ...list[idx], [field]: val };
      return { ...prev, audience: { ...prev.audience, personas: list } };
    });
  };

  const removePersona = (idx) => {
    setForm(prev => ({
      ...prev,
      audience: { ...prev.audience, personas: (prev.audience.personas || []).filter((_, i) => i !== idx) },
    }));
  };

  const addCompetitor = () => {
    setForm(prev => ({
      ...prev,
      competitors: [
        ...(prev.competitors || []),
        { id: `c_${Date.now()}`, name: '', website: '', social_channels: '', competing_product: '', price: '', strengths: '', weaknesses: '', notable_content: '', ads_activity: '', positioning: '' },
      ],
    }));
  };

  const updateCompetitor = (idx, field, val) => {
    setForm(prev => {
      const list = [...(prev.competitors || [])];
      list[idx] = { ...list[idx], [field]: val };
      return { ...prev, competitors: list };
    });
  };

  const removeCompetitor = (idx) => {
    setForm(prev => ({ ...prev, competitors: (prev.competitors || []).filter((_, i) => i !== idx) }));
  };

  const addRefUrl = () => {
    const u = refUrlInput.trim();
    if (!u) return;
    if (!u.startsWith('http://') && !u.startsWith('https://')) {
      showNotice('error', 'URL tham khảo phải bắt đầu bằng http:// hoặc https://');
      return;
    }
    setForm(prev => ({
      ...prev,
      market: { ...prev.market, reference_urls: [...(prev.market.reference_urls || []), u] },
    }));
    setRefUrlInput('');
  };

  const removeRefUrl = (idx) => {
    setForm(prev => ({
      ...prev,
      market: { ...prev.market, reference_urls: (prev.market.reference_urls || []).filter((_, i) => i !== idx) },
    }));
  };

  const handleUploadDoc = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingDoc(true);
    const res = await uploadMarketResearchDoc(file);
    setUploadingDoc(false);
    e.target.value = '';
    if (res?.error) {
      showNotice('error', res.detail || 'Upload tài liệu thất bại.');
      return;
    }
    const doc = res.document;
    setForm(prev => ({ ...prev, uploaded_docs: [...(prev.uploaded_docs || []), doc] }));
    showNotice('success', `Đã trích xuất tài liệu '${doc.filename}' (${doc.char_count || 0} ký tự).`);
  };

  const removeUploadedDoc = (idx) => {
    setForm(prev => ({ ...prev, uploaded_docs: (prev.uploaded_docs || []).filter((_, i) => i !== idx) }));
  };

  const handleSaveDraft = async () => {
    setSavingDraft(true);
    const res = await saveMarketReportDraft({
      report_id: activeReportId,
      campaign_id: currentCampaign?.id || null,
      owner_id: currentUser?.username || 'user',
      title: reportTitle.trim() || `Nháp: ${form.product.name || form.business.name || 'Phân tích mới'}`,
      input_payload: form,
    });
    setSavingDraft(false);
    if (res?.error) {
      showNotice('error', res.detail || 'Lưu nháp thất bại.');
      return;
    }
    setActiveReportId(res.report_id);
    await refreshSavedReports();
    showNotice('success', `Đã lưu nháp Market Analysis #${res.report_id}. Thoát ra quay lại vẫn giữ nguyên dữ liệu.`);
  };

  const handleRunAnalysis = async () => {
    setAnalyzing(true);
    const res = await analyzeMarketReportV31({
      report_id: activeReportId,
      campaign_id: currentCampaign?.id || null,
      owner_id: currentUser?.username || 'user',
      title: reportTitle.trim() || `Báo cáo 360°: ${form.product.name || form.business.name || 'Thị trường'}`,
      input_payload: form,
      enable_web_search: enableWebSearch,
      max_web_sources: 8,
    });
    setAnalyzing(false);
    if (res?.error) {
      showNotice('error', res.detail || 'Phân tích thị trường thất bại.');
      return;
    }
    setActiveReportId(res.report_id);
    setActiveReport(res.report_record);
    setViewMode('report');
    await refreshSavedReports();
    showNotice(
      'success',
      `Hoàn tất báo cáo 16 mục (#${res.report_id}) với ${res.sources_count || 0} nguồn xác thực.`
    );
  };

  const handleLoadReport = async (repId) => {
    const rec = await getMarketReport(repId);
    if (!rec) return;
    setActiveReportId(rec.id);
    setReportTitle(rec.title || '');
    if (rec.input_payload) {
      const base = createEmptyInputPayload();
      setForm({
        ...base,
        ...rec.input_payload,
        business: { ...base.business, ...(rec.input_payload.business || {}) },
        product: { ...base.product, ...(rec.input_payload.product || {}) },
        audience: { ...base.audience, ...(rec.input_payload.audience || {}) },
        market: { ...base.market, ...(rec.input_payload.market || {}) },
      });
    }
    if (rec.report) {
      setActiveReport(rec);
      setViewMode('report');
    } else {
      setActiveReport(null);
      setViewMode('wizard');
    }
  };

  const handleNewBlank = () => {
    setActiveReportId(null);
    setActiveReport(null);
    setReportTitle('');
    setForm(createEmptyInputPayload(currentCampaign));
    setStep(1);
    setViewMode('wizard');
  };

  const handleDeleteSaved = async (repId, e) => {
    e.stopPropagation();
    if (!window.confirm(`Xóa báo cáo/nháp #${repId}?`)) return;
    const ok = await deleteMarketReportApi(repId);
    if (ok) {
      if (activeReportId === repId) handleNewBlank();
      refreshSavedReports();
    }
  };

  const STEPS = [
    { id: 1, label: '1. Doanh nghiệp' },
    { id: 2, label: '2. Sản phẩm & Tài liệu' },
    { id: 3, label: '3. Khách hàng & Persona' },
    { id: 4, label: '4. Đối thủ' },
    { id: 5, label: '5. Thị trường & Web' },
    { id: 6, label: '6. Mục tiêu & Chạy AI' },
  ];

  const reportData = activeReport?.report || null;
  const sectionsOrder = reportData?.sections_order || Object.keys(reportData?.sections || {});

  return (
    <div className="space-y-4">
      {/* Top Toolbar: History + Mode Switch */}
      <div className="swatch-sheet px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            onClick={() => setViewMode('wizard')}
            className={`px-3.5 py-1.5 rounded-[8px] text-xs font-bold transition cursor-pointer ${
              viewMode === 'wizard' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'bg-[#F0F5FF] text-[#334155] border border-[#CFE0FF] hover:bg-[#E0ECFF]'
            }`}
          >
            Nhập liệu 6 bước
          </button>
          <button
            type="button"
            disabled={!reportData}
            onClick={() => setViewMode('report')}
            className={`px-3.5 py-1.5 rounded-[8px] text-xs font-bold transition cursor-pointer disabled:opacity-40 ${
              viewMode === 'report' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'bg-[#F0F5FF] text-[#334155] border border-[#CFE0FF] hover:bg-[#E0ECFF]'
            }`}
          >
            Báo cáo 16 mục {activeReportId ? `(#${activeReportId})` : ''}
          </button>
          <button
            type="button"
            onClick={handleNewBlank}
            className="px-3 py-1.5 rounded-[8px] border border-[#C7D2FE] bg-[#EEF2FF] text-xs font-bold text-[#3730A3] hover:bg-[#E0E7FF] inline-flex items-center gap-1 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" /> Phân tích mới
          </button>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {viewMode === 'wizard' && (
            <div className="flex items-center gap-1 bg-[#EBF2FF] p-0.5 rounded-[8px] border border-[#CFE0FF] text-[11px]">
              <button
                type="button"
                onClick={() => setMode('basic')}
                className={`px-2.5 py-1 rounded-[6px] font-bold cursor-pointer transition ${mode === 'basic' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A]'}`}
              >
                Cơ bản
              </button>
              <button
                type="button"
                onClick={() => setMode('advanced')}
                className={`px-2.5 py-1 rounded-[6px] font-bold cursor-pointer transition ${mode === 'advanced' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A]'}`}
              >
                Nâng cao
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={handleSaveDraft}
            disabled={savingDraft}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[7px] bg-white border border-[#CFD9D3] hover:bg-[#F5F8F6] hover:border-[#14332B] text-[#14332B] text-xs font-bold cursor-pointer disabled:opacity-50"
          >
            {savingDraft ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5 text-[#0D7A5F]" />}
            Lưu nháp
          </button>

          {reportData && onSendToCampaignBuilder && (
            <button
              type="button"
              onClick={() => onSendToCampaignBuilder(activeReportId)}
              className="swatch-btn-coral inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs cursor-pointer"
            >
              Chuyển sang Campaign Builder <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {notice && (
        <div className={`px-4 py-2.5 rounded-xl text-xs font-semibold border flex items-center gap-2 ${
          notice.type === 'error' ? 'bg-rose-50 text-rose-700 border-rose-200' : 'bg-emerald-50 text-emerald-700 border-emerald-200'
        }`}>
          {notice.type === 'error' ? <AlertTriangle className="w-4 h-4 shrink-0" /> : <CheckCircle2 className="w-4 h-4 shrink-0" />}
          <span>{notice.text}</span>
        </div>
      )}

      {/* Saved Reports / Drafts Strip with right-edge scroll fade */}
      {savedReports.length > 0 && (
        <div className="relative bg-[#F5F8F6] border border-[#D3DCD7] rounded-[9px] overflow-hidden">
          <div className="p-2.5 pr-12 flex items-center gap-2 overflow-x-auto">
            <span className="text-[11px] font-mono font-bold text-[#4D645C] shrink-0 px-1">Đã lưu ({savedReports.length}):</span>
            {savedReports.slice(0, 8).map(r => (
              <div
                key={r.id}
                onClick={() => handleLoadReport(r.id)}
                className={`shrink-0 flex items-center gap-1.5 px-2.5 py-1 rounded-[7px] border text-xs cursor-pointer transition ${
                  activeReportId === r.id
                    ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] border-[#4361EE] text-white font-semibold shadow-xs'
                    : 'bg-[#F4F7FF] border-[#D4E0F5] text-[#1E293B] hover:border-[#5B7CFA]'
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${r.status === 'completed' ? 'bg-[#0D7A5F]' : 'bg-[#D99B26]'}`} />
                <span className="max-w-[170px] truncate">{r.title}</span>
                <span className={`text-[10px] font-mono ${activeReportId === r.id ? 'text-[#9EC2B6]' : 'text-[#4D645C]'}`}>#{r.id}</span>
                <button
                  type="button"
                  onClick={(e) => handleDeleteSaved(r.id, e)}
                  className={`ml-0.5 cursor-pointer ${activeReportId === r.id ? 'text-[#C8DDD5] hover:text-white' : 'text-[#4D645C] hover:text-[#BE123C]'}`}
                  title="Xóa"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>
            ))}
          </div>
          <div
            className="pointer-events-none absolute top-0 right-0 bottom-0 w-12 bg-gradient-to-l from-[#F5F8F6] via-[#F5F8F6]/85 to-transparent"
            aria-hidden="true"
          />
        </div>
      )}

      {/* ==================== WIZARD VIEW (6 STEPS) ==================== */}
      {viewMode === 'wizard' && (
        <div className="swatch-sheet">
          <div className="h-[4px] swatch-band-spectrum" aria-hidden="true" />
          {/* Stepper Bar */}
          <div className="bg-[#F5F8F6] border-b border-[#D3DCD7] px-4 py-3 flex items-center gap-1.5 overflow-x-auto">
            {STEPS.map(s => (
              <button
                key={s.id}
                type="button"
                onClick={() => setStep(s.id)}
                className={`px-3 py-1.5 rounded-[7px] text-xs font-bold shrink-0 transition cursor-pointer ${
                  step === s.id
                    ? 'bg-[#C43E1F] text-white shadow-[0_2px_6px_-1px_rgba(196,62,31,0.3)]'
                    : 'bg-white border border-[#CFD9D3] text-[#3B5048] hover:border-[#14332B] hover:text-[#12241F]'
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>

          <div className="p-5 space-y-4">
            {/* Report title input */}
            <div className="flex flex-col sm:flex-row sm:items-center gap-2 pb-3 border-b border-slate-100">
              <label className="text-xs font-bold text-slate-700 shrink-0">Tiêu đề báo cáo:</label>
              <input
                type="text"
                value={reportTitle}
                onChange={e => setReportTitle(e.target.value)}
                placeholder="VD: Nghiên cứu thị trường Kem chống nắng 2026 - PureGlow..."
                className="flex-1 px-3 py-1.5 text-xs border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500"
              />
            </div>

            {/* STEP 1: DOANH NGHIỆP */}
            {step === 1 && (
              <div className="space-y-4">
                <h3 className="text-sm font-bold text-slate-900">Bước 1: Thông tin Doanh nghiệp & Thương hiệu</h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Tên doanh nghiệp *</label>
                    <input type="text" value={form.business.name} onChange={e => updateSection('business', 'name', e.target.value)} placeholder="VD: Công ty Mỹ phẩm PureGlow Việt Nam" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Tên thương hiệu</label>
                    <input type="text" value={form.business.brand_name} onChange={e => updateSection('business', 'brand_name', e.target.value)} placeholder="VD: PureGlow" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Ngành hàng *</label>
                    <input type="text" value={form.business.industry} onChange={e => updateSection('business', 'industry', e.target.value)} placeholder="VD: Mỹ phẩm & Skincare, F&B, Công nghệ, Thời trang..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Quy mô doanh nghiệp</label>
                    <select value={form.business.size} onChange={e => updateSection('business', 'size', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg bg-white">
                      <option value="Startup">Startup / Cá nhân</option>
                      <option value="SME">SME (Vừa & nhỏ)</option>
                      <option value="Mid-Market">Mid-Market</option>
                      <option value="Enterprise">Enterprise (Tập đoàn)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Website doanh nghiệp (tôn trọng robots.txt)</label>
                    <input type="url" value={form.business.website} onChange={e => updateSection('business', 'website', e.target.value)} placeholder="https://..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Khu vực / Thị trường mục tiêu</label>
                    <input type="text" value={form.business.target_market} onChange={e => updateSection('business', 'target_market', e.target.value)} placeholder="VD: Việt Nam (TP.HCM, Hà Nội), Đông Nam Á..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                </div>
                <div className="text-xs">
                  <label className="block font-semibold text-slate-700 mb-1.5">Các kênh social hiện có</label>
                  <div className="flex flex-wrap gap-2">
                    {SOCIAL_CHANNEL_CHOICES.map(ch => {
                      const active = (form.business.social_channels || []).includes(ch);
                      const channelPalette = {
                        'Facebook': {
                          idle: 'bg-gradient-to-b from-[#EFF6FF] to-[#DBEAFE] text-[#1D4ED8] border-[#BFDBFE] hover:from-[#DBEAFE] hover:to-[#BFDBFE]',
                          active: 'bg-gradient-to-b from-[#3B82F6] to-[#2563EB] text-white border-[#1D4ED8] shadow-[0_3px_10px_rgba(37,99,235,0.28)]',
                        },
                        'TikTok': {
                          idle: 'bg-gradient-to-b from-[#FFF1F2] to-[#FFE4E6] text-[#BE123C] border-[#FECDD3] hover:from-[#FFE4E6] hover:to-[#FECDD3]',
                          active: 'bg-gradient-to-b from-[#F43F5E] to-[#E11D48] text-white border-[#BE123C] shadow-[0_3px_10px_rgba(225,29,72,0.28)]',
                        },
                        'Instagram': {
                          idle: 'bg-gradient-to-b from-[#FDF4FF] to-[#FAE8FF] text-[#A21CAF] border-[#F5D0FE] hover:from-[#FAE8FF] hover:to-[#F5D0FE]',
                          active: 'bg-gradient-to-b from-[#D946EF] to-[#C026D3] text-white border-[#A21CAF] shadow-[0_3px_10px_rgba(192,38,211,0.28)]',
                        },
                        'YouTube': {
                          idle: 'bg-gradient-to-b from-[#FEF2F2] to-[#FEE2E2] text-[#B91C1C] border-[#FECACA] hover:from-[#FEE2E2] hover:to-[#FECACA]',
                          active: 'bg-gradient-to-b from-[#EF4444] to-[#DC2626] text-white border-[#B91C1C] shadow-[0_3px_10px_rgba(220,38,38,0.28)]',
                        },
                        'Shopee/TMĐT': {
                          idle: 'bg-gradient-to-b from-[#FFF7ED] to-[#FFEDD5] text-[#C2410C] border-[#FED7AA] hover:from-[#FFEDD5] hover:to-[#FED7AA]',
                          active: 'bg-gradient-to-b from-[#F97316] to-[#EA580C] text-white border-[#C2410C] shadow-[0_3px_10px_rgba(234,88,12,0.28)]',
                        },
                        'Website': {
                          idle: 'bg-gradient-to-b from-[#ECFDF5] to-[#D1FAE5] text-[#047857] border-[#A7F3D0] hover:from-[#D1FAE5] hover:to-[#A7F3D0]',
                          active: 'bg-gradient-to-b from-[#10B981] to-[#059669] text-white border-[#047857] shadow-[0_3px_10px_rgba(5,150,105,0.28)]',
                        },
                        'Zalo': {
                          idle: 'bg-gradient-to-b from-[#F0F9FF] to-[#E0F2FE] text-[#0369A1] border-[#BAE6FD] hover:from-[#E0F2FE] hover:to-[#BAE6FD]',
                          active: 'bg-gradient-to-b from-[#0EA5E9] to-[#0284C7] text-white border-[#0369A1] shadow-[0_3px_10px_rgba(2,132,199,0.28)]',
                        },
                        'LinkedIn': {
                          idle: 'bg-gradient-to-b from-[#EEF2FF] to-[#E0E7FF] text-[#4338CA] border-[#C7D2FE] hover:from-[#E0E7FF] hover:to-[#C7D2FE]',
                          active: 'bg-gradient-to-b from-[#6366F1] to-[#4F46E5] text-white border-[#4338CA] shadow-[0_3px_10px_rgba(79,70,229,0.28)]',
                        },
                      }[ch] || {
                        idle: 'bg-gradient-to-b from-[#F5F3FF] to-[#EDE9FE] text-[#5B21B6] border-[#DDD6FE]',
                        active: 'bg-gradient-to-b from-[#8B5CF6] to-[#7C3AED] text-white border-[#6D28D9]',
                      };
                      return (
                        <button
                          key={ch}
                          type="button"
                          onClick={() => toggleSocialChannel(ch)}
                          className={`px-3 py-1.5 rounded-full text-xs font-semibold border cursor-pointer transition-all shadow-[0_2px_0_rgba(148,163,184,0.22)] hover:-translate-y-[1px] ${
                            active ? channelPalette.active : channelPalette.idle
                          }`}
                        >
                          {active ? '✓ ' : ''}{ch}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}

            {/* STEP 2: SẢN PHẨM & UPLOAD TÀI LIỆU */}
            {step === 2 && (
              <div className="space-y-4 text-xs">
                <h3 className="text-sm font-bold text-slate-900">Bước 2: Sản phẩm & Tài liệu đính kèm</h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Tên sản phẩm / dịch vụ *</label>
                    <input type="text" value={form.product.name} onChange={e => updateSection('product', 'name', e.target.value)} placeholder="VD: Kem chống nắng sữa PureGlow SPF50+" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Danh mục sản phẩm</label>
                    <input type="text" value={form.product.category} onChange={e => updateSection('product', 'category', e.target.value)} placeholder="VD: Kem chống nắng, Serum phục hồi..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div className="md:col-span-2">
                    <label className="block font-semibold text-slate-700 mb-1">Mô tả sản phẩm & Thành phần / Thông số kỹ thuật</label>
                    <textarea rows="3" value={form.product.ingredients_or_specs} onChange={e => updateSection('product', 'ingredients_or_specs', e.target.value)} placeholder="Liệt kê thành phần chính, thông số kỹ thuật, chứng nhận có thật..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Công dụng thực tế</label>
                    <textarea rows="2" value={form.product.benefits} onChange={e => updateSection('product', 'benefits', e.target.value)} placeholder="VD: Bảo vệ da trước tia UVA/UVB, thấm nhanh không nhờn rít..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Điểm khác biệt cốt lõi (USP)</label>
                    <textarea rows="2" value={form.product.usp} onChange={e => updateSection('product', 'usp', e.target.value)} placeholder="Điểm nổi bật mà khách hàng có thể kiểm chứng..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Giá bán lẻ</label>
                    <input type="text" value={form.product.price} onChange={e => updateSection('product', 'price', e.target.value)} placeholder="VD: 320.000đ / 50ml" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Link trang sản phẩm (nếu có)</label>
                    <input type="url" value={form.product.product_url} onChange={e => updateSection('product', 'product_url', e.target.value)} placeholder="https://..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>

                  {mode === 'advanced' && (
                    <>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Giá vốn (tùy chọn)</label>
                        <input type="text" value={form.product.cost_price} onChange={e => updateSection('product', 'cost_price', e.target.value)} placeholder="VD: 95.000đ" className="w-full p-2 border border-slate-200 rounded-lg" />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Biên lợi nhuận mục tiêu (tùy chọn)</label>
                        <input type="text" value={form.product.profit_margin} onChange={e => updateSection('product', 'profit_margin', e.target.value)} placeholder="VD: 65%" className="w-full p-2 border border-slate-200 rounded-lg" />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Ưu điểm nổi bật</label>
                        <input type="text" value={form.product.pros} onChange={e => updateSection('product', 'pros', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Nhược điểm / hạn chế thật</label>
                        <input type="text" value={form.product.cons} onChange={e => updateSection('product', 'cons', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
                      </div>
                    </>
                  )}
                </div>

                {/* Upload Documents */}
                <div className="p-3.5 rounded-xl bg-slate-50 border border-dashed border-slate-300 space-y-2">
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div>
                      <div className="font-bold text-slate-800 flex items-center gap-1.5">
                        <FileUp className="w-4 h-4 text-indigo-600" /> Tài liệu nguồn đính kèm (PDF, Excel, CSV, DOCX, TXT, Ảnh)
                      </div>
                      <p className="text-[11px] text-slate-500">Hệ thống tự động trích xuất thông số từ brochure/catalog/bảng giá để đưa vào báo cáo.</p>
                    </div>
                    <label className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-50 rounded-lg font-semibold cursor-pointer">
                      {uploadingDoc ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                      Tải tài liệu lên
                      <input type="file" accept=".pdf,.xlsx,.xlsm,.csv,.docx,.txt,.md,.png,.jpg,.jpeg,.webp" onChange={handleUploadDoc} className="hidden" />
                    </label>
                  </div>
                  {(form.uploaded_docs || []).length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      {form.uploaded_docs.map((doc, idx) => (
                        <div key={idx} className="flex items-center justify-between bg-white px-3 py-1.5 rounded-lg border border-slate-200">
                          <div className="flex items-center gap-2 min-w-0">
                            <FileText className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                            <span className="font-semibold text-slate-800 truncate">{doc.filename || doc.title}</span>
                            <span className="text-[10px] font-mono text-slate-400">({doc.char_count || 0} ký tự)</span>
                          </div>
                          <button type="button" onClick={() => removeUploadedDoc(idx)} className="text-slate-400 hover:text-rose-600">
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* STEP 3: KHÁCH HÀNG & NHIỀU PERSONA */}
            {step === 3 && (
              <div className="space-y-4 text-xs">
                <h3 className="text-sm font-bold text-slate-900">Bước 3: Khách hàng mục tiêu & Nhiều Customer Persona</h3>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Độ tuổi</label>
                    <input type="text" value={form.audience.age_range} onChange={e => updateSection('audience', 'age_range', e.target.value)} placeholder="VD: 20 - 35 tuổi" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Giới tính (nếu phù hợp)</label>
                    <input type="text" value={form.audience.gender} onChange={e => updateSection('audience', 'gender', e.target.value)} placeholder="VD: Nữ / Tất cả" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Thu nhập / Nghề nghiệp</label>
                    <input type="text" value={form.audience.income} onChange={e => updateSection('audience', 'income', e.target.value)} placeholder="VD: 10-25 triệu, Nhân viên VP / Sinh viên" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div className="md:col-span-3">
                    <label className="block font-semibold text-slate-700 mb-1">Nhu cầu & Nỗi đau (Pain Points)</label>
                    <textarea rows="2" value={form.audience.pain_points} onChange={e => updateSection('audience', 'pain_points', e.target.value)} placeholder="Mô tả vấn đề thực tế khách hàng đang gặp phải..." className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  {mode === 'advanced' && (
                    <>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Hành vi mua hàng</label>
                        <input type="text" value={form.audience.buying_behavior} onChange={e => updateSection('audience', 'buying_behavior', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Động lực mua hàng</label>
                        <input type="text" value={form.audience.motivations} onChange={e => updateSection('audience', 'motivations', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Rào cản & Yếu tố quyết định</label>
                        <input type="text" value={form.audience.barriers} onChange={e => updateSection('audience', 'barriers', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
                      </div>
                    </>
                  )}
                </div>

                {/* Multiple Customer Personas */}
                <div className="pt-2 border-t border-slate-100 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-800 flex items-center gap-1.5">
                      <User className="w-4 h-4 text-indigo-600" /> Danh sách Customer Persona ({(form.audience.personas || []).length})
                    </span>
                    <button type="button" onClick={addPersona} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 hover:bg-indigo-100 font-semibold cursor-pointer">
                      <Plus className="w-3.5 h-3.5" /> Thêm Persona
                    </button>
                  </div>
                  {(form.audience.personas || []).length === 0 ? (
                    <div className="p-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200 text-slate-500">
                      Chưa có Persona cụ thể. Bạn có thể thêm nhiều nhóm khách hàng mục tiêu để dùng trực tiếp trong Campaign Builder.
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      {form.audience.personas.map((p, idx) => (
                        <div key={p.id || idx} className="p-3 rounded-xl border border-slate-200 bg-slate-50/50 space-y-2">
                          <div className="flex items-center justify-between gap-2">
                            <input type="text" value={p.name} onChange={e => updatePersona(idx, 'name', e.target.value)} placeholder={`Tên Persona #${idx + 1} (VD: Nhân viên văn phòng da dầu)`} className="font-bold text-slate-900 bg-white px-2 py-1 rounded border border-slate-200 flex-1" />
                            <button type="button" onClick={() => removePersona(idx)} className="text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>
                          </div>
                          <div className="grid grid-cols-2 gap-2">
                            <input type="text" value={p.age_range} onChange={e => updatePersona(idx, 'age_range', e.target.value)} placeholder="Độ tuổi..." className="p-1.5 bg-white border border-slate-200 rounded" />
                            <input type="text" value={p.preferred_channels} onChange={e => updatePersona(idx, 'preferred_channels', e.target.value)} placeholder="Kênh hay dùng..." className="p-1.5 bg-white border border-slate-200 rounded" />
                            <input type="text" value={p.needs} onChange={e => updatePersona(idx, 'needs', e.target.value)} placeholder="Nhu cầu chính..." className="col-span-2 p-1.5 bg-white border border-slate-200 rounded" />
                            <input type="text" value={p.pain_points} onChange={e => updatePersona(idx, 'pain_points', e.target.value)} placeholder="Nỗi đau / Rào cản..." className="col-span-2 p-1.5 bg-white border border-slate-200 rounded" />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* STEP 4: ĐỐI THỦ (ZERO FAKE DATA) */}
            {step === 4 && (
              <div className="space-y-3 text-xs">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-slate-900">Bước 4: Đối thủ cạnh tranh (nhiều đối thủ)</h3>
                    <p className="text-[11px] text-slate-500">Nếu bạn bỏ trống mục này, báo cáo sẽ ghi nhận thiếu dữ liệu và <strong>tuyệt đối không tự bịa số liệu đối thủ</strong>.</p>
                  </div>
                  <button type="button" onClick={addCompetitor} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 font-semibold cursor-pointer">
                    <Plus className="w-3.5 h-3.5" /> Thêm đối thủ
                  </button>
                </div>

                {(form.competitors || []).length === 0 ? (
                  <div className="p-6 text-center rounded-xl bg-amber-50/50 border border-dashed border-amber-200 text-amber-800">
                    Chưa nhập đối thủ nào. Bạn có thể bấm "Thêm đối thủ" hoặc tiếp tục sang Bước 5 (báo cáo sẽ đánh dấu mục Đối thủ là thiếu dữ liệu thay vì tự bịa).
                  </div>
                ) : (
                  <div className="space-y-3">
                    {form.competitors.map((c, idx) => (
                      <div key={c.id || idx} className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/40 space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-slate-700">Đối thủ #{idx + 1}</span>
                          <button type="button" onClick={() => removeCompetitor(idx)} className="text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>
                        </div>
                        <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                          <input type="text" value={c.name} onChange={e => updateCompetitor(idx, 'name', e.target.value)} placeholder="Tên thương hiệu đối thủ *" className="p-2 bg-white border border-slate-200 rounded-lg font-semibold" />
                          <input type="text" value={c.competing_product} onChange={e => updateCompetitor(idx, 'competing_product', e.target.value)} placeholder="Sản phẩm cạnh tranh..." className="p-2 bg-white border border-slate-200 rounded-lg" />
                          <input type="text" value={c.price} onChange={e => updateCompetitor(idx, 'price', e.target.value)} placeholder="Mức giá (VD: 450.000đ)" className="p-2 bg-white border border-slate-200 rounded-lg" />
                          <input type="url" value={c.website} onChange={e => updateCompetitor(idx, 'website', e.target.value)} placeholder="Website (https://...)" className="p-2 bg-white border border-slate-200 rounded-lg" />
                          <input type="text" value={c.social_channels} onChange={e => updateCompetitor(idx, 'social_channels', e.target.value)} placeholder="Kênh social chính..." className="p-2 bg-white border border-slate-200 rounded-lg" />
                          <input type="text" value={c.positioning} onChange={e => updateCompetitor(idx, 'positioning', e.target.value)} placeholder="Định vị..." className="p-2 bg-white border border-slate-200 rounded-lg" />
                          <input type="text" value={c.strengths} onChange={e => updateCompetitor(idx, 'strengths', e.target.value)} placeholder="Điểm mạnh..." className="md:col-span-1 p-2 bg-white border border-slate-200 rounded-lg" />
                          <input type="text" value={c.weaknesses} onChange={e => updateCompetitor(idx, 'weaknesses', e.target.value)} placeholder="Điểm yếu..." className="md:col-span-2 p-2 bg-white border border-slate-200 rounded-lg" />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* STEP 5: THỊ TRƯỜNG & TỰ ĐỘNG TRA CỨU WEB CÓ NGUỒN */}
            {step === 5 && (
              <div className="space-y-4 text-xs">
                <h3 className="text-sm font-bold text-slate-900">Bước 5: Thị trường, Xu hướng & Tự động tra cứu Web có nguồn</h3>

                {/* Auto Web Search Control Box */}
                <div className="p-3.5 rounded-xl bg-indigo-50/70 border border-indigo-200 space-y-2">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <div className="flex items-center gap-2">
                      <Search className="w-4 h-4 text-indigo-600" />
                      <span className="font-bold text-indigo-900">Tự động tra cứu Web có lưu URL nguồn & thời điểm truy cập</span>
                    </div>
                    <label className="inline-flex items-center gap-2 cursor-pointer font-semibold text-indigo-800">
                      <input type="checkbox" checked={enableWebSearch} onChange={e => setEnableWebSearch(e.target.checked)} className="w-4 h-4 accent-indigo-600" />
                      {enableWebSearch ? 'Đang BẬT' : 'Đang TẮT (chỉ dùng dữ liệu nhập)'}
                    </label>
                  </div>
                  {providersInfo?.providers && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {providersInfo.providers.map(p => (
                        <span key={p.id} className={`px-2 py-0.5 rounded-md text-[11px] border ${p.configured ? 'bg-white border-emerald-200 text-emerald-800' : 'bg-slate-100 border-slate-200 text-slate-500'}`}>
                          {p.configured ? '●' : '○'} {p.name}
                        </span>
                      ))}
                    </div>
                  )}
                  <p className="text-[11px] text-indigo-700">
                    Tuân thủ tự động <code>robots.txt</code> & bảo vệ SSRF. Hệ thống thử Gemini Search Grounding trước, kết hợp Google News RSS & Wikipedia API miễn phí 100% và lưu đầy đủ URL + timestamp.
                  </p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Phạm vi thị trường</label>
                    <input type="text" value={form.market.scope} onChange={e => updateSection('market', 'scope', e.target.value)} placeholder="VD: Toàn quốc Việt Nam / TP.HCM & Hà Nội" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Khung thời gian phân tích</label>
                    <input type="text" value={form.market.timeframe} onChange={e => updateSection('market', 'timeframe', e.target.value)} placeholder="VD: Q4/2026 - 2027" className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div className="md:col-span-2">
                    <label className="block font-semibold text-slate-700 mb-1">Xu hướng ngành / tiêu dùng / nội dung bạn quan sát được</label>
                    <textarea rows="2" value={form.market.trends} onChange={e => updateSection('market', 'trends', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Mùa vụ & Cơ hội</label>
                    <textarea rows="2" value={form.market.opportunities} onChange={e => updateSection('market', 'opportunities', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Rủi ro & Yếu tố ảnh hưởng</label>
                    <textarea rows="2" value={form.market.risks} onChange={e => updateSection('market', 'risks', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
                  </div>
                </div>

                {/* User Reference URLs */}
                <div className="space-y-1.5">
                  <label className="block font-semibold text-slate-700">URL bài báo / báo cáo tham khảo do bạn cung cấp</label>
                  <div className="flex gap-2">
                    <input type="url" value={refUrlInput} onChange={e => setRefUrlInput(e.target.value)} placeholder="https://brandsvietnam.com/..." className="flex-1 p-2 border border-slate-200 rounded-lg" />
                    <button type="button" onClick={addRefUrl} className="px-3 py-1.5 bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white rounded-lg font-semibold cursor-pointer shadow-xs">Thêm URL</button>
                  </div>
                  {(form.market.reference_urls || []).map((u, idx) => (
                    <div key={idx} className="flex items-center justify-between bg-slate-50 px-2.5 py-1 rounded border border-slate-200">
                      <span className="truncate text-indigo-700">{u}</span>
                      <button type="button" onClick={() => removeRefUrl(idx)} className="text-slate-400 hover:text-rose-600"><X className="w-3.5 h-3.5" /></button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* STEP 6: MỤC TIÊU PHÂN TÍCH & CHẠY */}
            {step === 6 && (
              <div className="space-y-4 text-xs">
                <h3 className="text-sm font-bold text-slate-900">Bước 6: Chọn mục tiêu phân tích & Khởi chạy Báo cáo 16 mục</h3>
                <div className="flex flex-wrap gap-2">
                  {ANALYSIS_GOAL_OPTIONS.map(g => {
                    const active = (form.analysis_goals || []).includes(g);
                    return (
                      <button
                        key={g}
                        type="button"
                        onClick={() => toggleGoal(g)}
                        className={`px-3 py-1.5 rounded-lg border font-semibold cursor-pointer transition ${
                          active ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white text-slate-700 border-slate-200 hover:border-indigo-300'
                        }`}
                      >
                        {active ? '✓ ' : ''}{g}
                      </button>
                    );
                  })}
                </div>

                {/* Summary check before run */}
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5">
                  <div className="font-bold text-slate-800">Tóm tắt đầu vào trước khi phân tích:</div>
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-[11px] pt-1">
                    <div><span className="text-slate-500">Doanh nghiệp:</span> <strong>{form.business.name || 'Chưa nhập'}</strong></div>
                    <div><span className="text-slate-500">Sản phẩm:</span> <strong>{form.product.name || 'Chưa nhập'}</strong></div>
                    <div><span className="text-slate-500">Personas:</span> <strong>{(form.audience.personas || []).length}</strong></div>
                    <div><span className="text-slate-500">Đối thủ:</span> <strong>{(form.competitors || []).length}</strong></div>
                    <div><span className="text-slate-500">Tài liệu upload:</span> <strong>{(form.uploaded_docs || []).length}</strong></div>
                    <div><span className="text-slate-500">URL tham khảo:</span> <strong>{(form.market.reference_urls || []).length}</strong></div>
                    <div className="col-span-2"><span className="text-slate-500">Tra cứu Web tự động:</span> <strong className={enableWebSearch ? 'text-emerald-700' : 'text-slate-600'}>{enableWebSearch ? 'BẬT (lưu URL & thời điểm)' : 'TẮT'}</strong></div>
                  </div>
                </div>
              </div>
            )}

            {/* Navigation Footer */}
            <div className="flex items-center justify-between pt-3 border-t border-slate-100">
              <button
                type="button"
                disabled={step === 1}
                onClick={() => setStep(s => Math.max(1, s - 1))}
                className="px-3.5 py-2 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 disabled:opacity-40 cursor-pointer"
              >
                ← Bước trước
              </button>
              <div className="flex items-center gap-2">
                {step < 6 ? (
                  <button
                    type="button"
                    onClick={() => setStep(s => Math.min(6, s + 1))}
                    className="px-4 py-2 rounded-lg bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white text-xs font-semibold cursor-pointer shadow-xs"
                  >
                    Bước tiếp theo →
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={handleRunAnalysis}
                    disabled={analyzing}
                    className="inline-flex items-center gap-1.5 px-5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-xs font-bold shadow-sm cursor-pointer"
                  >
                    {analyzing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                    {analyzing ? 'Đang thu thập nguồn & phân tích 16 mục...' : 'Tạo Báo cáo 16 mục có nguồn'}
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ==================== REPORT VIEW (16 SECTIONS + SOURCES) ==================== */}
      {viewMode === 'report' && reportData && (
        <div className="space-y-4">
          {/* Missing Information Alert */}
          {(reportData.missing_information || []).length > 0 && (
            <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 space-y-1.5">
              <div className="flex items-center gap-2 text-xs font-bold text-amber-900">
                <AlertTriangle className="w-4 h-4 text-amber-600" />
                Thông tin còn thiếu cần bổ sung (Hệ thống KHÔNG tự bịa số liệu cho các mục này):
              </div>
              <ul className="list-disc pl-5 text-xs text-amber-800 space-y-0.5">
                {reportData.missing_information.map((m, i) => <li key={i}>{m}</li>)}
              </ul>
            </div>
          )}

          {/* Legend */}
          <div className="flex flex-wrap items-center gap-2 text-[11px] bg-white border border-slate-200 rounded-xl px-3.5 py-2">
            <span className="font-bold text-slate-600">Chú thích nhãn nguồn:</span>
            {Object.entries(EVIDENCE_BADGE).map(([k, v]) => (
              <span key={k} className={`px-2 py-0.5 rounded-full border font-semibold ${v.cls}`}>{v.label}</span>
            ))}
          </div>

          {/* 16 Structured Sections */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {sectionsOrder.map((secKey) => {
              const sec = reportData.sections?.[secKey];
              if (!sec) return null;
              return (
                <div key={secKey} className="bg-white rounded-xl border border-slate-200 p-4 space-y-2.5 shadow-2xs">
                  <div className="flex items-start justify-between gap-2 border-b border-slate-100 pb-2">
                    <h4 className="text-xs font-bold text-slate-900">{sec.title || secKey}</h4>
                    {sec.status === 'insufficient_data' && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800 shrink-0">Thiếu dữ liệu</span>
                    )}
                  </div>
                  {sec.summary && (
                    <p className="text-xs font-semibold text-indigo-900 bg-indigo-50/50 rounded-lg px-2.5 py-1.5">{sec.summary}</p>
                  )}
                  <div className="space-y-2">
                    {(sec.items || []).map((item, idx) => {
                      const ev = EVIDENCE_BADGE[item.evidence_type] || EVIDENCE_BADGE.ai_insight;
                      const cf = CONFIDENCE_BADGE[item.confidence] || CONFIDENCE_BADGE.medium;
                      return (
                        <div key={idx} className="text-xs text-[#273C34] pb-2.5 border-b border-[#E3EAE6] last:border-b-0 last:pb-0 space-y-1">
                          <div className="leading-relaxed">{item.statement}</div>
                          <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                            <span className={`px-1.5 py-0.5 rounded border font-semibold ${ev.cls}`}>{item.evidence_label || ev.label}</span>
                            <span className={`px-1.5 py-0.5 rounded font-semibold ${cf.cls}`}>{cf.label}</span>
                            {(item.source_urls || []).map((u, ui) => (
                              <a key={ui} href={u} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-indigo-600 hover:underline max-w-[200px] truncate">
                                <ExternalLink className="w-2.5 h-2.5 shrink-0" /> Nguồn #{ui + 1}
                              </a>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Sources & Access Timestamps Table */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-2.5 shadow-2xs">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold text-slate-900 flex items-center gap-1.5">
                <Globe className="w-4 h-4 text-emerald-600" /> Danh sách Nguồn dữ liệu đã thu thập ({(activeReport?.sources || []).length})
              </h4>
              <span className="text-[11px] font-mono text-slate-500">
                Web search: {activeReport?.web_search_used ? 'Đã dùng nguồn thực' : 'Không dùng / Không có nguồn ngoài'}
              </span>
            </div>
            {(activeReport?.sources || []).length === 0 ? (
              <div className="text-xs text-slate-500 py-3">Không có nguồn web hoặc tài liệu đính kèm (báo cáo tổng hợp từ dữ liệu người dùng nhập).</div>
            ) : (
              <div className="divide-y divide-slate-100 text-xs">
                {activeReport.sources.map((s, idx) => (
                  <div key={idx} className="py-2 flex flex-col sm:flex-row sm:items-center justify-between gap-1.5">
                    <div className="min-w-0">
                      <div className="font-semibold text-slate-800 truncate">{s.title}</div>
                      {s.url && (
                        <a href={s.url} target="_blank" rel="noreferrer" className="text-[11px] text-indigo-600 hover:underline break-all inline-flex items-center gap-1">
                          {s.url} <ExternalLink className="w-3 h-3 shrink-0" />
                        </a>
                      )}
                    </div>
                    <div className="flex items-center gap-2 shrink-0 text-[10px] font-mono text-slate-500">
                      <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">{s.provider || s.source_type}</span>
                      <span className="inline-flex items-center gap-0.5"><Clock className="w-3 h-3" /> {(s.accessed_at || '').slice(0, 19)}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// =====================================================================
// CÁC TAB PHỤ TƯƠNG THÍCH NGƯỢC (SWOT / ĐỐI THỦ / STP)
// =====================================================================
function SwotTab({ currentCampaign }) {
  const [swot, setSwot] = useState({ strengths: '', weaknesses: '', opportunities: '', threats: '' });
  const [aiLoading, setAiLoading] = useState(false);
  const [aiResult, setAiResult] = useState(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (currentCampaign?.id) {
      fetchMarketAnalysisApi(currentCampaign.id).then(data => {
        if (data && data.swot) {
          setSwot(data.swot);
          if (data.swot_output) setAiResult(data.swot_output);
        }
      }).catch(() => {});
    }
  }, [currentCampaign?.id]);

  const cells = [
    { key: 'strengths', label: 'Điểm mạnh (Strengths)', icon: <Zap className="w-4 h-4 text-emerald-600" />, badge: 'Nội tại' },
    { key: 'weaknesses', label: 'Điểm yếu (Weaknesses)', icon: <AlertTriangle className="w-4 h-4 text-amber-600" />, badge: 'Hạn chế' },
    { key: 'opportunities', label: 'Cơ hội (Opportunities)', icon: <TrendingUp className="w-4 h-4 text-indigo-600" />, badge: 'Thị trường' },
    { key: 'threats', label: 'Thách thức (Threats)', icon: <ShieldCheck className="w-4 h-4 text-rose-600" />, badge: 'Rủi ro' },
  ];

  const handleAiAnalyze = async () => {
    setAiLoading(true);
    setAiResult(null);
    const result = await callAiJobApi('market_intel', { type: 'swot', campaign_id: currentCampaign?.id || 1, data: swot });
    const output = result ? (result.output || result.message || 'Phân tích hoàn tất.') : 'Không thể kết nối AI.';
    setAiResult(output);
    if (currentCampaign?.id && result) saveMarketAnalysisApi(currentCampaign.id, { swot }).catch(() => {});
    setAiLoading(false);
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {cells.map(({ key, label, icon, badge }) => (
          <div key={key} className="bg-white rounded-xl border border-slate-200 p-4 shadow-2xs">
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">{icon}<span className="text-xs font-bold text-slate-800">{label}</span></div>
              <span className="text-[10px] font-medium text-slate-400 bg-slate-100 px-2 py-0.5 rounded-full">{badge}</span>
            </div>
            <textarea rows="4" placeholder={`Nhập ${label.toLowerCase()}...`} value={swot[key]} onChange={e => setSwot({ ...swot, [key]: e.target.value })} className="w-full text-xs text-slate-700 focus:outline-none resize-none leading-relaxed" />
          </div>
        ))}
      </div>
      <div className="flex items-center gap-2">
        <button onClick={handleAiAnalyze} disabled={aiLoading} className="inline-flex items-center gap-1.5 bg-indigo-600 hover:bg-indigo-700 text-white px-3.5 py-2 rounded-lg font-semibold text-xs cursor-pointer">
          {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />} AI Phân tích SWOT
        </button>
      </div>
      {aiResult && (
        <div className="bg-white border border-indigo-100 rounded-xl p-4 shadow-sm space-y-2">
          <div className="flex items-center justify-between border-b border-slate-100 pb-2">
            <span className="text-xs font-bold text-indigo-700">Báo cáo Chiến lược SWOT</span>
            <button onClick={() => { navigator.clipboard.writeText(String(aiResult)); setCopied(true); setTimeout(() => setCopied(false), 1500); }} className="text-[11px] text-slate-500 inline-flex items-center gap-1">
              {copied ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />} {copied ? 'Đã chép' : 'Sao chép'}
            </button>
          </div>
          <div className="text-xs text-slate-700 whitespace-pre-line leading-relaxed">{typeof aiResult === 'string' ? aiResult : JSON.stringify(aiResult, null, 2)}</div>
        </div>
      )}
    </div>
  );
}

function CompetitorQuickTab() {
  const [competitors, setCompetitors] = useState([]);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiResult, setAiResult] = useState(null);

  const addRow = () => setCompetitors(prev => [...prev, { id: Date.now(), name: '', positioning: '', channels: '', strengths: '', weaknesses: '', data_source: '' }]);
  const removeRow = (id) => setCompetitors(prev => prev.filter(c => c.id !== id));
  const updateRow = (id, field, value) => setCompetitors(prev => prev.map(c => c.id === id ? { ...c, [field]: value } : c));

  const handleAiAnalyze = async () => {
    if (competitors.length === 0) {
      setAiResult('Chưa có dữ liệu đối thủ nào. Vui lòng thêm đối thủ thực tế trước khi phân tích (hệ thống không tự bịa số liệu đối thủ).');
      return;
    }
    setAiLoading(true);
    const result = await callAiJobApi('market_intel', { type: 'competitor', data: competitors });
    setAiResult(result ? (result.output || result.message || 'Phân tích hoàn tất.') : 'Không thể kết nối AI.');
    setAiLoading(false);
  };

  return (
    <div className="space-y-4">
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-2xs">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200 text-slate-500 font-semibold">
                <th className="px-3 py-2 text-left">Đối thủ</th>
                <th className="px-3 py-2 text-left">Định vị</th>
                <th className="px-3 py-2 text-left">Kênh</th>
                <th className="px-3 py-2 text-left">Điểm mạnh</th>
                <th className="px-3 py-2 text-left">Điểm yếu</th>
                <th className="px-3 py-2 text-left">Nguồn</th>
                <th className="w-10"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {competitors.length === 0 ? (
                <tr><td colSpan="7" className="py-8 text-center text-slate-400">Chưa có đối thủ nào. Bấm "Thêm đối thủ" để nhập dữ liệu thực.</td></tr>
              ) : competitors.map(comp => (
                <tr key={comp.id}>
                  {['name', 'positioning', 'channels', 'strengths', 'weaknesses', 'data_source'].map(f => (
                    <td key={f} className="p-2"><input type="text" value={comp[f]} onChange={e => updateRow(comp.id, f, e.target.value)} className="w-full p-1.5 border border-slate-200 rounded-lg text-xs" /></td>
                  ))}
                  <td className="p-2 text-center"><button onClick={() => removeRow(comp.id)} className="text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <button onClick={addRow} className="inline-flex items-center gap-1.5 bg-white border border-slate-200 px-3 py-1.5 rounded-lg font-semibold text-xs cursor-pointer"><Plus className="w-3.5 h-3.5" /> Thêm đối thủ</button>
        <button onClick={handleAiAnalyze} disabled={aiLoading} className="inline-flex items-center gap-1.5 bg-indigo-600 text-white px-3.5 py-1.5 rounded-lg font-semibold text-xs cursor-pointer">
          {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />} AI Tìm Khoảng Trống
        </button>
      </div>
      {aiResult && <div className="bg-white border border-indigo-100 rounded-xl p-4 text-xs text-slate-700 whitespace-pre-line">{typeof aiResult === 'string' ? aiResult : JSON.stringify(aiResult, null, 2)}</div>}
    </div>
  );
}

const TABS = [
  { id: 'structured', label: 'Phân tích 360° (16 mục có nguồn)' },
  { id: 'swot', label: 'Ma trận SWOT nhanh' },
  { id: 'competitor', label: 'Bảng đối thủ nhanh' },
];

export default function MarketAnalysis({ currentCampaign, currentUser, onSendToCampaignBuilder }) {
  const [activeTab, setActiveTab] = useState('structured');

  return (
    <div className="space-y-4">
      <div className="swatch-header-banner">
        <div className="h-[4px] bg-[#1D644F]" aria-hidden="true" />
        <div className="px-5 py-4 flex flex-col xl:flex-row xl:items-center justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-[22px] font-extrabold text-[#12241F] tracking-tight leading-tight">Phân tích Thị trường & Chiến lược (v3.1)</h1>
            <p className="text-xs text-[#4D645C] mt-1">
              Quy trình nhập liệu 6 bước, tra cứu web có lưu URL & thời điểm truy cập, báo cáo 16 mục gắn nhãn nguồn trung thực.
            </p>
          </div>

          <div className="flex flex-wrap sm:flex-nowrap items-center gap-1 bg-[#EBF2FF] p-1 rounded-[10px] border border-[#CFE0FF] self-start xl:self-auto shrink-0">
            {TABS.map(tab => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`px-2.5 py-1.5 rounded-[8px] text-[11.5px] font-bold whitespace-nowrap transition cursor-pointer select-none ${
                  activeTab === tab.id ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A] hover:bg-white/80'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {activeTab === 'structured' && (
        <StructuredMarketAnalysisTab
          currentCampaign={currentCampaign}
          currentUser={currentUser}
          onSendToCampaignBuilder={onSendToCampaignBuilder}
        />
      )}
      {activeTab === 'swot' && <SwotTab currentCampaign={currentCampaign} />}
      {activeTab === 'competitor' && <CompetitorQuickTab />}
    </div>
  );
}
