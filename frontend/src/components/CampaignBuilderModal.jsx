import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import {
  listMarketReports,
  getMarketReport,
  fetchBrandRules,
  suggestCampaignContentMix,
  createCampaignFromBuilder,
  getCampaignStrategy,
  saveCampaignStrategyDraft,
  generateCampaignAiPlan,
  confirmCampaignStrategy,
  runCampaignPipeline,
} from '../api';
import {
  X,
  Plus,
  Trash2,
  Save,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  Loader2,
  ShieldCheck,
  Users,
  Rocket,
  Layers,
} from 'lucide-react';

const OBJECTIVE_OPTIONS = [
  'Awareness', 'Reach', 'Engagement', 'Traffic', 'Lead',
  'Conversion', 'Sales', 'Retention', 'Loyalty', 'Product Launch',
];

const CHANNEL_OPTIONS = [
  'Facebook', 'Instagram', 'TikTok', 'YouTube', 'Website', 'Email', 'KOL/KOC', 'SEO',
];

const CONTENT_MIX_FIELDS = [
  { key: 'educational', label: 'Educational' },
  { key: 'promotional', label: 'Promotional' },
  { key: 'entertainment', label: 'Entertainment' },
  { key: 'storytelling', label: 'Storytelling' },
  { key: 'ugc', label: 'UGC' },
  { key: 'review', label: 'Review' },
  { key: 'demo', label: 'Demo' },
  { key: 'social_proof', label: 'Social Proof' },
  { key: 'community', label: 'Community' },
];

const BUILDER_STEPS = [
  { id: 1, label: '1. Cơ bản' },
  { id: 2, label: '2. Mục tiêu & KPI' },
  { id: 3, label: '3. Ngân sách (100%)' },
  { id: 4, label: '4. Khách hàng' },
  { id: 5, label: '5. Kênh' },
  { id: 6, label: '6. Content Strategy' },
  { id: 7, label: '7. Sáng tạo' },
  { id: 8, label: '8. KOL/KOC' },
  { id: 9, label: '9. Tuân thủ & Kế hoạch AI' },
];

function createDefaultBuilderPayload(campaign = null, currentUser = null) {
  const today = new Date().toISOString().slice(0, 10);
  const next30 = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10);
  const channelsInit = (Array.isArray(campaign?.channels) ? campaign.channels : [])
    .filter(Boolean)
    .map(ch => ({
      channel: ch,
      objective: 'Awareness',
      audience: '',
      message: '',
      content_types: 'Bài viết, Video ngắn',
      frequency: '3 bài/tuần',
      budget: '',
      kpi: '',
    }));

  return {
    basic: {
      name: campaign?.name || '',
      code: campaign?.sku || '',
      brand_name: '',
      product_name: campaign?.product_name || '',
      description: '',
      start_date: campaign?.start_date || today,
      end_date: campaign?.end_date || next30,
      owner: currentUser?.name || 'Marketing Lead',
      status: campaign?.status || 'Draft',
    },
    objectives: [
      { type: 'Awareness', kpi_metric: '', kpi_target: '', unit: '' },
    ],
    budget: {
      total_amount: '',
      currency: 'VND',
      allocation_pct: {
        ads: 45,
        content_production: 20,
        kol_koc: 20,
        promotion: 10,
        contingency: 5,
      },
      target_cpa: '',
      target_roas: '',
    },
    audience: {
      summary: campaign?.target_audience || '',
      selected_personas: [],
    },
    channels: channelsInit.length > 0 ? channelsInit : [
      { channel: 'Facebook', objective: 'Awareness', audience: '', message: '', content_types: 'Bài viết, Carousel', frequency: '3 bài/tuần', budget: '', kpi: '' },
      { channel: 'TikTok', objective: 'Reach', audience: '', message: '', content_types: 'Video ngắn 30s', frequency: '4 video/tuần', budget: '', kpi: '' },
    ],
    content_strategy: {
      mix_pct: {
        educational: 20,
        promotional: 15,
        entertainment: 15,
        storytelling: 10,
        ugc: 10,
        review: 10,
        demo: 10,
        social_proof: 5,
        community: 5,
      },
    },
    creative: {
      creative_direction: '',
      key_message: '',
      big_idea: '',
      slogan: '',
      visual_direction: '',
      tone_of_voice: 'Chuyên gia & Thân thiện',
      content_pillars: [],
      hashtags: '',
      cta: '',
      brand_rule_id: 1,
    },
    kol_partners: [],
    compliance: {
      forbidden_words: '',
      allowed_claims: '',
      claims_needing_proof: '',
      industry_regulations: 'Luật Quảng cáo Việt Nam & Chính sách Meta/TikTok',
      supporting_docs: '',
    },
  };
}

export default function CampaignBuilderModal({
  isOpen,
  onClose,
  existingCampaign = null,
  initialMarketReportId = null,
  currentUser = null,
  onCampaignSaved,
  onNavigateToStudio,
}) {
  const [step, setStep] = useState(1);
  const [campaignId, setCampaignId] = useState(existingCampaign?.id || null);
  const [marketReportId, setMarketReportId] = useState(initialMarketReportId || '');
  const [marketReports, setMarketReports] = useState([]);
  const [brandRules, setBrandRules] = useState([]);
  const [payload, setPayload] = useState(() => createDefaultBuilderPayload(existingCampaign, currentUser));
  const [pillarInput, setPillarInput] = useState('');

  const [strategyStatus, setStrategyStatus] = useState('draft');
  const [aiPlan, setAiPlan] = useState(null);
  const [editableStrategySummary, setEditableStrategySummary] = useState('');

  const [saving, setSaving] = useState(false);
  const [planning, setPlanning] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [runningPipeline, setRunningPipeline] = useState(false);
  const [adStyle, setAdStyle] = useState('auto_mix');
  const [notice, setNotice] = useState(null);
  const [validationErrors, setValidationErrors] = useState([]);
  const BUILDER_LS_KEY = `aura_campaign_builder_autosave_${existingCampaign?.id || 'new'}`;

  // Tự động lưu nháp form 9 bước vào localStorage để chống mất dữ liệu khi đóng modal / F5
  useEffect(() => {
    if (!isOpen) return;
    try {
      localStorage.setItem(BUILDER_LS_KEY, JSON.stringify({ payload, step, marketReportId, savedAt: Date.now() }));
    } catch {}
  }, [isOpen, payload, step, marketReportId, BUILDER_LS_KEY]);

  useEffect(() => {
    if (!isOpen) return;
    setNotice(null);
    setValidationErrors([]);
    setStep(1);
    setCampaignId(existingCampaign?.id || null);

    // Nếu tạo mới và có bản nháp cục bộ chưa gửi -> tự động khôi phục
    if (!existingCampaign?.id) {
      try {
        const saved = localStorage.getItem('aura_campaign_builder_autosave_new');
        if (saved) {
          const parsed = JSON.parse(saved);
          if (parsed?.payload?.basic) {
            setPayload(prev => ({ ...prev, ...parsed.payload }));
            if (parsed.marketReportId) setMarketReportId(parsed.marketReportId);
          }
        }
      } catch {}
    }

    listMarketReports().then(list => setMarketReports(Array.isArray(list) ? list : []));
    fetchBrandRules().then(rules => setBrandRules(Array.isArray(rules) ? rules : []));

    if (existingCampaign?.id) {
      getCampaignStrategy(existingCampaign.id).then(res => {
        if (res?.exists && res.strategy) {
          const st = res.strategy;
          const base = createDefaultBuilderPayload(existingCampaign, currentUser);
          setPayload({
            ...base,
            ...(st.builder_payload || {}),
            basic: { ...base.basic, ...(st.builder_payload?.basic || {}) },
            budget: {
              ...base.budget,
              ...(st.builder_payload?.budget || {}),
              allocation_pct: { ...base.budget.allocation_pct, ...(st.builder_payload?.budget?.allocation_pct || {}) },
            },
            content_strategy: {
              mix_pct: { ...base.content_strategy.mix_pct, ...(st.builder_payload?.content_strategy?.mix_pct || {}) },
            },
            creative: { ...base.creative, ...(st.builder_payload?.creative || {}) },
            compliance: { ...base.compliance, ...(st.builder_payload?.compliance || {}) },
          });
          setMarketReportId(st.market_report_id || initialMarketReportId || '');
          setStrategyStatus(st.status || 'draft');
          const loadedPlan = st.confirmed_plan || st.ai_plan || null;
          setAiPlan(loadedPlan);
          setEditableStrategySummary(loadedPlan?.overall_strategy?.summary || '');
        } else {
          setPayload(createDefaultBuilderPayload(existingCampaign, currentUser));
          setStrategyStatus('draft');
          setAiPlan(null);
        }
      });
    } else {
      setPayload(createDefaultBuilderPayload(null, currentUser));
      setStrategyStatus('draft');
      setAiPlan(null);
      if (initialMarketReportId) {
        setMarketReportId(initialMarketReportId);
        importFromMarketReport(initialMarketReportId);
      }
    }
  }, [isOpen, existingCampaign?.id, initialMarketReportId]);

  // Khóa cuộn trang nền khi modal đang mở để người dùng luôn thấy cửa sổ Builder ở giữa màn hình
  useEffect(() => {
    if (!isOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, [isOpen]);

  const importFromMarketReport = async (repId) => {
    if (!repId) return;
    try {
      const rec = await getMarketReport(repId);
      if (!rec) {
        setNotice({ type: 'error', text: `Không tải được dữ liệu Báo cáo #${repId}.` });
        return;
      }
      const rawPersonas =
        rec.report?.sections?.customer_personas?.personas ||
        rec.report?.target_personas ||
        rec.input_payload?.audience?.personas ||
        [];
      const personas = Array.isArray(rawPersonas) ? rawPersonas : [];
      const rawAngles = rec.report?.recommended_angles;
      const angles = Array.isArray(rawAngles)
        ? rawAngles.filter(a => typeof a === 'string' && a.trim())
        : [];
      const rawUsp = rec.report?.usp ?? rec.report?.sections?.usp?.summary ?? rec.input_payload?.product?.usp ?? '';
      const usp = typeof rawUsp === 'string' ? rawUsp : (rawUsp?.summary || '');
      const brandName = rec.input_payload?.business?.brand_name || rec.business_name || rec.input_payload?.business?.name || '';
      const productName = rec.product_name || rec.input_payload?.product?.name || '';
      const audienceSummary = [
        rec.input_payload?.audience?.age_range,
        rec.input_payload?.audience?.income,
        rec.input_payload?.audience?.pain_points,
      ].filter(Boolean).join(' • ');

      setPayload(prev => ({
        ...prev,
        basic: {
          ...prev.basic,
          brand_name: prev.basic.brand_name || brandName,
          product_name: prev.basic.product_name || productName,
          name: prev.basic.name || `Chiến dịch ${productName || rec.title || ''}`.trim(),
        },
        audience: {
          ...prev.audience,
          summary: prev.audience.summary || audienceSummary,
          selected_personas: personas.length > 0 ? personas : prev.audience.selected_personas,
        },
        creative: {
          ...prev.creative,
          key_message: prev.creative.key_message || usp,
          content_pillars: prev.creative.content_pillars.length > 0 ? prev.creative.content_pillars : angles.slice(0, 4),
        },
      }));
      setNotice({ type: 'success', text: `Đã nhập ${personas.length} Customer Persona & USP từ Báo cáo #${repId}.` });
    } catch {
      setNotice({ type: 'error', text: `Có lỗi khi đọc dữ liệu từ Báo cáo #${repId}. Bạn vẫn có thể điền thủ công.` });
    }
  };

  if (!isOpen) return null;

  const budgetAlloc = payload.budget.allocation_pct || {};
  const budgetTotalPct = Math.round(
    Object.values(budgetAlloc).reduce((sum, v) => sum + (parseFloat(v) || 0), 0) * 100
  ) / 100;

  const mixAlloc = payload.content_strategy.mix_pct || {};
  const mixTotalPct = Math.round(
    Object.values(mixAlloc).reduce((sum, v) => sum + (parseFloat(v) || 0), 0) * 100
  ) / 100;

  const updateNested = (sec, field, val) => {
    setPayload(prev => ({ ...prev, [sec]: { ...prev[sec], [field]: val } }));
  };

  const toggleObjective = (objType) => {
    setPayload(prev => {
      const exists = prev.objectives.some(o => o.type === objType);
      const next = exists
        ? prev.objectives.filter(o => o.type !== objType)
        : [...prev.objectives, { type: objType, kpi_metric: '', kpi_target: '', unit: '' }];
      return { ...prev, objectives: next };
    });
  };

  const updateObjective = (idx, field, val) => {
    setPayload(prev => {
      const next = [...prev.objectives];
      next[idx] = { ...next[idx], [field]: val };
      return { ...prev, objectives: next };
    });
  };

  const toggleChannel = (chName) => {
    setPayload(prev => {
      const exists = prev.channels.some(c => c.channel === chName);
      const next = exists
        ? prev.channels.filter(c => c.channel !== chName)
        : [...prev.channels, { channel: chName, objective: prev.objectives[0]?.type || 'Awareness', audience: '', message: '', content_types: '', frequency: '3 bài/tuần', budget: '', kpi: '' }];
      return { ...prev, channels: next };
    });
  };

  const updateChannel = (idx, field, val) => {
    setPayload(prev => {
      const next = [...prev.channels];
      next[idx] = { ...next[idx], [field]: val };
      return { ...prev, channels: next };
    });
  };

  const handleSuggestMix = async () => {
    const objTypes = payload.objectives.map(o => o.type);
    const res = await suggestCampaignContentMix(objTypes);
    if (res?.mix_pct) {
      setPayload(prev => ({ ...prev, content_strategy: { mix_pct: res.mix_pct } }));
      setNotice({ type: 'success', text: 'Đã cập nhật tỷ lệ Content Strategy đề xuất theo mục tiêu (tổng 100%).' });
    }
  };

  const addKolRow = () => {
    setPayload(prev => ({
      ...prev,
      kol_partners: [
        ...(prev.kol_partners || []),
        { id: `k_${Date.now()}`, name: '', platform: 'TikTok', type: 'KOC', audience: '', followers: '', engagement_rate: '', cost: '', deliverable: '', timeline: '', kpi: '' },
      ],
    }));
  };

  const updateKol = (idx, field, val) => {
    setPayload(prev => {
      const next = [...(prev.kol_partners || [])];
      next[idx] = { ...next[idx], [field]: val };
      return { ...prev, kol_partners: next };
    });
  };

  const removeKol = (idx) => {
    setPayload(prev => ({ ...prev, kol_partners: (prev.kol_partners || []).filter((_, i) => i !== idx) }));
  };

  const ensureCampaignCreated = async (isDraft = true) => {
    if (campaignId) return campaignId;
    const res = await createCampaignFromBuilder({
      market_report_id: marketReportId ? Number(marketReportId) : null,
      owner_id: currentUser?.username || 'user',
      is_draft: isDraft,
      builder_payload: payload,
    });
    if (res?.error) {
      setValidationErrors(res.rawDetail?.errors || [{ message: res.detail }]);
      setNotice({ type: 'error', text: res.detail });
      return null;
    }
    setCampaignId(res.campaign_id);
    if (onCampaignSaved) await onCampaignSaved(res.campaign_id);
    return res.campaign_id;
  };

  const handleSaveDraft = async () => {
    setSaving(true);
    setValidationErrors([]);
    setNotice(null);
    if (!campaignId) {
      const cid = await ensureCampaignCreated(true);
      setSaving(false);
      if (cid) setNotice({ type: 'success', text: `Đã tạo & lưu nháp chiến dịch #${cid}. Bạn có thể thoát và quay lại tiếp tục bất cứ lúc nào.` });
      return;
    }
    const res = await saveCampaignStrategyDraft(campaignId, {
      market_report_id: marketReportId ? Number(marketReportId) : null,
      owner_id: currentUser?.username || 'user',
      builder_payload: payload,
    });
    setSaving(false);
    if (res?.error) {
      setValidationErrors(res.rawDetail?.errors || [{ message: res.detail }]);
      setNotice({ type: 'error', text: res.detail });
      return;
    }
    setNotice({ type: 'success', text: `Đã lưu nháp Campaign Builder cho chiến dịch #${campaignId}.` });
  };

  const handleGenerateAiPlan = async () => {
    setPlanning(true);
    setValidationErrors([]);
    setNotice(null);
    const cid = await ensureCampaignCreated(false);
    if (!cid) {
      setPlanning(false);
      return;
    }
    const res = await generateCampaignAiPlan(cid, {
      market_report_id: marketReportId ? Number(marketReportId) : null,
      owner_id: currentUser?.username || 'user',
      brand_rule_id: Number(payload.creative.brand_rule_id || 1),
      builder_payload: payload,
    });
    setPlanning(false);
    if (res?.error) {
      setValidationErrors(res.rawDetail?.errors || [{ message: res.detail }]);
      setNotice({ type: 'error', text: res.detail });
      return;
    }
    setAiPlan(res.ai_plan);
    setEditableStrategySummary(res.ai_plan?.overall_strategy?.summary || '');
    setStrategyStatus('ai_proposed');
    setNotice({ type: 'success', text: 'AI đã đề xuất kế hoạch chiến dịch (kèm lý do & nhãn ước tính). Hãy kiểm tra, chỉnh sửa và bấm Xác nhận kế hoạch.' });
  };

  const handleConfirmPlan = async () => {
    if (!campaignId || !aiPlan) return;
    setConfirming(true);
    const updatedPlan = {
      ...aiPlan,
      overall_strategy: {
        ...(aiPlan.overall_strategy || {}),
        summary: editableStrategySummary || aiPlan.overall_strategy?.summary || '',
      },
    };
    const res = await confirmCampaignStrategy(campaignId, {
      market_report_id: marketReportId ? Number(marketReportId) : null,
      owner_id: currentUser?.username || 'user',
      confirmed_by: currentUser?.name || 'Marketing Lead',
      builder_payload: payload,
      confirmed_plan: updatedPlan,
    });
    setConfirming(false);
    if (res?.error) {
      setNotice({ type: 'error', text: res.detail });
      return;
    }
    setAiPlan(updatedPlan);
    setStrategyStatus('confirmed');
    if (onCampaignSaved) await onCampaignSaved(campaignId);
    setNotice({ type: 'success', text: 'Đã xác nhận kế hoạch! Bây giờ bạn có thể chạy AI Orchestrator tạo bài viết theo kế hoạch này.' });
  };

  const handleRunOrchestrator = async () => {
    if (!campaignId) return;
    setRunningPipeline(true);
    setNotice(null);
    const res = await runCampaignPipeline(campaignId, Number(payload.creative.brand_rule_id || 1), 5, adStyle);
    setRunningPipeline(false);
    if (!res || res.error) {
      setNotice({ type: 'error', text: res?.detail || 'Lỗi khi chạy AI Orchestrator.' });
      return;
    }
    setNotice({
      type: 'success',
      text: `Orchestrator đã tạo ${res.posts_count || 0} bài viết theo kế hoạch đã xác nhận (Compliance TB: ${res.overall_score}/100)!`,
    });
    if (onCampaignSaved) await onCampaignSaved(campaignId);
  };

  const modalContent = (
    <div className="aura-modal-backdrop fixed inset-0 z-[100] bg-[#081814]/65 flex items-center justify-center p-3 sm:p-5 overflow-y-auto">
      <div className="aura-modal-card bg-white rounded-[14px] max-w-5xl w-full max-h-[92vh] flex flex-col shadow-2xl border border-[#C5D1CB] overflow-hidden my-auto">
        <div className="h-[4px] swatch-band-spectrum shrink-0" aria-hidden="true" />
        {/* Header */}
        <div className="px-5 py-4 border-b border-[#D5E1F7] flex items-center justify-between bg-gradient-to-r from-[#DBEAFE] via-[#EDE9FE] to-[#D1FAE5] text-[#0F172A]">
          <div>
            <div className="flex items-center gap-2.5 flex-wrap">
              <div className="w-7 h-7 rounded-[8px] bg-gradient-to-br from-[#FF758C] to-[#F95A3A] text-white flex items-center justify-center shrink-0 shadow-xs">
                <Layers className="w-4 h-4" />
              </div>
              <h3 className="font-extrabold text-[15px] text-[#0F172A] tracking-tight">
                Campaign Builder v3.1 (9 bước) {campaignId ? `— Chiến dịch #${campaignId}` : '— Tạo mới'}
              </h3>
              <span className={`px-2 py-0.5 rounded-[5px] text-[10px] font-mono font-bold uppercase ${
                strategyStatus === 'confirmed' ? 'bg-[#10B981] text-white'
                  : strategyStatus === 'ai_proposed' ? 'bg-[#DBEAFE] text-[#1D4ED8] border border-[#93C5FD]'
                  : 'bg-[#FEF3C7] text-[#B45309] border border-[#FCD34D]'
              }`}>
                {strategyStatus}
              </span>
            </div>
            <p className="text-[11px] text-[#475569] mt-1">Lưu nháp bất cứ lúc nào • Kiểm tra tổng ngân sách = 100% • Kế hoạch AI cần xác nhận trước khi sinh bài</p>
          </div>
          <button type="button" onClick={onClose} className="p-1.5 text-[#475569] hover:text-[#0F172A] hover:bg-white/60 rounded-[7px] cursor-pointer transition">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* 9-Step Horizontal Navigation */}
        <div className="px-4 py-2.5 bg-[#F5F8F6] border-b border-[#D3DCD7] flex items-center gap-1.5 overflow-x-auto shrink-0">
          {BUILDER_STEPS.map(s => (
            <button
              key={s.id}
              type="button"
              onClick={() => setStep(s.id)}
              className={`px-2.5 py-1.5 rounded-[7px] text-[11px] font-bold shrink-0 cursor-pointer transition ${
                step === s.id
                  ? 'bg-[#C43E1F] text-white shadow-[0_2px_6px_-1px_rgba(196,62,31,0.3)]'
                  : 'bg-white border border-[#CFD9D3] text-[#3B5048] hover:border-[#14332B] hover:text-[#12241F]'
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs">
          {notice && (
            <div className={`px-3.5 py-2.5 rounded-xl border font-semibold flex items-center gap-2 ${
              notice.type === 'error' ? 'bg-rose-50 text-rose-700 border-rose-200' : 'bg-emerald-50 text-emerald-700 border-emerald-200'
            }`}>
              {notice.type === 'error' ? <AlertTriangle className="w-4 h-4 shrink-0" /> : <CheckCircle2 className="w-4 h-4 shrink-0" />}
              <span>{notice.text}</span>
            </div>
          )}

          {validationErrors.length > 0 && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 space-y-1">
              <div className="font-bold">Cần sửa các lỗi kiểm tra hợp lệ sau:</div>
              <ul className="list-disc pl-4 space-y-0.5">
                {validationErrors.map((e, i) => <li key={i}>{e.step ? `[Bước ${e.step}] ` : ''}{e.message}</li>)}
              </ul>
            </div>
          )}

          {/* STEP 1: CƠ BẢN */}
          {step === 1 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Tên chiến dịch *</label>
                <input type="text" value={payload.basic.name} onChange={e => updateNested('basic', 'name', e.target.value)} placeholder="VD: Chiến dịch Ra mắt Kem Chống Nắng Hè 2026" className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Mã chiến dịch (SKU/Code)</label>
                <input type="text" value={payload.basic.code} onChange={e => updateNested('basic', 'code', e.target.value)} placeholder="VD: CAM-2026-SUN01" className="w-full p-2 border border-slate-200 rounded-lg font-mono" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Thương hiệu</label>
                <input type="text" value={payload.basic.brand_name} onChange={e => updateNested('basic', 'brand_name', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Sản phẩm mục tiêu *</label>
                <input type="text" value={payload.basic.product_name} onChange={e => updateNested('basic', 'product_name', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Ngày bắt đầu</label>
                <input type="date" value={payload.basic.start_date} onChange={e => updateNested('basic', 'start_date', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Ngày kết thúc</label>
                <input type="date" value={payload.basic.end_date} onChange={e => updateNested('basic', 'end_date', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Người phụ trách</label>
                <input type="text" value={payload.basic.owner} onChange={e => updateNested('basic', 'owner', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Trạng thái vòng đời</label>
                <select value={payload.basic.status} onChange={e => updateNested('basic', 'status', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg bg-white">
                  <option value="Draft">Draft</option>
                  <option value="In-Progress">In-Progress</option>
                  <option value="Approved">Approved</option>
                  <option value="Completed">Completed</option>
                </select>
              </div>
              <div className="md:col-span-2">
                <label className="block font-semibold text-slate-700 mb-1">Mô tả tổng quan chiến dịch</label>
                <textarea rows="2" value={payload.basic.description} onChange={e => updateNested('basic', 'description', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
            </div>
          )}

          {/* STEP 2: MỤC TIÊU & KPI */}
          {step === 2 && (
            <div className="space-y-4">
              <div>
                <label className="block font-bold text-slate-800 mb-2">Chọn các mục tiêu chiến dịch (chọn nhiều):</label>
                <div className="flex flex-wrap gap-1.5">
                  {OBJECTIVE_OPTIONS.map(o => {
                    const active = payload.objectives.some(x => x.type === o);
                    return (
                      <button
                        key={o}
                        type="button"
                        onClick={() => toggleObjective(o)}
                        className={`px-3 py-1.5 rounded-lg border font-semibold cursor-pointer ${
                          active ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white text-slate-700 border-slate-200'
                        }`}
                      >
                        {active ? '✓ ' : ''}{o}
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="space-y-2">
                <div className="font-bold text-slate-800">KPI cho từng mục tiêu (người dùng tự nhập — không mặc định số liệu):</div>
                {payload.objectives.map((obj, idx) => (
                  <div key={obj.type} className="grid grid-cols-1 md:grid-cols-4 gap-2 p-2.5 rounded-xl bg-slate-50 border border-slate-200 items-center">
                    <span className="font-bold text-indigo-700">{obj.type}</span>
                    <input type="text" value={obj.kpi_metric} onChange={e => updateObjective(idx, 'kpi_metric', e.target.value)} placeholder="Chỉ số KPI (VD: Leads, Orders, Reach)" className="p-1.5 bg-white border border-slate-200 rounded-lg" />
                    <input type="number" value={obj.kpi_target} onChange={e => updateObjective(idx, 'kpi_target', e.target.value)} placeholder="Mục tiêu số..." className="p-1.5 bg-white border border-slate-200 rounded-lg font-mono" />
                    <input type="text" value={obj.unit} onChange={e => updateObjective(idx, 'unit', e.target.value)} placeholder="Đơn vị (VD: đơn, lượt, %)" className="p-1.5 bg-white border border-slate-200 rounded-lg" />
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* STEP 3: NGÂN SÁCH (TỰ KIỂM TRA TỔNG = 100%) */}
          {step === 3 && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <div className="md:col-span-2">
                  <label className="block font-semibold text-slate-700 mb-1">Tổng ngân sách</label>
                  <input type="number" value={payload.budget.total_amount} onChange={e => updateNested('budget', 'total_amount', e.target.value)} placeholder="VD: 150000000" className="w-full p-2 border border-slate-200 rounded-lg font-mono" />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Đơn vị tiền tệ</label>
                  <select value={payload.budget.currency} onChange={e => updateNested('budget', 'currency', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg bg-white">
                    <option value="VND">VND</option>
                    <option value="USD">USD</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">ROAS / CPA mục tiêu</label>
                  <input type="text" value={payload.budget.target_roas} onChange={e => updateNested('budget', 'target_roas', e.target.value)} placeholder="VD: ROAS 3.0x" className="w-full p-2 border border-slate-200 rounded-lg" />
                </div>
              </div>

              <div className={`p-4 rounded-xl border space-y-3 ${Math.abs(budgetTotalPct - 100) < 0.01 ? 'bg-emerald-50/40 border-emerald-200' : 'bg-rose-50/50 border-rose-300'}`}>
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-900">Phân bổ ngân sách theo % (Bắt buộc tổng = 100%):</span>
                  <span className={`font-mono font-bold px-2.5 py-0.5 rounded-full ${Math.abs(budgetTotalPct - 100) < 0.01 ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-700'}`}>
                    Tổng: {budgetTotalPct}% {Math.abs(budgetTotalPct - 100) < 0.01 ? '✓ Hợp lệ' : '✗ Sai tổng (cần 100%)'}
                  </span>
                </div>
                <div className="grid grid-cols-2 md:grid-cols-5 gap-2.5">
                  {[
                    { key: 'ads', label: 'Quảng cáo (%)' },
                    { key: 'content_production', label: 'Sản xuất ND (%)' },
                    { key: 'kol_koc', label: 'KOL / KOC (%)' },
                    { key: 'promotion', label: 'Khuyến mãi (%)' },
                    { key: 'contingency', label: 'Dự phòng (%)' },
                  ].map(item => (
                    <div key={item.key}>
                      <label className="block text-[11px] font-semibold text-slate-700 mb-1">{item.label}</label>
                      <input
                        type="number"
                        min="0"
                        max="100"
                        value={budgetAlloc[item.key] ?? 0}
                        onChange={e => setPayload(prev => ({
                          ...prev,
                          budget: {
                            ...prev.budget,
                            allocation_pct: { ...prev.budget.allocation_pct, [item.key]: parseFloat(e.target.value) || 0 },
                          },
                        }))}
                        className="w-full p-2 bg-white border border-slate-200 rounded-lg font-mono"
                      />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* STEP 4: KHÁCH HÀNG (IMPORT PERSONA TỪ MARKET ANALYSIS) */}
          {step === 4 && (
            <div className="space-y-4">
              <div className="p-3.5 rounded-xl bg-indigo-50/70 border border-indigo-200 space-y-2">
                <label className="block font-bold text-indigo-900">Liên kết Báo cáo Market Analysis (Phase 3A) để nhập tự động Persona & USP:</label>
                <div className="flex gap-2">
                  <select
                    value={marketReportId}
                    onChange={e => setMarketReportId(e.target.value)}
                    className="flex-1 p-2 bg-white border border-indigo-200 rounded-lg"
                  >
                    <option value="">-- Chọn báo cáo Market Analysis đã lưu --</option>
                    {marketReports.map(r => (
                      <option key={r.id} value={r.id}>#{r.id} — {r.title} ({r.status})</option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={!marketReportId}
                    onClick={() => importFromMarketReport(marketReportId)}
                    className="px-3.5 py-2 bg-indigo-600 text-white rounded-lg font-semibold disabled:opacity-40 cursor-pointer"
                  >
                    Nhập Persona
                  </button>
                </div>
              </div>

              <div>
                <label className="block font-semibold text-slate-700 mb-1">Tóm tắt tệp khách hàng mục tiêu</label>
                <textarea rows="2" value={payload.audience.summary} onChange={e => updateNested('audience', 'summary', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>

              <div className="space-y-2">
                <div className="font-bold text-slate-800 flex items-center gap-1.5">
                  <Users className="w-4 h-4 text-indigo-600" /> Customer Personas đã chọn ({(payload.audience.selected_personas || []).length})
                </div>
                {(payload.audience.selected_personas || []).map((p, idx) => (
                  <div key={idx} className="p-3 rounded-xl bg-slate-50 border border-slate-200 flex items-start justify-between gap-2">
                    <div>
                      <div className="font-bold text-slate-900">{p.name} ({p.age_range || 'Chưa rõ tuổi'})</div>
                      <div className="text-slate-600">Nhu cầu: {p.needs || '—'} | Nỗi đau: {p.pain_points || '—'}</div>
                    </div>
                    <button type="button" onClick={() => updateNested('audience', 'selected_personas', payload.audience.selected_personas.filter((_, i) => i !== idx))} className="text-slate-400 hover:text-rose-600">
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* STEP 5: KÊNH TRUYỀN THÔNG */}
          {step === 5 && (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-1.5">
                {CHANNEL_OPTIONS.map(ch => {
                  const active = payload.channels.some(c => c.channel === ch);
                  return (
                    <button
                      key={ch}
                      type="button"
                      onClick={() => toggleChannel(ch)}
                      className={`px-3 py-1.5 rounded-lg border font-semibold cursor-pointer ${
                        active ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white text-slate-700 border-slate-200'
                      }`}
                    >
                      {active ? '✓ ' : ''}{ch}
                    </button>
                  );
                })}
              </div>
              <div className="space-y-2.5">
                {payload.channels.map((ch, idx) => (
                  <div key={ch.channel} className="p-3 rounded-xl border border-slate-200 bg-slate-50/50 space-y-2">
                    <div className="font-bold text-indigo-800">{ch.channel}</div>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                      <input type="text" value={ch.objective} onChange={e => updateChannel(idx, 'objective', e.target.value)} placeholder="Mục tiêu kênh..." className="p-1.5 bg-white border border-slate-200 rounded" />
                      <input type="text" value={ch.content_types} onChange={e => updateChannel(idx, 'content_types', e.target.value)} placeholder="Loại nội dung..." className="p-1.5 bg-white border border-slate-200 rounded" />
                      <input type="text" value={ch.frequency} onChange={e => updateChannel(idx, 'frequency', e.target.value)} placeholder="Tần suất (VD: 4 bài/tuần)" className="p-1.5 bg-white border border-slate-200 rounded" />
                      <input type="text" value={ch.message} onChange={e => updateChannel(idx, 'message', e.target.value)} placeholder="Thông điệp chính cho kênh..." className="md:col-span-2 p-1.5 bg-white border border-slate-200 rounded" />
                      <input type="text" value={ch.kpi} onChange={e => updateChannel(idx, 'kpi', e.target.value)} placeholder="KPI kênh..." className="p-1.5 bg-white border border-slate-200 rounded" />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* STEP 6: CONTENT STRATEGY (TỔNG = 100%) */}
          {step === 6 && (
            <div className="space-y-3">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div className="font-bold text-slate-900">Phân bổ tỷ lệ Content Strategy (tổng phải = 100%):</div>
                <div className="flex items-center gap-2">
                  <span className={`font-mono font-bold px-2.5 py-0.5 rounded-full ${Math.abs(mixTotalPct - 100) < 0.01 ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-700'}`}>
                    Tổng: {mixTotalPct}%
                  </span>
                  <button type="button" onClick={handleSuggestMix} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-indigo-50 text-indigo-700 border border-indigo-200 font-semibold cursor-pointer">
                    <Sparkles className="w-3.5 h-3.5" /> AI đề xuất theo mục tiêu
                  </button>
                </div>
              </div>
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                {CONTENT_MIX_FIELDS.map(f => (
                  <div key={f.key} className="p-2.5 rounded-xl border border-slate-200 bg-slate-50/40">
                    <label className="block font-semibold text-slate-700 mb-1">{f.label} (%)</label>
                    <input
                      type="number"
                      min="0"
                      max="100"
                      value={mixAlloc[f.key] ?? 0}
                      onChange={e => setPayload(prev => ({
                        ...prev,
                        content_strategy: { mix_pct: { ...prev.content_strategy.mix_pct, [f.key]: parseFloat(e.target.value) || 0 } },
                      }))}
                      className="w-full p-1.5 bg-white border border-slate-200 rounded font-mono"
                    />
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* STEP 7: CHIẾN LƯỢC SÁNG TẠO */}
          {step === 7 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Key Message (Thông điệp chính)</label>
                <input type="text" value={payload.creative.key_message} onChange={e => updateNested('creative', 'key_message', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Big Idea</label>
                <input type="text" value={payload.creative.big_idea} onChange={e => updateNested('creative', 'big_idea', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Slogan</label>
                <input type="text" value={payload.creative.slogan} onChange={e => updateNested('creative', 'slogan', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Tone of Voice</label>
                <input type="text" value={payload.creative.tone_of_voice} onChange={e => updateNested('creative', 'tone_of_voice', e.target.value)} className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Visual Direction</label>
                <input type="text" value={payload.creative.visual_direction} onChange={e => updateNested('creative', 'visual_direction', e.target.value)} placeholder="VD: Sáng sạch tối giản, cận cảnh kết cấu sản phẩm" className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Bộ Brand Rule áp dụng (Brand Auditor)</label>
                <select value={payload.creative.brand_rule_id} onChange={e => updateNested('creative', 'brand_rule_id', Number(e.target.value))} className="w-full p-2 border border-slate-200 rounded-lg bg-white">
                  {brandRules.length > 0 ? brandRules.map(r => (
                    <option key={r.id} value={r.id}>#{r.id} — {r.name || r.rule_name}</option>
                  )) : <option value={1}>#1 — Quy tắc thương hiệu mặc định</option>}
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Hashtags & CTA</label>
                <input type="text" value={payload.creative.cta} onChange={e => updateNested('creative', 'cta', e.target.value)} placeholder="VD: Khám phá ngay / #PureGlowVN" className="w-full p-2 border border-slate-200 rounded-lg" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Thêm Content Pillar</label>
                <div className="flex gap-1.5">
                  <input type="text" value={pillarInput} onChange={e => setPillarInput(e.target.value)} placeholder="Nhập trụ cột nội dung..." className="flex-1 p-2 border border-slate-200 rounded-lg" />
                  <button
                    type="button"
                    onClick={() => {
                      if (!pillarInput.trim()) return;
                      updateNested('creative', 'content_pillars', [...(payload.creative.content_pillars || []), pillarInput.trim()]);
                      setPillarInput('');
                    }}
                    className="px-3 bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white rounded-lg font-semibold cursor-pointer shadow-xs"
                  >
                    Thêm
                  </button>
                </div>
              </div>
              {(payload.creative.content_pillars || []).length > 0 && (
                <div className="md:col-span-2 flex flex-wrap gap-1.5">
                  {payload.creative.content_pillars.map((p, i) => (
                    <span key={i} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200">
                      {p}
                      <button type="button" onClick={() => updateNested('creative', 'content_pillars', payload.creative.content_pillars.filter((_, idx) => idx !== i))}><X className="w-3 h-3" /></button>
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* STEP 8: KOL/KOC & ĐỐI TÁC (ZERO HARDCODED SAMPLE DATA) */}
          {step === 8 && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <div className="font-bold text-slate-900">Danh sách KOL / KOC / Đối tác (người dùng tự nhập — không tự tạo số liệu KOL)</div>
                  <p className="text-[11px] text-slate-500">Khi xác nhận kế hoạch, các đối tác mới sẽ được đồng bộ trực tiếp vào bảng đối tác thật trong CSDL.</p>
                </div>
                <button type="button" onClick={addKolRow} className="inline-flex items-center gap-1 px-3 py-1.5 bg-indigo-600 text-white rounded-lg font-semibold cursor-pointer">
                  <Plus className="w-3.5 h-3.5" /> Thêm KOL/KOC
                </button>
              </div>
              {(payload.kol_partners || []).length === 0 ? (
                <div className="p-6 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200 text-slate-500">
                  Chưa có đối tác KOL/KOC nào. Bấm "Thêm KOL/KOC" nếu chiến dịch có sử dụng KOL/KOC.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {payload.kol_partners.map((k, idx) => (
                    <div key={k.id || idx} className="p-3 rounded-xl border border-slate-200 bg-slate-50/40 grid grid-cols-2 md:grid-cols-5 gap-2 items-center">
                      <input type="text" value={k.name} onChange={e => updateKol(idx, 'name', e.target.value)} placeholder="Tên KOL/KOC *" className="p-1.5 bg-white border border-slate-200 rounded font-semibold" />
                      <select value={k.type} onChange={e => updateKol(idx, 'type', e.target.value)} className="p-1.5 bg-white border border-slate-200 rounded">
                        <option value="KOC">KOC</option>
                        <option value="KOL">KOL</option>
                        <option value="Agency">Agency</option>
                      </select>
                      <input type="text" value={k.platform} onChange={e => updateKol(idx, 'platform', e.target.value)} placeholder="Nền tảng (TikTok...)" className="p-1.5 bg-white border border-slate-200 rounded" />
                      <input type="text" value={k.followers} onChange={e => updateKol(idx, 'followers', e.target.value)} placeholder="Follower (tự nhập)" className="p-1.5 bg-white border border-slate-200 rounded font-mono" />
                      <div className="flex items-center gap-1">
                        <input type="text" value={k.cost} onChange={e => updateKol(idx, 'cost', e.target.value)} placeholder="Chi phí (VND)" className="flex-1 p-1.5 bg-white border border-slate-200 rounded font-mono" />
                        <button type="button" onClick={() => removeKol(idx)} className="text-slate-400 hover:text-rose-600 p-1"><Trash2 className="w-3.5 h-3.5" /></button>
                      </div>
                      <input type="text" value={k.deliverable} onChange={e => updateKol(idx, 'deliverable', e.target.value)} placeholder="Nội dung bàn giao..." className="col-span-2 p-1.5 bg-white border border-slate-200 rounded" />
                      <input type="text" value={k.engagement_rate} onChange={e => updateKol(idx, 'engagement_rate', e.target.value)} placeholder="ER% (nếu có)" className="p-1.5 bg-white border border-slate-200 rounded" />
                      <input type="text" value={k.kpi} onChange={e => updateKol(idx, 'kpi', e.target.value)} placeholder="KPI cam kết..." className="col-span-2 p-1.5 bg-white border border-slate-200 rounded" />
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* STEP 9: RÀNG BUỘC TUÂN THỦ + AI CAMPAIGN PLANNING + XÁC NHẬN */}
          {step === 9 && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 p-3.5 rounded-xl bg-slate-50 border border-slate-200">
                <div className="md:col-span-2 font-bold text-slate-900 flex items-center gap-1.5">
                  <ShieldCheck className="w-4 h-4 text-emerald-600" /> Ràng buộc & Tuân thủ (nối trực tiếp Legal KB & Brand Auditor)
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Từ cấm bổ sung (ngăn cách bằng dấu phẩy)</label>
                  <input type="text" value={payload.compliance.forbidden_words} onChange={e => updateNested('compliance', 'forbidden_words', e.target.value)} placeholder="VD: trị dứt điểm, cam kết 100%, thần dược" className="w-full p-2 bg-white border border-slate-200 rounded-lg" />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Claim được phép sử dụng</label>
                  <input type="text" value={payload.compliance.allowed_claims} onChange={e => updateNested('compliance', 'allowed_claims', e.target.value)} placeholder="VD: Hỗ trợ dưỡng ẩm, dịu nhẹ cho da nhạy cảm" className="w-full p-2 bg-white border border-slate-200 rounded-lg" />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Claim cần tài liệu chứng minh</label>
                  <input type="text" value={payload.compliance.claims_needing_proof} onChange={e => updateNested('compliance', 'claims_needing_proof', e.target.value)} className="w-full p-2 bg-white border border-slate-200 rounded-lg" />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Quy định ngành / nền tảng</label>
                  <input type="text" value={payload.compliance.industry_regulations} onChange={e => updateNested('compliance', 'industry_regulations', e.target.value)} className="w-full p-2 bg-white border border-slate-200 rounded-lg" />
                </div>
              </div>

              {/* Action to run AI Campaign Planning */}
              <div className="flex flex-wrap items-center gap-2.5">
                <button
                  type="button"
                  onClick={handleGenerateAiPlan}
                  disabled={planning}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-bold shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {planning ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                  {planning ? 'Đang đánh giá khả thi & lập kế hoạch AI...' : 'AI Đề xuất Kế hoạch Chiến dịch'}
                </button>
                {aiPlan && (
                  <button
                    type="button"
                    onClick={handleConfirmPlan}
                    disabled={confirming}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold shadow-xs cursor-pointer disabled:opacity-50"
                  >
                    {confirming ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
                    Xác nhận Kế hoạch
                  </button>
                )}
                {strategyStatus === 'confirmed' && (
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      value={adStyle}
                      onChange={e => setAdStyle(e.target.value)}
                      className="px-2.5 py-2 rounded-xl border border-slate-300 bg-white text-xs font-semibold text-slate-800 focus:outline-none focus:border-indigo-500"
                      title="Chọn phong cách viết bài quảng cáo MXH"
                    >
                      <option value="auto_mix">Style: Đa dạng (Branding + Review + Trend)</option>
                      <option value="branding">Style: Branding tối giản (Katinat/Cocoon)</option>
                      <option value="seeding_review">Style: Review / Seeding người thật</option>
                      <option value="trend_pov">Style: POV / Bắt trend hài hước</option>
                      <option value="hard_sell">Style: Ads chốt đơn trực diện</option>
                      <option value="minigame">Style: Minigame / Kéo tương tác</option>
                    </select>
                    <button
                      type="button"
                      onClick={handleRunOrchestrator}
                      disabled={runningPipeline}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white font-bold shadow-[0_3px_10px_rgba(67,97,238,0.28)] cursor-pointer disabled:opacity-50"
                    >
                      {runningPipeline ? <Loader2 className="w-4 h-4 animate-spin" /> : <Rocket className="w-4 h-4" />}
                      {runningPipeline ? 'Đang chạy Orchestrator (Agent 02 ↔ 03)...' : 'Chạy Orchestrator tạo bài theo kế hoạch'}
                    </button>
                  </div>
                )}
              </div>

              {/* AI Proposed Plan Panel */}
              {aiPlan && (
                <div className="space-y-3 border border-indigo-200 rounded-2xl p-4 bg-indigo-50/30">
                  <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-900 font-medium">
                    <span className="inline-flex items-center gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5 text-[#B45309] shrink-0" />
                      <span><strong>Nhãn ƯỚC TÍNH:</strong> {aiPlan.disclaimer}</span>
                    </span>
                  </div>

                  {/* Feasibility */}
                  <div className="bg-white rounded-xl border border-slate-200 p-3 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-900">Đánh giá khả thi & Mục tiêu – Ngân sách</span>
                      <span className="px-2.5 py-0.5 rounded-full bg-indigo-100 text-indigo-800 font-mono font-bold">
                        {aiPlan.feasibility_assessment?.score}/100 — {aiPlan.feasibility_assessment?.verdict} (Ước tính)
                      </span>
                    </div>
                    {(aiPlan.feasibility_assessment?.warnings || []).map((w, i) => (
                      <div key={i} className="text-amber-700">• Cảnh báo: {w}</div>
                    ))}
                  </div>

                  {/* Editable Strategy Summary before Confirm */}
                  <div className="bg-white rounded-xl border border-slate-200 p-3 space-y-1.5">
                    <label className="block font-bold text-slate-900">Chiến lược tổng thể (Bạn có thể chỉnh sửa trước khi Xác nhận):</label>
                    <textarea
                      rows="2"
                      value={editableStrategySummary}
                      onChange={e => setEditableStrategySummary(e.target.value)}
                      className="w-full p-2 border border-slate-200 rounded-lg"
                    />
                    <div className="text-[11px] text-slate-500"><strong>Lý do đề xuất:</strong> {aiPlan.overall_strategy?.reason}</div>
                  </div>

                  {/* Phases & Pillars */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <div className="bg-white rounded-xl border border-slate-200 p-3 space-y-2">
                      <div className="font-bold text-slate-900">Giai đoạn triển khai</div>
                      {(aiPlan.phases || []).map((ph, i) => (
                        <div key={i} className="p-2.5 rounded-[7px] bg-[#F5F8F6] border border-[#DCE4DF] space-y-0.5">
                          <div className="font-bold text-[#12241F]">{ph.phase} ({ph.days} ngày)</div>
                          <div className="text-[#3B5048]">{ph.focus}</div>
                          <div className="text-[11px] text-[#14332B] font-medium">Lý do: {ph.reason}</div>
                        </div>
                      ))}
                    </div>
                    <div className="bg-white rounded-xl border border-slate-200 p-3 space-y-2">
                      <div className="font-bold text-slate-900">Content Pillars đề xuất</div>
                      {(aiPlan.content_pillars || []).map((cp, i) => (
                        <div key={i} className="p-2.5 rounded-[7px] bg-[#EAF5F0]/60 border border-[#C6E3D7] space-y-0.5">
                          <div className="font-bold text-[#12241F]">{cp.pillar}</div>
                          <div className="text-[11px] text-[#3B5048]">Lý do: {cp.reason}</div>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Compliance & Legal KB Check */}
                  {aiPlan.compliance_review && (
                    <div className={`rounded-xl border p-3 space-y-1 ${aiPlan.compliance_review.passed ? 'bg-emerald-50/60 border-emerald-200' : 'bg-rose-50 border-rose-200'}`}>
                      <div className="font-bold text-slate-900">
                        Kiểm duyệt Legal KB & Brand Auditor: {aiPlan.compliance_review.passed ? '✓ Chưa phát hiện vi phạm nghiêm trọng' : `✗ Phát hiện ${aiPlan.compliance_review.violations?.length} cảnh báo`}
                      </div>
                      {(aiPlan.compliance_review.violations || []).map((v, i) => (
                        <div key={i} className="text-rose-700">• [{v.article_code || 'RULE'}] {v.offending_text} — Gợi ý: {v.suggested_fix}</div>
                      ))}
                      {(aiPlan.compliance_review.legal_references || []).slice(0, 2).map((lr, i) => (
                        <div key={i} className="text-[11px] text-[#3B5048] flex items-start gap-1.5">
                          <ShieldCheck className="w-3.5 h-3.5 text-[#0D7A5F] shrink-0 mt-0.5" />
                          <span>Tham chiếu: <strong>{lr.article_code}</strong> — {lr.title}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-slate-200 bg-slate-50/80 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={step === 1}
              onClick={() => setStep(s => Math.max(1, s - 1))}
              className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-700 disabled:opacity-40 cursor-pointer"
            >
              ← Bước trước
            </button>
            <button
              type="button"
              onClick={handleSaveDraft}
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-indigo-200 bg-white hover:bg-indigo-50 text-indigo-700 text-xs font-semibold cursor-pointer"
            >
              {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
              Lưu nháp
            </button>
          </div>
          <div className="flex items-center gap-2">
            {step < 9 ? (
              <button
                type="button"
                onClick={() => setStep(s => Math.min(9, s + 1))}
                className="px-4 py-1.5 rounded-lg bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white text-xs font-semibold cursor-pointer shadow-xs"
              >
                Tiếp theo ({step + 1}/9) →
              </button>
            ) : (
              onNavigateToStudio && strategyStatus === 'confirmed' && (
                <button
                  type="button"
                  onClick={() => { onClose(); onNavigateToStudio(); }}
                  className="px-4 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-bold cursor-pointer"
                >
                  Mở AI Studio xem bài viết →
                </button>
              )
            )}
          </div>
        </div>
      </div>
    </div>
  );

  return typeof document !== 'undefined' ? createPortal(modalContent, document.body) : modalContent;
}
