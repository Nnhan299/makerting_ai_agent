import React, { useState, useEffect } from 'react';
import CampaignBuilderModal from '../components/CampaignBuilderModal';
import {
  Plus,
  Search,
  FolderKanban,
  Sparkles,
  ArrowUpRight,
  ShieldCheck,
  CheckCircle2,
  Trash2,
  Edit2,
  Calendar,
  Layers,
  X,
} from 'lucide-react';

export default function Campaigns({
  campaigns,
  setCampaigns,
  currentUser = null,
  linkedMarketReportId = null,
  onClearLinkedMarketReport = null,
  onRefreshCampaigns = null,
  onSelectCampaign,
  onNavigateToStudio,
  onNavigateToCalendar,
  onApiCreate,
  onApiDelete,
  onApiUpdate,
}) {
  const [filter, setFilter] = useState('All');
  const [searchTerm, setSearchTerm] = useState('');
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showBuilderModal, setShowBuilderModal] = useState(false);
  const [builderCampaign, setBuilderCampaign] = useState(null);
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingCamp, setEditingCamp] = useState(null);
  const [selectedCampId, setSelectedCampId] = useState(null);
  const [toast, setToast] = useState(null);

  // Tự mở Campaign Builder 9 bước khi chuyển từ Market Analysis (Phase 3A -> 3B)
  useEffect(() => {
    if (linkedMarketReportId) {
      setBuilderCampaign(null);
      setShowBuilderModal(true);
    }
  }, [linkedMarketReportId]);

  // Form state for creating new campaign
  const [newCamp, setNewCamp] = useState({
    name: '',
    sku: '',
    product_name: '',
    target_audience: '',
    budget: '$15,000 USD',
    channels: ['TikTok', 'Facebook', 'Instagram'],
  });

  const showToast = (msg, type = 'success') => {
    setToast({ msg, type });
    setTimeout(() => setToast(null), 3000);
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!newCamp.name.trim()) return;

    const created = {
      id: Date.now(),
      name: newCamp.name,
      sku: newCamp.sku || `CAM-2026-${Date.now().toString().slice(-4)}`,
      product_name: newCamp.product_name || newCamp.name,
      target_audience: newCamp.target_audience || 'Khách hàng tiềm năng mục tiêu',
      budget: newCamp.budget,
      status: 'In-Progress',
      compliance_rate: 96.5,
      posts_count: 12,
      channels: newCamp.channels,
      start_date: new Date().toISOString().slice(0, 10),
      end_date: '2026-12-31',
    };

    if (onApiCreate) {
      await onApiCreate(created);
    } else {
      setCampaigns([created, ...campaigns]);
    }
    setShowCreateModal(false);
    setNewCamp({
      name: '',
      sku: '',
      product_name: '',
      target_audience: '',
      budget: '$15,000 USD',
      channels: ['TikTok', 'Facebook', 'Instagram'],
    });
    showToast('Chiến dịch mới đã được tạo thành công!');
  };

  const handleDelete = async (id, e) => {
    e.stopPropagation();
    if (
      !window.confirm(
        'Bạn có chắc muốn xóa chiến dịch này không? Thao tác này không thể hoàn tác.'
      )
    )
      return;
    if (onApiDelete) {
      await onApiDelete(id);
    } else {
      setCampaigns(campaigns.filter((c) => c.id !== id));
    }
    if (selectedCampId === id) setSelectedCampId(null);
    showToast('Đã xóa chiến dịch thành công.', 'error');
  };

  const handleEditOpen = (camp, e) => {
    if (e) e.stopPropagation();
    setEditingCamp({ ...camp });
    setShowEditModal(true);
  };

  const handleEditSave = async (e) => {
    e.preventDefault();
    if (!editingCamp) return;
    const updateData = {
      name: editingCamp.name,
      product_name: editingCamp.product_name,
      target_audience: editingCamp.target_audience,
      budget: editingCamp.budget,
      channels: Array.isArray(editingCamp.channels)
        ? editingCamp.channels.join(', ')
        : editingCamp.channels,
    };
    if (onApiUpdate) {
      await onApiUpdate(editingCamp.id, updateData);
    } else {
      setCampaigns(
        campaigns.map((c) => (c.id === editingCamp.id ? { ...c, ...editingCamp } : c))
      );
    }
    setShowEditModal(false);
    setEditingCamp(null);
    showToast('Brief chiến dịch đã được cập nhật!');
  };

  // Filter + Search
  const filteredCampaigns = campaigns.filter((c) => {
    const matchesFilter = filter === 'All' || c.status === filter;
    const matchesSearch =
      (c.name || '').toLowerCase().includes(searchTerm.toLowerCase()) ||
      (c.sku || '').toLowerCase().includes(searchTerm.toLowerCase());
    return matchesFilter && matchesSearch;
  });

  // Dynamic featured respects the active filter tab
  const activeCampaign =
    filteredCampaigns.find((c) => c.id === selectedCampId) ||
    filteredCampaigns[0] ||
    null;

  const statusStyle = (status) => {
    switch (status) {
      case 'In-Progress':
        return 'bg-[#EAF5F0] text-[#095C47] border-[#B9DFD0]';
      case 'Approved':
        return 'bg-[#ECF4F1] text-[#14332B] border-[#B0CFC3]';
      case 'Completed':
        return 'bg-[#EBF0ED] text-[#3B5048] border-[#CFD9D3]';
      case 'Draft':
        return 'bg-[#FEF5E6] text-[#8A3F06] border-[#F2D09B]';
      default:
        return 'bg-[#F5F8F6] text-[#3B5048] border-[#D3DCD7]';
    }
  };

  const statusSwatchColor = (status) => {
    switch (status) {
      case 'In-Progress':
        return '#0D7A5F';
      case 'Approved':
        return '#14332B';
      case 'Draft':
        return '#D99B26';
      case 'Completed':
        return '#546A61';
      default:
        return '#D94826';
    }
  };

  const statusBadge = (status) => {
    switch (status) {
      case 'In-Progress':
        return (
          <span className="px-2.5 py-1 rounded-[6px] bg-[#EAF5F0] text-[#095C47] text-[11px] font-mono font-bold border border-[#B9DFD0] inline-flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-[#0D7A5F]" />
            IN-PROGRESS (AI RUNNING)
          </span>
        );
      case 'Approved':
        return (
          <span className="px-2.5 py-1 rounded-[6px] bg-gradient-to-r from-[#DBEAFE] to-[#E0E7FF] text-[#1E40AF] border border-[#BFDBFE] text-[11px] font-mono font-bold inline-flex items-center gap-1.5">
            <CheckCircle2 className="w-3.5 h-3.5 text-[#2563EB]" /> APPROVED
          </span>
        );
      case 'Completed':
        return (
          <span className="px-2.5 py-1 rounded-[6px] bg-[#EBF0ED] text-[#273C34] text-[11px] font-mono font-bold border border-[#C6D2CC] inline-flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5" /> COMPLETED
          </span>
        );
      case 'Draft':
        return (
          <span className="px-2.5 py-1 rounded-[6px] bg-[#FEF5E6] text-[#8A3F06] text-[11px] font-mono font-bold border border-[#F2D09B] inline-flex items-center gap-1.5">
            <Edit2 className="w-3 h-3" /> DRAFT
          </span>
        );
      default:
        return null;
    }
  };

  return (
    <div className="space-y-5">
      {/* Toast Notification */}
      {toast && (
        <div
          className={`fixed top-5 right-5 z-[100] px-4 py-3 rounded-[10px] shadow-[0_12px_28px_-6px_rgba(14,37,31,0.22)] font-semibold text-xs flex items-center gap-2 transition-all ${
            toast.type === 'error'
              ? 'bg-[#FDF0F3] text-[#9F1239] border border-[#F5C2CE]'
              : 'bg-gradient-to-r from-[#D1FAE5] to-[#DBEAFE] text-[#0F172A] border border-[#A7F3D0]'
          }`}
        >
          {toast.type === 'error' ? (
            <X className="w-4 h-4 text-[#BE123C]" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-[#6EE7B7]" />
          )}
          {toast.msg}
        </div>
      )}

      {/* TOP UTILITY & ORCHESTRATION CONTROL BAR */}
      <div className="swatch-header-banner">
        <div className="h-[4px] bg-[#0D7A5F]" aria-hidden="true" />
        <div className="px-5 py-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <h1 className="text-[22px] font-extrabold text-[#12241F] tracking-tight leading-tight">
              Quản lý Chiến dịch Tiếp thị
            </h1>
            <p className="text-xs text-[#4D645C] mt-1">
              Lập kế hoạch phân bổ ngân sách, cấu hình đối tượng mục tiêu và điều phối nội dung đa kênh.
            </p>
          </div>

          <div className="flex flex-wrap xl:flex-nowrap items-center gap-2 shrink-0">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[#546A61] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Tìm kiếm chiến dịch, SKU..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="pl-8 pr-3 py-2 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px] text-xs text-[#12241F] w-48 xl:w-52 font-sans"
              />
            </div>

            <button
              onClick={() => {
                setBuilderCampaign(null);
                setShowBuilderModal(true);
              }}
              className="swatch-btn-coral inline-flex items-center gap-1.5 px-3.5 py-2 text-xs whitespace-nowrap shrink-0 cursor-pointer"
            >
              <Layers className="w-3.5 h-3.5" />
              <span>Campaign Builder (9 bước)</span>
            </button>

            <button
              onClick={() => setShowCreateModal(true)}
              className="inline-flex items-center gap-1.5 bg-white border border-[#C6D2CC] hover:bg-[#F5F8F6] hover:border-[#14332B] text-[#14332B] px-3 py-2 rounded-[8px] font-bold text-xs whitespace-nowrap shrink-0 transition cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Tạo nhanh</span>
            </button>
          </div>
        </div>

        {/* FILTER TABS & QUICK METRICS RIBBON */}
        <div className="px-5 py-2.5 bg-[#F7F9F8] border-t border-[#E3EAE6] flex flex-col md:flex-row items-start md:items-center justify-between gap-3">
          <div className="flex items-center gap-1.5 flex-wrap">
            {[
              { id: 'All', label: 'Tất cả', count: campaigns.length },
              {
                id: 'Draft',
                label: 'Draft',
                count: campaigns.filter((c) => c.status === 'Draft').length,
                dot: 'bg-[#D99B26]',
              },
              {
                id: 'In-Progress',
                label: 'In-Progress',
                count: campaigns.filter((c) => c.status === 'In-Progress').length,
                dot: 'bg-[#0D7A5F]',
              },
              {
                id: 'Approved',
                label: 'Approved',
                count: campaigns.filter((c) => c.status === 'Approved').length,
                dot: 'bg-[#5B7CFA]',
              },
              {
                id: 'Completed',
                label: 'Completed',
                count: campaigns.filter((c) => c.status === 'Completed').length,
              },
            ].map((tab) => {
              const isActive = filter === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => {
                    setFilter(tab.id);
                    setSelectedCampId(null);
                  }}
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-[7px] text-xs font-semibold transition cursor-pointer ${
                    isActive
                      ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white font-bold shadow-xs'
                      : 'bg-[#F4F7FF] border border-[#D4E0F5] text-[#334155] hover:border-[#93C5FD] hover:text-[#0F172A]'
                  }`}
                >
                  {tab.dot && (
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        isActive ? 'bg-[#6EE7B7]' : tab.dot
                      }`}
                    />
                  )}
                  <span>{tab.label}</span>
                  <span
                    className={`px-1.5 py-0.5 rounded-[4px] text-[10px] font-mono ${
                      isActive
                        ? 'bg-white/15 text-[#E5EFEA] font-bold'
                        : 'bg-[#EEF2EF] text-[#3B5048]'
                    }`}
                  >
                    {tab.count}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-5 px-1">
            <div className="flex items-baseline gap-2">
              <span className="swatch-kpi-value text-[20px] text-[#14332B]">
                {campaigns.length > 0 ? campaigns.length : '0'}
              </span>
              <span className="text-[10px] font-mono font-bold text-[#546A61] uppercase tracking-[0.04em]">
                {campaigns.length > 0 ? 'TỔNG CHIẾN DỊCH' : 'Chưa có dữ liệu'}
              </span>
            </div>
            <span className="h-4 w-px bg-[#D3DCD7]" aria-hidden="true" />
            <div className="flex items-baseline gap-2">
              {(() => {
                const rated = campaigns.filter((c) => c.compliance_rate != null);
                const avg =
                  rated.length > 0
                    ? (
                        rated.reduce((s, c) => s + Number(c.compliance_rate), 0) /
                        rated.length
                      ).toFixed(1) + '%'
                    : '—';
                return (
                  <>
                    <span className="swatch-kpi-value text-[20px] text-[#0D7A5F]">
                      {avg}
                    </span>
                    <span className="text-[10px] font-mono font-bold text-[#546A61] uppercase tracking-[0.04em]">
                      COMPLIANCE TB
                    </span>
                  </>
                );
              })()}
            </div>
          </div>
        </div>
      </div>

      {/* PRIMARY FEATURED CAMPAIGN SPEC SHEET */}
      {activeCampaign ? (
        <div className="swatch-sheet">
          <div
            className="h-[5px] w-full"
            style={{ backgroundColor: statusSwatchColor(activeCampaign.status) }}
            aria-hidden="true"
          />
          <div className="p-6 space-y-5">
            {/* Top Status Ribbon */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-[#E3EAE6]">
              <div className="flex items-center gap-2.5 flex-wrap">
                {statusBadge(activeCampaign.status)}
                <span className="swatch-code">ID: {activeCampaign.sku}</span>
                <span className="text-[11px] font-mono font-semibold text-[#3B5048] flex items-center gap-1">
                  <Sparkles className="w-3.5 h-3.5 text-[#D94826]" /> Neural Engine v4.8 Active
                </span>
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                <button
                  onClick={() => {
                    setBuilderCampaign(activeCampaign);
                    setShowBuilderModal(true);
                  }}
                  className="px-3 py-1.5 rounded-[7px] bg-[#ECF4F1] hover:bg-[#D6E7E0] text-[#14332B] font-bold text-xs flex items-center gap-1.5 border border-[#B0CFC3] transition cursor-pointer"
                >
                  <Layers className="w-3.5 h-3.5" /> Strategy Builder (9 bước)
                </button>
                <button
                  onClick={(e) => handleEditOpen(activeCampaign, e)}
                  className="px-3 py-1.5 rounded-[7px] bg-white hover:bg-[#F5F8F6] text-[#273C34] font-semibold text-xs flex items-center gap-1.5 border border-[#CFD9D3] transition cursor-pointer"
                >
                  <Edit2 className="w-3 h-3 text-[#546A61]" /> Sửa Brief
                </button>
                <button
                  onClick={() => onNavigateToCalendar()}
                  className="px-3 py-1.5 rounded-[7px] bg-white hover:bg-[#F5F8F6] text-[#273C34] font-semibold text-xs flex items-center gap-1.5 border border-[#CFD9D3] transition cursor-pointer"
                >
                  <Calendar className="w-3 h-3 text-[#546A61]" /> Lịch phát sóng
                </button>
                <button
                  onClick={() => {
                    onSelectCampaign(activeCampaign);
                    onNavigateToStudio();
                  }}
                  className="swatch-btn-coral px-3.5 py-1.5 text-xs flex items-center gap-1.5 cursor-pointer"
                >
                  <Sparkles className="w-3.5 h-3.5" /> Mở AI Studio
                </button>
                <button
                  onClick={(e) => handleDelete(activeCampaign.id, e)}
                  className="p-1.5 rounded-[7px] text-[#546A61] hover:text-[#BE123C] hover:bg-[#FDF0F3] border border-transparent hover:border-[#F5C2CE] transition cursor-pointer"
                  title="Xóa chiến dịch"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            {/* Spec Grid: Left Details & Right Pantone Swatch Tiles */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
              <div className="lg:col-span-7 flex flex-col justify-between gap-4">
                <div>
                  <h2 className="text-[22px] font-extrabold text-[#12241F] tracking-tight leading-snug">
                    {activeCampaign.name}
                  </h2>
                  <p className="text-[13px] text-[#3B5048] leading-relaxed mt-1.5 max-w-2xl">
                    {activeCampaign.target_audience ||
                      'Chiến dịch marketing đa kênh, tối ưu hóa chuyển đổi với AI.'}
                  </p>
                </div>

                {/* Key Parameters Matrix */}
                <div className="grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-[#D3DCD7] rounded-[9px] bg-[#F5F8F6] border border-[#D3DCD7] text-xs">
                  <div className="p-3.5">
                    <span className="text-[10px] font-bold text-[#546A61] font-mono uppercase block">
                      ĐỐI TƯỢNG
                    </span>
                    <div className="font-bold text-[#12241F] text-[12.5px] mt-1">
                      {activeCampaign.target_audience?.split('•')[0]?.trim() ||
                        'Khách hàng mục tiêu'}
                    </div>
                    <div className="text-[10.5px] font-mono text-[#546A61] mt-0.5">
                      {activeCampaign.target_audience?.split('•')[1]?.trim() || ''}
                    </div>
                  </div>
                  <div className="p-3.5">
                    <span className="text-[10px] font-bold text-[#546A61] font-mono uppercase block">
                      NGÂN SÁCH
                    </span>
                    <div className="font-mono font-extrabold text-[#14332B] text-[14px] mt-1">
                      {activeCampaign.budget}
                    </div>
                    <div className="text-[10.5px] font-mono text-[#0D7A5F] font-semibold mt-0.5">
                      Đã phân bổ
                    </div>
                  </div>
                  <div className="p-3.5">
                    <span className="text-[10px] font-bold text-[#546A61] font-mono uppercase block">
                      THỜI GIAN
                    </span>
                    <div className="font-mono font-extrabold text-[#12241F] text-[14px] mt-1">
                      {activeCampaign.start_date && activeCampaign.end_date
                        ? Math.ceil(
                            (new Date(activeCampaign.end_date) -
                              new Date(activeCampaign.start_date)) /
                              86400000
                          ) + ' Ngày'
                        : '—'}
                    </div>
                    <div className="text-[10px] font-mono text-[#546A61] mt-0.5">
                      {activeCampaign.start_date} — {activeCampaign.end_date}
                    </div>
                  </div>
                </div>

                {/* Channel Allocation & Real Post Progress Bar */}
                <div className="pt-3 border-t border-dashed border-[#CBD5CF] space-y-2.5">
                  <div className="flex items-center justify-between text-xs flex-wrap gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-[#12241F] uppercase text-[11px] font-mono tracking-[0.04em]">
                        TIẾN ĐỘ SÁNG TẠO NỘI DUNG
                      </span>
                      <span className="swatch-code">
                        {activeCampaign.posts_count ?? 0} Bài viết trong DB
                      </span>
                    </div>
                    <span className="font-mono text-[11px] font-bold text-[#0D7A5F]">
                      {activeCampaign.approved_posts_count ?? 0} Đã duyệt/Đăng
                    </span>
                  </div>

                  {(() => {
                    const tot = activeCampaign.posts_count || 0;
                    const appv = activeCampaign.approved_posts_count || 0;
                    const pct = tot > 0 ? Math.round((appv / tot) * 100) : 0;
                    return (
                      <div className="h-2.5 w-full bg-[#E3EAE6] rounded-[4px] overflow-hidden flex">
                        <div
                          className="bg-[#0D7A5F] h-full transition-all duration-300"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    );
                  })()}

                  <div className="flex items-center justify-between text-[11px] pt-1 text-[#3B5048] font-mono flex-wrap gap-2">
                    <div className="flex items-center gap-3 flex-wrap">
                      {(activeCampaign.channels || []).slice(0, 4).map((ch, i) => (
                        <span key={ch} className="flex items-center gap-1.5">
                          <span
                            className={`w-2 h-2 rounded-[2px] ${
                              i === 0
                                ? 'bg-[#0D7A5F]'
                                : i === 1
                                  ? 'bg-[#D94826]'
                                  : i === 2
                                    ? 'bg-[#D99B26]'
                                    : 'bg-[#5B7CFA]'
                            }`}
                          />
                          {ch}
                        </span>
                      ))}
                    </div>
                    <button
                      onClick={() => onNavigateToCalendar()}
                      className="text-[#C43E1F] font-bold hover:underline flex items-center gap-1 cursor-pointer"
                    >
                      Xem trong Calendar <ArrowUpRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>

              {/* Right 5 Cols: Authentic Pantone Swatch Summary Tiles */}
              <div className="lg:col-span-5 grid grid-cols-2 gap-3.5">
                <div className="rounded-[12px] border border-[#BFDBFE] bg-gradient-to-br from-[#DBEAFE] via-[#EDE9FE] to-[#D1FAE5] text-[#1E293B] overflow-hidden flex flex-col justify-between min-h-[195px] shadow-[0_10px_22px_-8px_rgba(59,130,246,0.22),inset_0_1px_0_rgba(255,255,255,0.9)]">
                  <div className="h-[5px] bg-[#FF7A59]" aria-hidden="true" />
                  <div className="p-4 flex flex-col justify-between flex-1 gap-3">
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-mono font-bold text-[#3730A3] uppercase tracking-[0.06em]">
                        Sản phẩm
                      </span>
                      <span className="text-[9.5px] font-mono font-bold text-[#047857]">SPEC-A</span>
                    </div>
                    <div className="space-y-1.5">
                      <div className="text-[15px] font-extrabold leading-snug text-[#0F172A]">
                        {activeCampaign.product_name || 'Chưa cấu hình'}
                      </div>
                      <div className="text-[11px] text-[#334155] leading-snug">
                        Kênh: {(activeCampaign.channels || []).join(', ') || 'Chưa chọn'}
                      </div>
                    </div>
                    <div className="pt-2.5 border-t border-[#CBD5E1] flex items-center justify-between text-[10px] font-mono text-[#047857] font-bold">
                      <span>{activeCampaign.posts_count ?? 0} bài viết đã lưu</span>
                      <span>LIVE</span>
                    </div>
                  </div>
                </div>

                <div className="rounded-[10px] border border-[#C6D2CC] bg-[#F5F8F6] text-[#12241F] overflow-hidden flex flex-col justify-between min-h-[195px]">
                  <div className="h-[5px] bg-[#0D7A5F]" aria-hidden="true" />
                  <div className="p-4 flex flex-col justify-between flex-1 gap-3">
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-mono font-bold text-[#4D645C] uppercase tracking-[0.06em]">
                        Tuân thủ
                      </span>
                      <span className="text-[9.5px] font-mono text-[#0D7A5F] font-bold">
                        SPEC-B
                      </span>
                    </div>
                    <div>
                      {activeCampaign.compliance_rate != null ? (
                        <div className="swatch-kpi-value text-[36px] text-[#0D7A5F]">
                          {activeCampaign.compliance_rate}
                          <span className="text-[14px] font-bold text-[#546A61] ml-0.5">
                            /100
                          </span>
                        </div>
                      ) : (
                        <div className="text-[18px] font-extrabold text-[#4D645C] leading-snug">
                          Chưa chấm
                        </div>
                      )}
                      <div className="text-[10.5px] font-semibold text-[#3B5048] mt-1">
                        Tuân thủ Thương hiệu
                      </div>
                    </div>
                    <div className="pt-2.5 border-t border-dashed border-[#C6D2CC] text-[10.5px] font-mono text-[#3B5048] truncate">
                      Ngân sách:{' '}
                      <strong className="text-[#12241F]">
                        {activeCampaign.budget || 'Chưa nhập'}
                      </strong>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="bg-white rounded-[10px] border border-dashed border-[#B8C5BE] p-12 flex flex-col items-center justify-center text-center gap-3">
          <div className="w-12 h-12 rounded-[10px] bg-[#EEF2EF] border border-[#D3DCD7] flex items-center justify-center text-[#546A61]">
            <FolderKanban className="w-6 h-6" />
          </div>
          <h3 className="font-bold text-sm text-[#192C25]">
            Không có chiến dịch nào ở trạng thái &quot;{filter}&quot;
          </h3>
          <p className="text-xs text-[#546A61]">Chọn tab khác hoặc tạo chiến dịch mới</p>
          <button
            onClick={() => setShowCreateModal(true)}
            className="swatch-btn-coral mt-2 inline-flex items-center gap-1.5 px-4 py-2 text-xs cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" /> Tạo chiến dịch mới
          </button>
        </div>
      )}

      {/* OTHER CAMPAIGNS SWATCH GRID SECTION */}
      {filteredCampaigns.length > 1 && (
        <div className="space-y-3">
          <div className="flex items-center justify-between pt-2">
            <h3 className="text-xs font-extrabold text-[#14332B] uppercase font-mono tracking-[0.06em] flex items-center gap-2">
              <span className="w-2.5 h-2.5 rounded-[2px] bg-[#D94826]" aria-hidden="true" />
              CÁC CHIẾN DỊCH KHÁC ({filteredCampaigns.length - 1})
            </h3>
            <span className="text-[11px] text-[#546A61] font-mono">
              Bấm vào thẻ để hiển thị ở trên
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {filteredCampaigns
              .filter((c) => c.id !== activeCampaign?.id)
              .map((camp) => (
                <div
                  key={camp.id}
                  onClick={() => setSelectedCampId(camp.id)}
                  className="swatch-sheet swatch-sheet-hover flex flex-col justify-between group cursor-pointer"
                >
                  <div>
                    <div
                      className="h-[4px] w-full"
                      style={{ backgroundColor: statusSwatchColor(camp.status) }}
                      aria-hidden="true"
                    />
                    <div className="p-4 space-y-2.5">
                      <div className="flex items-start justify-between gap-2">
                        <span className="swatch-code text-[10px]">{camp.sku}</span>
                        <span
                          className={`text-[10px] font-bold font-mono px-2 py-0.5 rounded-[5px] border ${statusStyle(
                            camp.status
                          )}`}
                        >
                          {camp.status}
                        </span>
                      </div>
                      <h4 className="text-[14.5px] font-extrabold text-[#12241F] group-hover:text-[#C43E1F] transition leading-snug">
                        {camp.name}
                      </h4>

                      <p className="text-xs text-[#4D645C] line-clamp-2 leading-relaxed">
                        <span className="font-semibold text-[#192C25]">Mục tiêu:</span>{' '}
                        {camp.target_audience}
                      </p>

                      {/* Progress and compliance */}
                      <div className="space-y-1.5 pt-1">
                        <div className="flex justify-between text-xs font-mono">
                          <span className="text-[#546A61] text-[10.5px]">
                            Brand Compliance
                          </span>
                          <span className={`font-bold ${camp.compliance_rate != null ? 'text-[#0D7A5F]' : 'text-[#677E76]'}`}>
                            {camp.compliance_rate != null ? `${camp.compliance_rate}%` : 'Chưa chấm'}
                          </span>
                        </div>
                        <div className="w-full bg-[#E3EAE6] rounded-[3px] h-1.5 overflow-hidden">
                          <div
                            className="bg-[#0D7A5F] h-1.5 rounded-[3px] transition-all"
                            style={{ width: `${Math.max(0, Math.min(100, Number(camp.compliance_rate) || 0))}%` }}
                          />
                        </div>
                      </div>

                      {/* Meta tags */}
                      <div className="pt-1 flex flex-wrap gap-1 text-[10px] font-mono">
                        {(camp.channels || []).map((ch) => (
                          <span
                            key={ch}
                            className="px-2 py-0.5 rounded-[4px] bg-[#F2F6F4] border border-[#DCE4DF] text-[#273C34] font-semibold"
                          >
                            #{ch}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Card Footer Actions */}
                  <div className="px-4 py-2.5 bg-[#F7F9F8] border-t border-dashed border-[#CFD9D3] flex items-center justify-between text-xs">
                    <div>
                      <span className="text-[#546A61] block text-[9px] font-mono uppercase">
                        Ngân sách
                      </span>
                      <span className="font-mono font-bold text-[#12241F] text-xs">
                        {camp.budget}
                      </span>
                    </div>

                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={(e) => handleEditOpen(camp, e)}
                        className="p-1.5 text-[#546A61] hover:text-[#14332B] rounded-[6px] hover:bg-white border border-transparent hover:border-[#D3DCD7] transition cursor-pointer"
                        title="Sửa Brief"
                      >
                        <Edit2 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => handleDelete(camp.id, e)}
                        className="p-1.5 text-[#546A61] hover:text-[#BE123C] rounded-[6px] hover:bg-[#FDF0F3] transition cursor-pointer"
                        title="Xóa chiến dịch"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectCampaign(camp);
                          onNavigateToStudio();
                        }}
                        className="inline-flex items-center gap-1 bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#FF758C] hover:to-[#F95A3A] text-white font-bold px-2.5 py-1.5 rounded-[7px] transition text-[11.5px] cursor-pointer ml-1 shadow-xs"
                      >
                        <Sparkles className="w-3 h-3" />
                        Mở Studio
                      </button>
                    </div>
                  </div>
                </div>
              ))}
          </div>
        </div>
      )}

      {filteredCampaigns.length === 1 && (
        <div className="text-xs text-center text-[#546A61] font-mono py-2">
          Chỉ có 1 chiến dịch trong bộ lọc này — hiển thị ở trên
        </div>
      )}

      {/* EDIT BRIEF MODAL */}
      {showEditModal && editingCamp && (
        <div className="aura-modal-backdrop fixed inset-0 z-50 bg-[#081814]/60 flex items-center justify-center p-4">
          <div className="aura-modal-card bg-white rounded-[12px] max-w-lg w-full overflow-hidden shadow-2xl border border-[#C6D2CC]">
            <div className="h-[4px] bg-[#0D7A5F]" aria-hidden="true" />
            <div className="px-6 py-4 bg-gradient-to-r from-[#DBEAFE] via-[#EDE9FE] to-[#D1FAE5] border-b border-[#D5E1F7] text-[#0F172A] flex justify-between items-center">
              <div>
                <h3 className="font-bold text-sm text-[#0F172A]">Sửa Brief Chiến Dịch</h3>
                <span className="text-[10.5px] font-mono text-[#475569]">
                  {editingCamp.sku}
                </span>
              </div>
              <button
                onClick={() => setShowEditModal(false)}
                className="text-[#475569] hover:text-[#0F172A] p-1 rounded-md hover:bg-white/60 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleEditSave} className="p-6 space-y-3.5 text-xs">
              <div>
                <label className="font-bold text-[#192C25] block mb-1">
                  Tên chiến dịch *
                </label>
                <input
                  type="text"
                  required
                  value={editingCamp.name}
                  onChange={(e) =>
                    setEditingCamp({ ...editingCamp, name: e.target.value })
                  }
                  className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px] font-semibold text-sm"
                />
              </div>

              <div>
                <label className="font-bold text-[#192C25] block mb-1">
                  Sản phẩm trọng tâm
                </label>
                <input
                  type="text"
                  value={editingCamp.product_name || ''}
                  onChange={(e) =>
                    setEditingCamp({ ...editingCamp, product_name: e.target.value })
                  }
                  className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px]"
                />
              </div>

              <div>
                <label className="font-bold text-[#192C25] block mb-1">
                  Chân dung đối tượng (Target Persona)
                </label>
                <textarea
                  rows="2"
                  value={editingCamp.target_audience || ''}
                  onChange={(e) =>
                    setEditingCamp({
                      ...editingCamp,
                      target_audience: e.target.value,
                    })
                  }
                  className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px]"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="font-bold text-[#192C25] block mb-1">
                    Ngân sách
                  </label>
                  <input
                    type="text"
                    value={editingCamp.budget || ''}
                    onChange={(e) =>
                      setEditingCamp({ ...editingCamp, budget: e.target.value })
                    }
                    className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px] font-mono font-bold"
                  />
                </div>
                <div>
                  <label className="font-bold text-[#192C25] block mb-1">
                    Kênh phân phối
                  </label>
                  <input
                    type="text"
                    value={
                      Array.isArray(editingCamp.channels)
                        ? editingCamp.channels.join(', ')
                        : editingCamp.channels || ''
                    }
                    onChange={(e) =>
                      setEditingCamp({
                        ...editingCamp,
                        channels: e.target.value.split(',').map((s) => s.trim()),
                      })
                    }
                    placeholder="TikTok, Instagram, Facebook"
                    className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px]"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-[#E3EAE6]">
                <button
                  type="button"
                  onClick={() => setShowEditModal(false)}
                  className="px-4 py-2 border border-[#CFD9D3] rounded-[8px] text-[#3B5048] font-bold hover:bg-[#F5F8F6] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  className="swatch-btn-coral px-4 py-2 text-xs cursor-pointer"
                >
                  Lưu thay đổi
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* CREATE CAMPAIGN MODAL */}
      {showCreateModal && (
        <div className="aura-modal-backdrop fixed inset-0 z-50 bg-[#081814]/60 flex items-center justify-center p-4">
          <div className="aura-modal-card bg-white rounded-[12px] max-w-lg w-full overflow-hidden shadow-2xl border border-[#C6D2CC]">
            <div className="h-[4px] bg-[#D94826]" aria-hidden="true" />
            <div className="px-6 py-4 bg-gradient-to-r from-[#DBEAFE] via-[#EDE9FE] to-[#D1FAE5] border-b border-[#D5E1F7] text-[#0F172A] flex justify-between items-center">
              <h3 className="font-bold text-sm text-[#0F172A]">Khởi tạo Chiến dịch Mới</h3>
              <button
                onClick={() => setShowCreateModal(false)}
                className="text-[#475569] hover:text-[#0F172A] p-1 rounded-md hover:bg-white/60 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreate} className="p-6 space-y-3.5 text-xs">
              <div>
                <label className="font-bold text-[#192C25] block mb-1">
                  Tên chiến dịch *
                </label>
                <input
                  type="text"
                  required
                  placeholder="Ví dụ: Chiến dịch Ra mắt Kem Chống Nắng Ultra Shield"
                  value={newCamp.name}
                  onChange={(e) => setNewCamp({ ...newCamp, name: e.target.value })}
                  className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px]"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="font-bold text-[#192C25] block mb-1">Mã SKU</label>
                  <input
                    type="text"
                    placeholder="VD: SKU-SUN-2026"
                    value={newCamp.sku}
                    onChange={(e) => setNewCamp({ ...newCamp, sku: e.target.value })}
                    className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px] font-mono"
                  />
                </div>
                <div>
                  <label className="font-bold text-[#192C25] block mb-1">
                    Ngân sách dự kiến
                  </label>
                  <input
                    type="text"
                    value={newCamp.budget}
                    onChange={(e) =>
                      setNewCamp({ ...newCamp, budget: e.target.value })
                    }
                    className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px] font-mono font-bold"
                  />
                </div>
              </div>

              <div>
                <label className="font-bold text-[#192C25] block mb-1">
                  Chân dung đối tượng (Target Persona)
                </label>
                <textarea
                  rows="2"
                  placeholder="Độ tuổi, giới tính, vấn đề da cần giải quyết..."
                  value={newCamp.target_audience}
                  onChange={(e) =>
                    setNewCamp({ ...newCamp, target_audience: e.target.value })
                  }
                  className="w-full p-2.5 bg-[#F5F8F6] border border-[#CFD9D3] rounded-[8px]"
                />
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-[#E3EAE6]">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-4 py-2 border border-[#CFD9D3] rounded-[8px] text-[#3B5048] font-bold hover:bg-[#F5F8F6] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  className="swatch-btn-coral px-4 py-2 text-xs cursor-pointer"
                >
                  Khởi tạo ngay
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* PHASE 3B: CAMPAIGN BUILDER MODAL (9 BƯỚC + AI PLAN + XÁC NHẬN) */}
      <CampaignBuilderModal
        isOpen={showBuilderModal}
        onClose={() => {
          setShowBuilderModal(false);
          if (onClearLinkedMarketReport) onClearLinkedMarketReport();
        }}
        existingCampaign={builderCampaign}
        initialMarketReportId={linkedMarketReportId}
        currentUser={currentUser}
        onCampaignSaved={async () => {
          if (onRefreshCampaigns) await onRefreshCampaigns();
        }}
        onNavigateToStudio={onNavigateToStudio}
      />
    </div>
  );
}
