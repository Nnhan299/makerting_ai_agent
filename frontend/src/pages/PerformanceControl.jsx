import React, { useState, useEffect } from 'react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import {
  submitPerformanceApi,
  fetchPartnersApi,
  createPartnerApi,
  fetchAnalyticsDashboard,
  fetchAiPerformanceInsights,
  importPerformanceCsv,
  getAnalyticsCsvTemplateUrl,
  fetchPublishedMetrics,
  syncPostMetrics,
} from '../api';
import {
  TrendingUp,
  Plus,
  Star,
  X,
  Save,
  Eye,
  Users,
  DollarSign,
  Activity,
  MousePointerClick,
  Trash2,
  AlertCircle,
  AlertTriangle,
  Upload,
  Download,
  RefreshCw,
  Sparkles,
  BarChart3,
  Award,
  Filter,
  Database,
  CheckCircle2,
  Loader2,
} from 'lucide-react';

// ── Interactive Recharts Trend Chart (Revenue vs Spend + Period Comparison) ──
function SimpleTrendChart({ series = [], periodComparison = null }) {
  if (!series || series.length === 0) {
    return (
      <div className="h-52 flex items-center justify-center text-xs text-slate-400 bg-slate-50/70 rounded-xl border border-dashed border-slate-200">
        Chưa có dữ liệu chuỗi thời gian thực để vẽ biểu đồ.
      </div>
    );
  }
  const chartData = series.map(pt => ({
    date: String(pt.date || '').slice(5),
    fullDate: pt.date,
    revenue: Number(pt.revenue || 0),
    spend: Number(pt.spend || 0),
    conversions: Number(pt.conversions || 0),
  }));

  const formatVndShort = (v) => {
    const n = Number(v || 0);
    if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
    if (n >= 1_000) return `${(n / 1_000).toFixed(0)}K`;
    return `${n}`;
  };

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
        <span>Xu hướng Chi phí (Spend) &amp; Doanh thu (Revenue) theo ngày ({series.length} ngày)</span>
        {periodComparison?.available && (
          <span className="px-2 py-0.5 rounded-full bg-indigo-50 border border-indigo-200 text-indigo-800 font-mono text-[10px]">
            Tăng trưởng kỳ: Rev {periodComparison.revenue_delta_pct != null ? `${periodComparison.revenue_delta_pct > 0 ? '+' : ''}${periodComparison.revenue_delta_pct}%` : 'N/A'}
            {' • '}Spend {periodComparison.spend_delta_pct != null ? `${periodComparison.spend_delta_pct > 0 ? '+' : ''}${periodComparison.spend_delta_pct}%` : 'N/A'}
          </span>
        )}
      </div>
      <div className="h-56 w-full bg-slate-50/60 rounded-xl border border-slate-200/80 p-2">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="revGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#0d7a5f" stopOpacity={0.32} />
                <stop offset="95%" stopColor="#0d7a5f" stopOpacity={0.03} />
              </linearGradient>
              <linearGradient id="spendGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#d94826" stopOpacity={0.28} />
                <stop offset="95%" stopColor="#d94826" stopOpacity={0.03} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#64748b' }} />
            <YAxis tickFormatter={formatVndShort} tick={{ fontSize: 10, fill: '#64748b' }} width={48} />
            <Tooltip
              formatter={(value, name) => [`${Number(value || 0).toLocaleString('vi-VN')} đ`, name]}
              labelFormatter={(lbl, payload) => payload?.[0]?.payload?.fullDate || lbl}
              contentStyle={{ fontSize: '11px', borderRadius: '10px', borderColor: '#cbd5e1' }}
            />
            <Legend wrapperStyle={{ fontSize: '11px' }} />
            <Area type="monotone" dataKey="revenue" name="Doanh thu" stroke="#0d7a5f" strokeWidth={2.2} fill="url(#revGrad)" />
            <Area type="monotone" dataKey="spend" name="Chi phí" stroke="#d94826" strokeWidth={2.2} fill="url(#spendGrad)" />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function PlatformBarChart({ platforms = [] }) {
  if (!platforms || platforms.length === 0) return null;
  const data = platforms.slice(0, 6).map(p => ({
    name: p.key,
    revenue: Number(p.revenue || 0),
    spend: Number(p.spend || 0),
  }));
  return (
    <div className="h-44 w-full px-3 pt-2 pb-1 border-b border-slate-100">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 6, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
          <XAxis dataKey="name" tick={{ fontSize: 10, fill: '#475569' }} />
          <YAxis
            tickFormatter={(v) => (v >= 1_000_000 ? `${(v / 1_000_000).toFixed(1)}M` : v >= 1_000 ? `${(v / 1_000).toFixed(0)}K` : `${v}`)}
            tick={{ fontSize: 10, fill: '#64748b' }}
            width={46}
          />
          <Tooltip
            formatter={(val, name) => [`${Number(val || 0).toLocaleString('vi-VN')} đ`, name]}
            contentStyle={{ fontSize: '11px', borderRadius: '10px', borderColor: '#cbd5e1' }}
          />
          <Bar dataKey="spend" name="Chi phí" fill="#d94826" radius={[4, 4, 0, 0]} />
          <Bar dataKey="revenue" name="Doanh thu" fill="#0d7a5f" radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// ── KPI Dashboard Tab (100% Real DB Data, Zero Static Numbers) ───────────────
function KpiDashboardTab({ campaigns = [], posts = [] }) {
  const [filters, setFilters] = useState({
    date_from: '',
    date_to: '',
    campaign_id: 'all',
    brand: 'all',
    product: 'all',
    platform: 'all',
    content_type: 'all',
    post_status: 'all',
  });
  const [dashboard, setDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [insights, setInsights] = useState(null);
  const [loadingInsights, setLoadingInsights] = useState(false);

  const [publishedRows, setPublishedRows] = useState([]);
  const [syncingPostId, setSyncingPostId] = useState(null);
  const [selectedSyncPostId, setSelectedSyncPostId] = useState('');
  const [showSimulatedSection, setShowSimulatedSection] = useState(false);

  const [csvFile, setCsvFile] = useState(null);
  const [csvCampaignId, setCsvCampaignId] = useState('');
  const [importingCsv, setImportingCsv] = useState(false);
  const [csvNotice, setCsvNotice] = useState(null);

  const loadAll = async (customFilters = filters) => {
    setLoading(true);
    const [dashData, pubData] = await Promise.all([
      fetchAnalyticsDashboard(customFilters),
      fetchPublishedMetrics(),
    ]);
    if (dashData) setDashboard(dashData);
    if (Array.isArray(pubData)) setPublishedRows(pubData);
    setLoading(false);
  };

  useEffect(() => {
    loadAll(filters);
  }, []);

  const applyFilter = (key, val) => {
    const next = { ...filters, [key]: val };
    setFilters(next);
    loadAll(next);
  };

  const resetFilters = () => {
    const clean = {
      date_from: '',
      date_to: '',
      campaign_id: 'all',
      brand: 'all',
      product: 'all',
      platform: 'all',
      content_type: 'all',
      post_status: 'all',
    };
    setFilters(clean);
    loadAll(clean);
  };

  const handleRunAiInsights = async () => {
    setLoadingInsights(true);
    const res = await fetchAiPerformanceInsights(filters);
    if (res && !res.error) setInsights(res);
    setLoadingInsights(false);
  };

  const handleImportCsv = async (e) => {
    e.preventDefault();
    if (!csvFile) return;
    setImportingCsv(true);
    setCsvNotice(null);
    const res = await importPerformanceCsv(csvFile, csvCampaignId || null, 'csv_import');
    setImportingCsv(false);
    if (res?.error) {
      setCsvNotice({ type: 'error', text: res.detail || 'Import CSV thất bại.' });
      return;
    }
    setCsvFile(null);
    setCsvNotice({ type: 'success', text: res.message || `Đã nạp ${res.inserted_rows} dòng số liệu thật.` });
    await loadAll(filters);
  };

  const handleSyncSelectedPost = async () => {
    const pid = selectedSyncPostId || posts[0]?.id;
    if (!pid) return;
    setSyncingPostId(pid);
    await syncPostMetrics(pid);
    setSyncingPostId(null);
    await loadAll(filters);
  };

  const kpis = dashboard?.kpis || {};
  const opts = dashboard?.filter_options || {};
  const isEmpty = !dashboard || dashboard.is_empty || (!dashboard.has_real_metrics && dashboard.real_rows_count === 0 && kpis.total_campaigns?.value == null);

  const kpiCardOrder = [
    { key: 'total_campaigns', icon: <BarChart3 className="w-4 h-4 text-slate-500" /> },
    { key: 'active_campaigns', icon: <Activity className="w-4 h-4 text-emerald-500" /> },
    { key: 'total_posts', icon: <Database className="w-4 h-4 text-slate-500" /> },
    { key: 'published_posts', icon: <CheckCircle2 className="w-4 h-4 text-indigo-500" /> },
    { key: 'reach', icon: <Eye className="w-4 h-4 text-indigo-500" /> },
    { key: 'impressions', icon: <Eye className="w-4 h-4 text-sky-500" /> },
    { key: 'engagement', icon: <Activity className="w-4 h-4 text-emerald-500" /> },
    { key: 'engagement_rate', icon: <TrendingUp className="w-4 h-4 text-emerald-600" /> },
    { key: 'clicks', icon: <MousePointerClick className="w-4 h-4 text-indigo-600" /> },
    { key: 'ctr', icon: <MousePointerClick className="w-4 h-4 text-purple-600" /> },
    { key: 'leads', icon: <Users className="w-4 h-4 text-cyan-600" /> },
    { key: 'conversions', icon: <Award className="w-4 h-4 text-emerald-600" /> },
    { key: 'conversion_rate', icon: <TrendingUp className="w-4 h-4 text-teal-600" /> },
    { key: 'spend', icon: <DollarSign className="w-4 h-4 text-amber-500" /> },
    { key: 'revenue', icon: <DollarSign className="w-4 h-4 text-emerald-600" /> },
    { key: 'cpa', icon: <DollarSign className="w-4 h-4 text-rose-500" /> },
    { key: 'roas', icon: <TrendingUp className="w-4 h-4 text-purple-600" /> },
  ];

  const comparisons = dashboard?.comparisons || {};
  const bw = dashboard?.best_worst_posts || {};
  const simSummary = dashboard?.simulated_summary || { rows_count: 0, rows: [] };
  const realPublishedRows = publishedRows.filter(r => !r.is_simulated && r.mode !== 'simulated');
  const simPublishedRows = publishedRows.filter(r => r.is_simulated || r.mode === 'simulated');

  return (
    <div className="space-y-5">
      {/* 7-FILTER BAR */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-2xs space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2 text-xs font-bold text-slate-800">
            <Filter className="w-4 h-4 text-indigo-600" />
            <span>Bộ lọc phân tích đa chiều (7 tiêu chí)</span>
            {dashboard && (
              <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-mono text-[10px]">
                Dữ liệu thật: {dashboard.real_rows_count || 0} bản ghi
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={resetFilters}
              className="px-2.5 py-1 rounded-lg border border-slate-200 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
            >
              Đặt lại bộ lọc
            </button>
            <button
              type="button"
              onClick={() => loadAll(filters)}
              disabled={loading}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white text-[11px] font-semibold cursor-pointer shadow-xs"
            >
              <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} /> Làm mới
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 2xl:grid-cols-8 gap-2.5 text-xs">
          <input
            type="date"
            aria-label="Từ ngày"
            value={filters.date_from}
            onChange={e => applyFilter('date_from', e.target.value)}
            className="p-1.5 border border-slate-200 rounded-lg bg-white"
            title="Từ ngày"
          />
          <input
            type="date"
            aria-label="Đến ngày"
            value={filters.date_to}
            onChange={e => applyFilter('date_to', e.target.value)}
            className="p-1.5 border border-slate-200 rounded-lg bg-white"
            title="Đến ngày"
          />
          <select value={filters.campaign_id} onChange={e => applyFilter('campaign_id', e.target.value)} className="p-1.5 border border-slate-200 rounded-lg bg-white">
            <option value="all">Tất cả chiến dịch</option>
            {(opts.campaigns || campaigns).map(c => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
          <select value={filters.brand} onChange={e => applyFilter('brand', e.target.value)} className="p-1.5 border border-slate-200 rounded-lg bg-white">
            <option value="all">Tất cả thương hiệu</option>
            {(opts.brands || []).map(b => <option key={b} value={b}>{b}</option>)}
          </select>
          <select value={filters.product} onChange={e => applyFilter('product', e.target.value)} className="p-1.5 border border-slate-200 rounded-lg bg-white">
            <option value="all">Tất cả sản phẩm</option>
            {(opts.products || []).map(p => <option key={p} value={p}>{p}</option>)}
          </select>
          <select value={filters.platform} onChange={e => applyFilter('platform', e.target.value)} className="p-1.5 border border-slate-200 rounded-lg bg-white">
            <option value="all">Tất cả nền tảng</option>
            {(opts.platforms || ['Facebook', 'TikTok', 'Instagram', 'YouTube']).map(pl => <option key={pl} value={pl}>{pl}</option>)}
          </select>
          <select value={filters.content_type} onChange={e => applyFilter('content_type', e.target.value)} className="p-1.5 border border-slate-200 rounded-lg bg-white">
            <option value="all">Loại nội dung</option>
            {(opts.content_types || []).map(ct => <option key={ct} value={ct}>{ct}</option>)}
          </select>
          <select value={filters.post_status} onChange={e => applyFilter('post_status', e.target.value)} className="p-1.5 border border-slate-200 rounded-lg bg-white">
            <option value="all">Trạng thái bài</option>
            {(opts.post_statuses || ['Pending', 'Approved', 'Published', 'Rejected']).map(st => <option key={st} value={st}>{st}</option>)}
          </select>
        </div>
      </div>

      {/* EMPTY DB STATE: ZERO NUMBERS SHOWN WHEN DB EMPTY */}
      {isEmpty ? (
        <div className="bg-white rounded-2xl border border-dashed border-slate-300 p-10 text-center space-y-3">
          <Database className="w-10 h-10 text-slate-300 mx-auto" />
          <h3 className="text-sm font-bold text-slate-800">Chưa có dữ liệu</h3>
          <p className="text-xs text-slate-500 max-w-lg mx-auto">
            Cơ sở dữ liệu hiện chưa có số liệu chiến dịch hoặc hiệu suất thật nào. Để tránh hiển thị số liệu ảo, toàn bộ bảng điều khiển giữ trạng thái <strong>"Chưa có dữ liệu"</strong> cho đến khi bạn nhập số liệu thật hoặc nạp file CSV có cấu trúc.
          </p>
        </div>
      ) : (
        /* TWO-TIER KPI SWATCH HIERARCHY: 5 Hero Financial/Efficiency Tiles + 12 Balanced Secondary Tiles */
        (() => {
          const heroSpec = [
            { key: 'revenue', span: 'xl:col-span-3', dark: true, band: '#0D7A5F', code: 'FIN-01' },
            { key: 'spend', span: 'xl:col-span-3', dark: false, band: '#D94826', code: 'FIN-02' },
            { key: 'roas', span: 'xl:col-span-2', dark: false, band: '#14332B', code: 'EFF-01' },
            { key: 'ctr', span: 'xl:col-span-2', dark: false, band: '#1D4ED8', code: 'EFF-02' },
            { key: 'cpa', span: 'xl:col-span-2', dark: false, band: '#D99B26', code: 'EFF-03' },
          ];
          const heroKeys = new Set(heroSpec.map(h => h.key));
          const secondaryCards = kpiCardOrder.filter(item => !heroKeys.has(item.key));
          const secColors = ['#14332B', '#0D7A5F', '#D94826', '#D99B26', '#1D4ED8', '#1D644F'];

          return (
            <div className="space-y-3.5">
              {/* Tier 1: Display-scale financial & efficiency KPI swatch band */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-12 gap-3.5">
                {heroSpec.map(h => {
                  const meta = kpiCardOrder.find(x => x.key === h.key);
                  const k = kpis[h.key] || { label: h.key, available: false, formatted: 'Chưa có dữ liệu' };
                  const valStr = String(k.formatted || '');
                  const heroSize = valStr.length >= 14
                    ? 'text-[22px] 2xl:text-[26px]'
                    : valStr.length >= 10
                      ? 'text-[25px] 2xl:text-[29px]'
                      : 'text-[32px]';
                  return (
                    <div
                      key={h.key}
                      title={k.reason || k.basis || ''}
                      className={`${h.span} rounded-[12px] overflow-hidden border flex flex-col justify-between min-w-0 ${
                        h.dark
                          ? 'bg-gradient-to-br from-[#DBEAFE] via-[#E0E7FF] to-[#D1FAE5] border-[#BFDBFE] text-[#0F172A] shadow-[0_10px_24px_-8px_rgba(59,130,246,0.22),inset_0_1px_0_rgba(255,255,255,0.9)]'
                          : 'bg-gradient-to-b from-[#FDFEFF] to-[#F4F8FF] border-[#D6E0F2] text-[#1E293B] shadow-[0_4px_14px_-4px_rgba(59,130,246,0.09),inset_0_1px_0_rgba(255,255,255,0.9)]'
                      }`}
                    >
                      <div className="h-[4.5px] w-full" style={{ backgroundColor: h.band }} aria-hidden="true" />
                      <div className="p-4 flex flex-col justify-between flex-1 gap-3 min-w-0">
                        <div className="flex items-center justify-between gap-2">
                          <span className={`text-[10.5px] font-mono font-bold uppercase tracking-[0.04em] truncate ${h.dark ? 'text-[#3730A3]' : 'text-[#4D645C]'}`}>
                            {k.label}
                          </span>
                          <span className={`text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded-[4px] shrink-0 ${
                            h.dark ? 'bg-white/80 text-[#047857] border border-[#A7F3D0]' : 'bg-[#EEF2FF] text-[#3730A3]'
                          }`}>
                            {h.code}
                          </span>
                        </div>
                        {k.available ? (
                          <div className={`swatch-kpi-value ${heroSize} leading-none whitespace-nowrap truncate ${h.dark ? 'text-[#0F172A]' : h.key === 'roas' ? 'text-[#0D7A5F]' : 'text-[#12241F]'}`} title={valStr}>
                            {valStr}
                          </div>
                        ) : (
                          <div className={`text-xs font-semibold italic py-2 ${h.dark ? 'text-[#475569]' : 'text-[#4D645C]'}`}>
                            Chưa có dữ liệu
                          </div>
                        )}
                        <div className={`text-[10.5px] font-mono pt-2 border-t border-dashed flex items-center justify-between gap-2 ${
                          h.dark ? 'border-[#CBD5E1] text-[#334155]' : 'border-[#D3DCD7] text-[#4D645C]'
                        }`}>
                          <span className="truncate">{k.available ? (k.basis || 'Dữ liệu DB thật') : (k.reason || 'Thiếu đầu vào')}</span>
                          {!h.dark && <span className="shrink-0">{meta?.icon}</span>}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Tier 2: Balanced 12-metric operational spec grid (2 exact rows of 6 on xl) */}
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6 gap-2.5">
                {secondaryCards.map(({ key, icon }, idx) => {
                  const k = kpis[key] || { label: key, available: false, formatted: 'Chưa có dữ liệu' };
                  const valStr = String(k.formatted || '');
                  const subSize = valStr.length >= 10 ? 'text-[15.5px]' : 'text-[19px]';
                  return (
                    <div key={key} className="swatch-sheet swatch-sheet-hover flex flex-col justify-between min-w-0" title={k.reason || k.basis || ''}>
                      <div className="h-[3px] w-full" style={{ backgroundColor: secColors[idx % secColors.length] }} aria-hidden="true" />
                      <div className="p-3 flex flex-col justify-between flex-1 min-w-0">
                        <div className="flex items-center justify-between gap-1 mb-1.5">
                          <span className="text-[10px] font-mono font-bold text-[#4D645C] uppercase truncate">{k.label}</span>
                          <span className="shrink-0 opacity-85">{icon}</span>
                        </div>
                        {k.available ? (
                          <div className={`swatch-kpi-value ${subSize} text-[#12241F] leading-tight whitespace-nowrap truncate`} title={valStr}>
                            {valStr}
                          </div>
                        ) : (
                          <div className="text-[11px] font-semibold text-[#4D645C] italic py-1">Chưa có dữ liệu</div>
                        )}
                        <div className="text-[9.5px] font-mono text-[#4D645C] mt-1.5 pt-1 border-t border-dashed border-[#DCE4DF] truncate">
                          {k.available ? (k.basis || 'Dữ liệu DB thật') : (k.reason || 'Thiếu đầu vào')}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })()
      )}

      {/* CSV IMPORT + TEMPLATE + SOURCE ATTRIBUTION */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-2xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-bold text-slate-900 flex items-center gap-1.5">
              <Upload className="w-4 h-4 text-indigo-600" /> Nhập dữ liệu Chi phí / Doanh thu từ CSV có cấu trúc
            </h3>
            <p className="text-[11px] text-slate-500">
              Mọi chi phí/doanh thu phải đến từ nhập tay hoặc file CSV có cấu trúc và được gắn nhãn nguồn (`csv_import` / `manual_input`).
            </p>
          </div>
          <a
            href={getAnalyticsCsvTemplateUrl()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-semibold text-slate-700"
          >
            <Download className="w-3.5 h-3.5 text-indigo-600" /> Tải file CSV mẫu
          </a>
        </div>

        <form onSubmit={handleImportCsv} className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={csvCampaignId}
            onChange={e => setCsvCampaignId(e.target.value)}
            className="p-2 border border-slate-200 rounded-lg bg-white"
          >
            <option value="">-- Chiến dịch mặc định (nếu CSV không ghi campaign_id) --</option>
            {campaigns.map(c => <option key={c.id} value={c.id}>#{c.id} — {c.name}</option>)}
          </select>
          <input
            type="file"
            accept=".csv"
            onChange={e => setCsvFile(e.target.files?.[0] || null)}
            className="text-xs file:mr-2 file:py-1.5 file:px-3 file:rounded-lg file:border file:border-indigo-200 file:bg-indigo-50 file:text-indigo-700 file:font-semibold"
          />
          <button
            type="submit"
            disabled={!csvFile || importingCsv}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-semibold cursor-pointer"
          >
            {importingCsv ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
            Nạp CSV vào DB
          </button>
        </form>

        {csvNotice && (
          <div className={`px-3 py-2 rounded-lg text-xs font-semibold border ${csvNotice.type === 'error' ? 'bg-rose-50 text-rose-700 border-rose-200' : 'bg-emerald-50 text-emerald-700 border-emerald-200'
            }`}>
            {csvNotice.text}
          </div>
        )}

        {(dashboard?.source_breakdown || []).length > 0 && (
          <div className="flex flex-wrap gap-2 pt-1 text-[11px]">
            <span className="font-bold text-slate-500">Nguồn dữ liệu đang tổng hợp:</span>
            {dashboard.source_breakdown.map(sb => (
              <span key={sb.source} className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 font-mono">
                {sb.source}: {sb.rows} dòng • Spend {Number(sb.spend || 0).toLocaleString('vi-VN')} đ • Rev {Number(sb.revenue || 0).toLocaleString('vi-VN')} đ
              </span>
            ))}
          </div>
        )}
      </div>

      {/* ANALYTICS CHARTS, ANOMALIES & COMPARISONS */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-4 shadow-2xs space-y-3">
          <h3 className="text-xs font-bold text-slate-900">Biểu đồ xu hướng Hiệu suất theo thời gian (Recharts)</h3>
          <SimpleTrendChart series={dashboard?.trend_series || []} periodComparison={dashboard?.period_comparison} />
        </div>

        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 shadow-2xs space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold text-slate-900 flex items-center gap-1.5">
              <AlertTriangle className="w-4 h-4 text-amber-500" /> Phát hiện Bất thường (Anomalies)
            </h3>
            <span className="text-[10px] font-mono text-slate-400">Ngưỡng kiểm chứng thống kê</span>
          </div>
          {(dashboard?.anomalies || []).length === 0 ? (
            <div className="p-4 rounded-xl bg-slate-50 border border-dashed border-slate-200 text-xs text-slate-500">
              {(dashboard?.real_rows_count || 0) < 3
                ? 'Chưa đủ chuỗi dữ liệu (cần >= 3 mốc dữ liệu thật) để phát hiện bất thường.'
                : 'Chưa ghi nhận bất thường đột biến chi phí hoặc kênh kém bất thường trên tập đang lọc.'}
            </div>
          ) : (
            <div className="space-y-2">
              {dashboard.anomalies.map((a, idx) => (
                <div key={idx} className={`p-3 rounded-xl border text-xs ${a.severity === 'critical' ? 'bg-rose-50 border-rose-200 text-rose-800' : 'bg-amber-50 border-amber-200 text-amber-900'
                  }`}>
                  {a.message}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* PLATFORM COMPARISON & BUDGET EFFICIENCY */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-white rounded-xl border border-slate-200 shadow-2xs overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
            <span className="text-xs font-bold text-slate-900">So sánh hiệu suất theo Nền tảng</span>
            <span className="text-[10px] font-mono text-slate-400">{(comparisons.by_platform || []).length} kênh</span>
          </div>
          <PlatformBarChart platforms={comparisons.by_platform || []} />
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-[10px] font-mono text-slate-500 uppercase">
                <tr>
                  <th className="px-3 py-2 text-left">Nền tảng</th>
                  <th className="px-3 py-2 text-right">Clicks</th>
                  <th className="px-3 py-2 text-right">Conv.</th>
                  <th className="px-3 py-2 text-right">Spend</th>
                  <th className="px-3 py-2 text-right">Revenue</th>
                  <th className="px-3 py-2 text-right">ROAS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(comparisons.by_platform || []).length === 0 ? (
                  <tr><td colSpan="6" className="py-6 text-center text-slate-400">Chưa có dữ liệu</td></tr>
                ) : comparisons.by_platform.map(row => (
                  <tr key={row.key}>
                    <td className="px-3 py-2 font-semibold text-slate-800">{row.key} <span className="text-[10px] text-slate-400">(n={row.rows})</span></td>
                    <td className="px-3 py-2 text-right font-mono">{row.clicks.toLocaleString('vi-VN')}</td>
                    <td className="px-3 py-2 text-right font-mono">{row.conversions.toLocaleString('vi-VN')}</td>
                    <td className="px-3 py-2 text-right font-mono">{row.spend.toLocaleString('vi-VN')}</td>
                    <td className="px-3 py-2 text-right font-mono font-bold text-emerald-700">{row.revenue.toLocaleString('vi-VN')}</td>
                    <td className="px-3 py-2 text-right font-mono font-bold">{row.roas != null ? `${row.roas}x` : 'Chưa có dữ liệu'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 shadow-2xs overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
            <span className="text-xs font-bold text-slate-900">Hiệu quả Ngân sách theo Chiến dịch</span>
            <span className="text-[10px] font-mono text-slate-400">{(dashboard?.budget_efficiency || []).length} chiến dịch</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-[10px] font-mono text-slate-500 uppercase">
                <tr>
                  <th className="px-3 py-2 text-left">Chiến dịch</th>
                  <th className="px-3 py-2 text-right">Ngân sách KH</th>
                  <th className="px-3 py-2 text-right">Chi phí thực</th>
                  <th className="px-3 py-2 text-right">Doanh thu thực</th>
                  <th className="px-3 py-2 text-right">ROAS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(dashboard?.budget_efficiency || []).length === 0 ? (
                  <tr><td colSpan="5" className="py-6 text-center text-slate-400">Chưa có dữ liệu</td></tr>
                ) : dashboard.budget_efficiency.slice(0, 6).map(b => (
                  <tr key={b.campaign_id}>
                    <td className="px-3 py-2 font-semibold text-slate-800 max-w-[160px] truncate">{b.campaign_name}</td>
                    <td className="px-3 py-2 text-right font-mono text-slate-600">{b.planned_budget_raw || 'Chưa có'}</td>
                    <td className="px-3 py-2 text-right font-mono">{b.actual_spend != null ? b.actual_spend.toLocaleString('vi-VN') : 'Chưa có dữ liệu'}</td>
                    <td className="px-3 py-2 text-right font-mono text-emerald-700">{b.actual_revenue != null ? b.actual_revenue.toLocaleString('vi-VN') : 'Chưa có dữ liệu'}</td>
                    <td className="px-3 py-2 text-right font-mono font-bold">{b.roas != null ? `${b.roas}x` : 'Chưa có dữ liệu'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* BEST & WORST POSTS */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-2xs space-y-3">
        <h3 className="text-xs font-bold text-slate-900">So sánh Bài viết Tốt nhất / Kém nhất (theo số liệu thật)</h3>
        {!bw.sufficient_data ? (
          <div className="text-xs text-slate-500 bg-slate-50 rounded-xl p-3 border border-dashed border-slate-200">
            {bw.note || 'Chưa đủ dữ liệu bài viết thật (cần tối thiểu 2 bài có số liệu thực) để xếp hạng.'}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div className="space-y-2">
              <div className="font-bold text-emerald-700">Top Bài Hiệu Suất Cao</div>
              {(bw.best || []).map(p => (
                <div key={p.post_id} className="p-2.5 rounded-lg bg-emerald-50/60 border border-emerald-200 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-900 truncate">#{p.post_id} — {p.title}</div>
                    <div className="text-[11px] text-slate-500">{p.channel} • Eng {p.engagements} • Conv {p.conversions}</div>
                  </div>
                  <span className="font-mono font-bold text-emerald-700 shrink-0">{Number(p.revenue || 0).toLocaleString('vi-VN')} đ</span>
                </div>
              ))}
            </div>
            <div className="space-y-2">
              <div className="font-bold text-amber-700">Bài Cần Cải Thiện</div>
              {(bw.worst || []).map(p => (
                <div key={p.post_id} className="p-2.5 rounded-lg bg-amber-50/60 border border-amber-200 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-900 truncate">#{p.post_id} — {p.title}</div>
                    <div className="text-[11px] text-slate-500">{p.channel} • Eng {p.engagements} • Conv {p.conversions}</div>
                  </div>
                  <span className="font-mono font-bold text-amber-800 shrink-0">{Number(p.revenue || 0).toLocaleString('vi-VN')} đ</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* AI PERFORMANCE INSIGHTS (STRICTLY GROUNDED WITH SAMPLE SIZE) */}
      <div className="swatch-sheet">
        <div className="h-[3.5px] bg-gradient-to-r from-[#5B7CFA] via-[#A78BFA] to-[#34D399]" aria-hidden="true" />
        <div className="p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-xs font-bold text-[#12241F] flex items-center gap-1.5">
                <Sparkles className="w-4 h-4 text-[#C43E1F]" /> AI Performance Insights (Bắt buộc nêu căn cứ số liệu &amp; cỡ mẫu)
              </h3>
              <p className="text-[11px] text-[#4D645C]">Không đủ dữ liệu thật thì từ chối kết luận; không dùng số liệu mô phỏng để phân tích.</p>
            </div>
            <button
              type="button"
              onClick={handleRunAiInsights}
              disabled={loadingInsights}
              className="swatch-btn-forest inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs cursor-pointer"
            >
            {loadingInsights ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
            Phân tích AI Insights
          </button>
        </div>

        {insights && (
          <div className="space-y-2.5">
            <div className={`p-3 rounded-xl border text-xs font-semibold ${insights.sufficient_data ? 'bg-emerald-50/70 border-emerald-200 text-emerald-900' : 'bg-amber-50 border-amber-200 text-amber-900'
              }`}>
              {insights.message}
            </div>
            {(insights.insights || []).map((ins, idx) => (
              <div key={idx} className="p-3 rounded-xl border border-slate-200 bg-slate-50/60 space-y-1 text-xs">
                <div className="font-bold text-slate-900">{ins.title}</div>
                <div className="text-slate-700">{ins.conclusion}</div>
                <div className="flex flex-wrap gap-2 text-[11px] pt-1">
                  <span className="px-2 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-800 font-mono">
                    Căn cứ: {ins.metric_basis}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-mono">
                    Cỡ mẫu: {ins.sample_size}
                  </span>
                </div>
                {ins.recommendation && (
                  <div className="text-[11px] text-slate-600 pt-0.5"><strong>Đề xuất:</strong> {ins.recommendation}</div>
                )}
              </div>
            ))}
          </div>
        )}
        </div>
      </div>

      {/* PUBLISHED POSTS METRICS SYNC + ISOLATED SIMULATED DATA */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-2xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-bold text-slate-900">Đồng bộ Tương tác Bài đã Xuất bản (`published_posts_metrics`)</h3>
            <p className="text-[11px] text-slate-500">
              Dữ liệu thật từ Platform API: <strong>{realPublishedRows.length}</strong> dòng • Dữ liệu Mô phỏng (`mode: "simulated"`): <strong>{simSummary.rows_count}</strong> dòng (bị loại hoàn toàn khỏi KPI tổng).
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <select
              value={selectedSyncPostId}
              onChange={e => setSelectedSyncPostId(e.target.value)}
              className="p-1.5 border border-slate-200 rounded-lg bg-white max-w-[200px]"
            >
              <option value="">-- Chọn bài để đồng bộ --</option>
              {posts.slice(0, 30).map(p => <option key={p.id} value={p.id}>#{p.id} — {(p.title || '').slice(0, 32)}</option>)}
            </select>
            <button
              type="button"
              onClick={handleSyncSelectedPost}
              disabled={!posts.length || syncingPostId !== null}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white font-semibold disabled:opacity-40 cursor-pointer shadow-xs"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${syncingPostId ? 'animate-spin' : ''}`} />
              Đồng bộ bài viết
            </button>
          </div>
        </div>

        {realPublishedRows.length === 0 ? (
          <div className="text-xs text-slate-500 bg-slate-50 p-3 rounded-lg border border-dashed border-slate-200">
            Chưa có bản ghi tương tác Platform API thật (`mode: "live"`). Các kết quả đồng bộ thử nghiệm khi chưa gắn Token được giữ riêng ở mục Mô phỏng bên dưới.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 text-[10px] font-mono text-slate-500 uppercase">
                <tr>
                  <th className="px-3 py-2 text-left">Bài viết</th>
                  <th className="px-3 py-2 text-left">Nền tảng</th>
                  <th className="px-3 py-2 text-right">Likes</th>
                  <th className="px-3 py-2 text-right">Comments</th>
                  <th className="px-3 py-2 text-right">Shares</th>
                  <th className="px-3 py-2 text-right">Views</th>
                  <th className="px-3 py-2 text-left">Chế độ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {realPublishedRows.map(r => (
                  <tr key={r.id}>
                    <td className="px-3 py-2 font-semibold">#{r.post_id} — {r.title || '—'}</td>
                    <td className="px-3 py-2">{r.platform}</td>
                    <td className="px-3 py-2 text-right font-mono">{r.likes}</td>
                    <td className="px-3 py-2 text-right font-mono">{r.comments}</td>
                    <td className="px-3 py-2 text-right font-mono">{r.shares}</td>
                    <td className="px-3 py-2 text-right font-mono">{r.views}</td>
                    <td className="px-3 py-2"><span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-bold">Live API</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {simPublishedRows.length > 0 && (
          <div className="pt-2 border-t border-slate-100">
            <button
              type="button"
              onClick={() => setShowSimulatedSection(s => !s)}
              className="text-[11px] font-semibold text-amber-700 hover:underline cursor-pointer"
            >
              {showSimulatedSection ? '▼ Ẩn' : '▶ Xem'} {simPublishedRows.length} bản ghi MÔ PHỎNG (đã loại khỏi tổng hợp KPI thật)
            </button>
            {showSimulatedSection && (
              <div className="mt-2 p-3 rounded-xl bg-amber-50/70 border border-amber-200 space-y-2">
                <div className="text-[11px] text-amber-900 font-semibold flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 text-[#B45309] shrink-0" />
                  <span>{simSummary.note}</span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px]">
                    <thead className="text-amber-800 uppercase font-mono">
                      <tr>
                        <th className="px-2 py-1 text-left">Nhãn</th>
                        <th className="px-2 py-1 text-left">Post #</th>
                        <th className="px-2 py-1 text-left">Nền tảng</th>
                        <th className="px-2 py-1 text-right">Likes</th>
                        <th className="px-2 py-1 text-right">Views</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-amber-200/60">
                      {simPublishedRows.slice(0, 10).map(sr => (
                        <tr key={sr.id}>
                          <td className="px-2 py-1"><span className="px-1.5 py-0.5 rounded bg-amber-200 text-amber-900 font-bold text-[10px]">Mô phỏng</span></td>
                          <td className="px-2 py-1 font-mono">#{sr.post_id}</td>
                          <td className="px-2 py-1">{sr.platform}</td>
                          <td className="px-2 py-1 text-right font-mono">{sr.likes}</td>
                          <td className="px-2 py-1 text-right font-mono">{sr.views}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Nhập Số Liệu Tab (Preserves E2E test_07 selectors 0..6 + Adds Impressions & Leads) ──
function MetricsInputTab({ campaigns = [] }) {
  const [form, setForm] = useState({
    campaign_id: campaigns[0]?.id || 1,
    channel: 'TikTok',
    date: new Date().toISOString().slice(0, 10),
    type: 'Organic',
    content_type: 'video_short',
    views: '', reach: '', engagements: '', clicks: '',
    orders: '', gmv: '', ad_spend: '',
    impressions: '', leads: '',
  });
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (campaigns.length > 0 && !campaigns.some(c => String(c.id) === String(form.campaign_id))) {
      setForm(prev => ({ ...prev, campaign_id: campaigns[0].id }));
    }
  }, [campaigns]);

  const handleSave = async () => {
    setSaving(true);
    try {
      await submitPerformanceApi(form.campaign_id || 1, {
        channel: form.channel,
        metric_date: form.date,
        traffic_type: (form.type || 'Organic').toLowerCase(),
        content_type: form.content_type || null,
        views: parseInt(form.views || '0', 10) || 0,
        impressions: parseInt(form.impressions || form.views || '0', 10) || 0,
        reach: parseInt(form.reach || '0', 10) || 0,
        engagements: parseInt(form.engagements || '0', 10) || 0,
        clicks: parseInt(form.clicks || '0', 10) || 0,
        leads: parseInt(form.leads || '0', 10) || 0,
        orders: parseInt(form.orders || '0', 10) || 0,
        conversions: parseInt(form.orders || '0', 10) || 0,
        gmv: parseFloat(form.gmv || '0') || 0,
        revenue: parseFloat(form.gmv || '0') || 0,
        ad_spend: parseFloat(form.ad_spend || '0') || 0,
        spend: parseFloat(form.ad_spend || '0') || 0,
        data_source: 'manual_input',
        mode: 'manual',
      });
      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    } catch {
      setSaved(false);
    }
    setSaving(false);
  };

  return (
    <div className="space-y-5 max-w-2xl">
      <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4 shadow-2xs">
        <div className="text-xs font-mono font-bold text-[#14332B] uppercase tracking-wider">Nhập số liệu chiến dịch</div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Chiến dịch</label>
            <select
              value={form.campaign_id}
              onChange={e => setForm({ ...form, campaign_id: e.target.value })}
              className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-400 text-xs"
            >
              {campaigns.map(c => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Kênh</label>
            <select
              value={form.channel}
              onChange={e => setForm({ ...form, channel: e.target.value })}
              className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-400 text-xs"
            >
              {['TikTok', 'Facebook', 'Instagram', 'YouTube', 'Website', 'Email', 'Zalo'].map(ch => (
                <option key={ch}>{ch}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Ngày</label>
            <input
              type="date"
              value={form.date}
              onChange={e => setForm({ ...form, date: e.target.value })}
              className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-400 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Loại Traffic / Nội dung</label>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={form.type}
                onChange={e => setForm({ ...form, type: e.target.value })}
                className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-400 text-xs"
              >
                <option>Organic</option>
                <option>Paid</option>
              </select>
              <select
                value={form.content_type}
                onChange={e => setForm({ ...form, content_type: e.target.value })}
                className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-400 text-xs"
              >
                <option value="video_short">Video ngắn</option>
                <option value="carousel">Carousel</option>
                <option value="text_post">Bài viết ảnh</option>
                <option value="livestream_script">Livestream</option>
                <option value="koc_brief">KOC Review</option>
              </select>
            </div>
          </div>
        </div>

        {/* Keep first 7 number inputs in exact order: views, reach, engagements, clicks, orders, gmv, ad_spend */}
        <div className="grid grid-cols-2 gap-3">
          {[
            { key: 'views', label: 'Views', placeholder: '0' },
            { key: 'reach', label: 'Reach', placeholder: '0' },
            { key: 'engagements', label: 'Engagements', placeholder: '0' },
            { key: 'clicks', label: 'Clicks', placeholder: '0' },
            { key: 'orders', label: 'Conversions / Orders', placeholder: '0' },
            { key: 'gmv', label: 'Revenue / GMV (VND)', placeholder: '0' },
            { key: 'ad_spend', label: 'Chi phí quảng cáo / Spend (VND)', placeholder: '0' },
            { key: 'impressions', label: 'Impressions', placeholder: '0' },
            { key: 'leads', label: 'Leads', placeholder: '0' },
          ].map(({ key, label, placeholder }) => (
            <div key={key}>
              <label className="block text-xs font-bold text-slate-700 mb-1">{label}</label>
              <input
                type="number"
                placeholder={placeholder}
                value={form[key]}
                onChange={e => setForm({ ...form, [key]: e.target.value })}
                className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-400 text-xs font-mono"
              />
            </div>
          ))}
        </div>

        <div className="flex items-center gap-3 pt-2 border-t border-slate-100">
          <button
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-2 bg-[#C43E1F] hover:bg-[#A63318] disabled:opacity-60 text-white px-4 py-2 rounded-xl font-semibold text-xs shadow-sm transition cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" />
            {saving ? 'Đang lưu...' : 'Lưu'}
          </button>
          {saved && (
            <span className="text-xs text-emerald-600 font-semibold">✔ Đã lưu thành công!</span>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Partner / KOL Tab (100% Database-Backed, Zero Sample State) ──
const EMPTY_PARTNER = {
  name: '', type: 'KOL', platform: 'TikTok', followers: '', fee_per_post: '', status: 'Active', rating: 3
};

function PartnerTab() {
  const [partners, setPartners] = useState([]);
  const [showModal, setShowModal] = useState(false);
  const [newPartner, setNewPartner] = useState({ ...EMPTY_PARTNER });

  useEffect(() => {
    fetchPartnersApi().then(data => {
      if (Array.isArray(data)) {
        setPartners(data.map(p => ({
          id: p.id,
          name: p.name,
          type: (p.partner_type || 'KOL').toUpperCase(),
          platform: p.platform || 'TikTok',
          followers: p.follower_count ? Number(p.follower_count).toLocaleString('vi-VN') : (p.followers ? `${p.followers}` : '—'),
          fee_per_post: p.fee_per_post ? Number(p.fee_per_post).toLocaleString('vi-VN') : '—',
          status: p.status || 'Active',
          rating: p.rating || 4
        })));
      }
    }).catch(err => console.warn('Fetch partners failed:', err));
  }, []);

  const handleAdd = async () => {
    try {
      await createPartnerApi({
        name: newPartner.name,
        partner_type: newPartner.type.toLowerCase(),
        platform: newPartner.platform,
        follower_count: parseInt(newPartner.followers.replace(/[^0-9]/g, '')) || 0,
        fee_per_post: parseFloat(newPartner.fee_per_post.replace(/[^0-9.]/g, '')) || 0,
      });
      const data = await fetchPartnersApi();
      if (Array.isArray(data)) {
        setPartners(data.map(p => ({
          id: p.id,
          name: p.name,
          type: (p.partner_type || 'KOL').toUpperCase(),
          platform: p.platform || 'TikTok',
          followers: p.follower_count ? Number(p.follower_count).toLocaleString('vi-VN') : '—',
          fee_per_post: p.fee_per_post ? Number(p.fee_per_post).toLocaleString('vi-VN') : '—',
          status: p.status || 'Active',
          rating: p.rating || 4
        })));
      }
    } catch { }
    setNewPartner({ ...EMPTY_PARTNER });
    setShowModal(false);
  };

  const removePartner = (id) => setPartners(prev => prev.filter(p => p.id !== id));
  const setRating = (id, rating) => setPartners(prev => prev.map(p => p.id === id ? { ...p, rating } : p));

  const statusStyle = (status) =>
    status === 'Active' ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-slate-100 text-slate-500 border-slate-200';

  const typeStyle = (type) => {
    if (type === 'KOL') return 'bg-purple-50 text-purple-700 border-purple-200';
    if (type === 'KOC') return 'bg-indigo-50 text-indigo-700 border-indigo-200';
    return 'bg-amber-50 text-amber-700 border-amber-200';
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-mono text-slate-500">{partners.length} đối tác / KOL / KOC từ CSDL</span>
        <button
          onClick={() => setShowModal(true)}
          className="inline-flex items-center gap-1.5 bg-[#C43E1F] hover:bg-[#A63318] text-white px-3.5 py-1.5 rounded-lg font-semibold text-xs shadow-xs transition cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" /> Thêm đối tác
        </button>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-2xs">
        <table className="w-full text-xs">
          <thead className="bg-slate-50 border-b border-slate-200">
            <tr>
              {['Tên', 'Loại', 'Platform', 'Followers', 'Fee/Post (VND)', 'Trạng thái', 'Đánh giá', ''].map(h => (
                <th key={h} className="px-4 py-2.5 text-left font-mono font-bold text-slate-500 uppercase text-[10px] tracking-wider whitespace-nowrap">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {partners.length === 0 ? (
              <tr>
                <td colSpan="8" className="px-4 py-8 text-center text-slate-400">
                  Chưa có đối tác KOL/KOC nào trong CSDL. Hãy thêm đối tác hoặc nhập từ Campaign Builder.
                </td>
              </tr>
            ) : partners.map((partner, idx) => (
              <tr key={partner.id} className={idx % 2 === 0 ? 'bg-white' : 'bg-slate-50/50'}>
                <td className="px-4 py-3 font-semibold text-slate-900">{partner.name}</td>
                <td className="px-4 py-3">
                  <span className={`px-2 py-0.5 rounded-full border text-[10px] font-mono font-bold ${typeStyle(partner.type)}`}>
                    {partner.type}
                  </span>
                </td>
                <td className="px-4 py-3 font-mono text-slate-600">{partner.platform}</td>
                <td className="px-4 py-3 font-mono text-slate-700">{partner.followers}</td>
                <td className="px-4 py-3 font-mono text-slate-700">{partner.fee_per_post}</td>
                <td className="px-4 py-3">
                  <span className={`px-2 py-0.5 rounded-full border text-[10px] font-mono font-bold ${statusStyle(partner.status)}`}>
                    {partner.status}
                  </span>
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-0.5">
                    {[1, 2, 3, 4, 5].map(star => (
                      <button key={star} onClick={() => setRating(partner.id, star)} className="transition">
                        <Star className={`w-3.5 h-3.5 ${star <= partner.rating ? 'fill-amber-400 text-amber-400' : 'text-slate-200'}`} />
                      </button>
                    ))}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <button onClick={() => removePartner(partner.id)} className="p-1 text-slate-300 hover:text-red-500 transition rounded">
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-100 space-y-4">
            <div className="flex items-center justify-between pb-2 border-b">
              <h3 className="font-bold text-base text-slate-900">Thêm Đối tác / KOL / KOC</h3>
              <button onClick={() => setShowModal(false)} className="text-slate-400 hover:text-slate-600"><X className="w-5 h-5" /></button>
            </div>
            <div className="space-y-3 text-xs">
              {[
                { key: 'name', label: 'Tên đối tác', type: 'text', placeholder: 'Nhập tên KOL/KOC/Agency...' },
                { key: 'platform', label: 'Nền tảng', type: 'text', placeholder: 'TikTok / Instagram / YouTube...' },
                { key: 'followers', label: 'Followers (người theo dõi)', type: 'text', placeholder: 'VD: 85000' },
                { key: 'fee_per_post', label: 'Chi phí / bài (VND)', type: 'text', placeholder: 'VD: 4500000' },
              ].map(({ key, label, type, placeholder }) => (
                <div key={key}>
                  <label className="font-bold text-slate-700 block mb-1">{label}</label>
                  <input
                    type={type}
                    placeholder={placeholder}
                    value={newPartner[key]}
                    onChange={e => setNewPartner({ ...newPartner, [key]: e.target.value })}
                    className="w-full p-2.5 border border-slate-200 rounded-xl focus:outline-none focus:border-indigo-500 text-xs"
                  />
                </div>
              ))}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="font-bold text-slate-700 block mb-1">Loại</label>
                  <select value={newPartner.type} onChange={e => setNewPartner({ ...newPartner, type: e.target.value })} className="w-full p-2.5 border border-slate-200 rounded-xl text-xs">
                    <option>KOL</option>
                    <option>KOC</option>
                    <option>Agency</option>
                  </select>
                </div>
                <div>
                  <label className="font-bold text-slate-700 block mb-1">Trạng thái</label>
                  <select value={newPartner.status} onChange={e => setNewPartner({ ...newPartner, status: e.target.value })} className="w-full p-2.5 border border-slate-200 rounded-xl text-xs">
                    <option>Active</option>
                    <option>Inactive</option>
                  </select>
                </div>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-3 border-t">
              <button onClick={() => setShowModal(false)} className="px-4 py-2 border border-slate-200 rounded-xl text-slate-600 font-bold text-xs">Hủy</button>
              <button onClick={handleAdd} className="px-4 py-2 bg-[#C43E1F] text-white rounded-xl font-bold text-xs">Thêm đối tác</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Main Page ─────────────────────────────────────────────────────
const TABS = [
  { id: 'kpi', label: 'Dashboard KPI' },
  { id: 'metrics', label: 'Nhập số liệu thực' },
  { id: 'partners', label: 'Đối tác & KOL/KOC' },
];

export default function PerformanceControl({ campaigns = [], posts = [] }) {
  const [activeTab, setActiveTab] = useState('kpi');

  return (
    <div className="space-y-4">
      <div className="swatch-header-banner">
        <div className="h-[4px] bg-[#0D7A5F]" aria-hidden="true" />
        <div className="px-5 py-4 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div>
            <h1 className="text-[22px] font-extrabold text-[#12241F] tracking-tight leading-tight">Đo lường Hiệu suất &amp; Phân tích Thực chiến</h1>
            <p className="text-xs text-[#4D645C] mt-1">
              100% số liệu trực tiếp từ CSDL &amp; CSV có nguồn — loại trừ dữ liệu mô phỏng khỏi KPI tổng hợp.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-1 bg-[#EBF2FF] p-1 rounded-[10px] border border-[#CFE0FF] self-start lg:self-auto">
            {TABS.map(tab => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`px-3 py-1.5 rounded-[8px] text-xs font-bold transition cursor-pointer select-none ${
                  activeTab === tab.id ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A] hover:bg-white/80'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div>
        {activeTab === 'kpi' && <KpiDashboardTab campaigns={campaigns} posts={posts} />}
        {activeTab === 'metrics' && <MetricsInputTab campaigns={campaigns} />}
        {activeTab === 'partners' && <PartnerTab />}
      </div>
    </div>
  );
}
