import React, { useState, useRef, useEffect } from 'react';
import {
  Sparkles,
  ChevronDown,
  Plus,
  PanelLeftClose,
  PanelLeftOpen,
  X,
  Database,
  Check,
} from 'lucide-react';

export default function Sidebar({
  navItems,
  activeNav,
  onSelectNav,
  campaigns,
  currentCampaign,
  onSelectCampaign,
  postsCount,
  dbInfo,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}) {
  const [campOpen, setCampOpen] = useState(false);
  const campRef = useRef(null);

  useEffect(() => {
    if (!campOpen) return;
    const handleOutside = (e) => {
      if (campRef.current && !campRef.current.contains(e.target)) {
        setCampOpen(false);
      }
    };
    window.addEventListener('mousedown', handleOutside);
    return () => window.removeEventListener('mousedown', handleOutside);
  }, [campOpen]);

  const groups = [
    { id: 'strategy', label: 'Chiến lược' },
    { id: 'studio', label: 'Sản xuất & Kiểm duyệt' },
    { id: 'delivery', label: 'Phát hành & Hệ thống' },
  ];

  const activeIdx = Math.max(0, navItems.findIndex((t) => t.id === activeNav));

  const renderBadge = (tab) => {
    if (tab.id === 'Campaigns' && campaigns.length > 0) {
      return String(campaigns.length);
    }
    if (tab.id === 'Calendar & Review' && postsCount > 0) {
      return String(postsCount);
    }
    if (tab.id === 'AI Pipeline') {
      return 'LIVE';
    }
    return null;
  };

  const sidebarContent = (isDrawer = false) => {
    const isCompact = collapsed && !isDrawer;
    return (
      <div className="flex flex-col h-full bg-gradient-to-b from-[#EFF5FF] via-[#F4F0FF] to-[#ECFAF4] text-[#1E293B] border-r border-[#D6E0F2] shadow-[4px_0_24px_-8px_rgba(59,130,246,0.12)] select-none relative">
        {/* Top luminous spectrum accent strip */}
        <div
          className="h-[4px] w-full shrink-0"
          style={{
            background:
              'linear-gradient(90deg, #0D7A5F 0% 35%, #EB5A36 35% 70%, #E5A93C 70% 100%)',
          }}
          aria-hidden="true"
        />

        {/* Brand Header */}
        <div
          className={`flex items-center ${
            isCompact ? 'justify-center px-2 py-3.5' : 'justify-between px-4 py-3.5'
          } border-b border-[#E5EEEC] shrink-0`}
        >
          <button
            type="button"
            onClick={() => {
              onSelectNav('AI Pipeline');
              if (isDrawer) onCloseMobile();
            }}
            className="flex items-center gap-2.5 text-left cursor-pointer group"
            title="Về AI Studio"
          >
            <div
              className="w-8 h-8 rounded-[9px] bg-gradient-to-b from-[#EB5A36] to-[#C9401F] text-white flex items-center justify-center shrink-0 shadow-[0_4px_10px_-2px_rgba(201,64,31,0.42),inset_0_1px_0_rgba(255,255,255,0.4)] group-hover:scale-[1.03] transition-transform"
            >
              <Sparkles className="w-4 h-4 fill-white/25" strokeWidth={2.2} />
            </div>
            {!isCompact && (
              <div className="leading-none">
                <div className="text-[16.5px] font-extrabold tracking-tight text-[#12241F]">
                  Aura<span className="text-[#D44724]">AI</span>
                </div>
                <div className="text-[9.5px] font-mono font-semibold tracking-[0.08em] text-[#4D645C] mt-1">
                  MARKETING STUDIO
                </div>
              </div>
            )}
          </button>

          {isDrawer ? (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Đóng thanh điều hướng"
              className="p-1.5 rounded-[7px] text-[#4D645C] hover:text-[#12241F] hover:bg-[#EAF1EE] transition cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          ) : (
            !isCompact && (
              <button
                type="button"
                onClick={onToggleCollapse}
                title="Thu gọn thanh điều hướng"
                aria-label="Thu gọn thanh điều hướng"
                className="p-1.5 rounded-[7px] text-[#4D645C] hover:text-[#12241F] hover:bg-[#EAF1EE] transition cursor-pointer"
              >
                <PanelLeftClose className="w-4 h-4" />
              </button>
            )
          )}
        </div>

        {/* Expand button when collapsed */}
        {isCompact && (
          <div className="px-2 pt-2.5 flex justify-center">
            <button
              type="button"
              onClick={onToggleCollapse}
              title="Mở rộng thanh điều hướng"
              aria-label="Mở rộng thanh điều hướng"
              className="w-9 h-8 rounded-[7px] text-[#4D645C] hover:text-[#12241F] hover:bg-[#EAF1EE] flex items-center justify-center transition cursor-pointer"
            >
              <PanelLeftOpen className="w-4 h-4" />
            </button>
          </div>
        )}

        {/* Active Campaign 3D Switcher Card */}
        {!isCompact && (
          <div className="px-3 pt-3 pb-2 shrink-0" ref={campRef}>
            <div className="relative">
              <button
                type="button"
                onClick={() => setCampOpen((v) => !v)}
                className="w-full text-left bg-gradient-to-br from-white via-[#F6F9FF] to-[#EFFBF6] hover:to-[#E6F7F0] border border-[#D4DFF2] hover:border-[#6366F1] rounded-[11px] overflow-hidden shadow-[0_3px_10px_-3px_rgba(59,130,246,0.12),inset_0_1px_0_rgba(255,255,255,0.95)] transition cursor-pointer"
              >
                <div
                  className="h-[3.5px] w-full"
                  style={{
                    background:
                      'linear-gradient(90deg, #0D7A5F 0% 52%, #EB5A36 52% 80%, #E5A93C 80% 100%)',
                  }}
                  aria-hidden="true"
                />
                <div className="px-3 py-2.5 flex items-center justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-[#10B981] shadow-[0_0_0_2px_rgba(16,185,129,0.2)] shrink-0" />
                      <span className="text-[12px] font-bold text-[#12241F] truncate">
                        {currentCampaign?.name || 'Chưa chọn chiến dịch'}
                      </span>
                    </div>
                    <div className="text-[10px] font-mono text-[#4D645C] mt-1 truncate">
                      {currentCampaign
                        ? `${currentCampaign.sku || `CAM-${currentCampaign.id}`} · ${
                            currentCampaign.status || 'Active'
                          }`
                        : 'Chọn hoặc tạo chiến dịch'}
                    </div>
                  </div>
                  <ChevronDown
                    className={`w-3.5 h-3.5 text-[#4D645C] shrink-0 transition-transform duration-150 ${
                      campOpen ? 'rotate-180 text-[#0D7A5F]' : ''
                    }`}
                  />
                </div>
              </button>

              {campOpen && (
                <div className="aura-pop-in absolute left-0 right-0 top-full mt-1.5 bg-white text-[#12241F] rounded-[11px] shadow-[0_16px_36px_-6px_rgba(15,36,30,0.18)] border border-[#CEDAD6] overflow-hidden z-50">
                  <div className="h-[3px] bg-[#0D7A5F]" aria-hidden="true" />
                  <div className="p-1.5">
                    <div className="text-[10px] font-mono text-[#4D645C] font-bold uppercase px-2.5 py-1.5 flex justify-between items-center border-b border-[#EAF1EE]">
                      <span>DỰ ÁN HIỆN CÓ</span>
                      <span className="text-[#0D7A5F] font-bold">{campaigns.length} DỰ ÁN</span>
                    </div>
                    <div className="space-y-0.5 mt-1 max-h-56 overflow-y-auto">
                      {campaigns.length === 0 ? (
                        <div className="px-2.5 py-3 text-[11.5px] text-[#4D645C] text-center">
                          Chưa có chiến dịch nào
                        </div>
                      ) : (
                        campaigns.map((camp) => {
                          const isSelected = currentCampaign?.id === camp.id;
                          return (
                            <button
                              key={camp.id}
                              type="button"
                              onClick={() => {
                                onSelectCampaign(camp);
                                setCampOpen(false);
                              }}
                              className={`w-full text-left px-2.5 py-2 rounded-[8px] text-xs flex items-center justify-between gap-2 transition cursor-pointer ${
                                isSelected
                                  ? 'bg-[#0D7A5F] text-white font-bold shadow-xs'
                                  : 'text-[#273C34] hover:bg-[#EEF5F2] font-medium'
                              }`}
                            >
                              <span className="truncate flex items-center gap-1.5">
                                {isSelected && <Check className="w-3 h-3 text-[#A7F3D0] shrink-0" />}
                                <span className="truncate">{camp.name}</span>
                              </span>
                              <span
                                className={`text-[9.5px] font-mono shrink-0 ${
                                  isSelected ? 'text-[#D1FAE5]' : 'text-[#4D645C]'
                                }`}
                              >
                                {camp.status}
                              </span>
                            </button>
                          );
                        })
                      )}
                    </div>
                    <div className="border-t border-[#E7EFEC] mt-1.5 pt-1.5">
                      <button
                        type="button"
                        onClick={() => {
                          setCampOpen(false);
                          onSelectNav('Campaigns');
                          if (isDrawer) onCloseMobile();
                        }}
                        className="w-full text-left px-2.5 py-1.5 rounded-[8px] text-xs font-bold text-[#C9401F] hover:bg-[#FEF3F0] flex items-center gap-1.5 transition cursor-pointer"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        <span>Quản lý chiến dịch...</span>
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Clean 3D Navigation List (No 01/02 numbers) */}
        <nav
          aria-label="Điều hướng module AuraAI"
          className="flex-1 overflow-y-auto px-2.5 py-2 space-y-3"
        >
          {groups.map((grp, gIdx) => {
            const items = navItems.filter((item) => item.group === grp.id);
            return (
              <div key={grp.id}>
                {!isCompact ? (
                  <div className="px-2.5 pb-1.5 pt-1 flex items-center gap-2">
                    <span className="text-[10px] font-mono font-bold text-[#4D645C] tracking-[0.06em] uppercase">
                      {grp.label}
                    </span>
                    <span className="flex-1 h-px bg-[#E3ECE9]" aria-hidden="true" />
                  </div>
                ) : (
                  gIdx > 0 && <div className="my-2 mx-2 h-px bg-[#E3ECE9]" aria-hidden="true" />
                )}

                <div className="space-y-1">
                  {items.map((tab) => {
                    const Icon = tab.icon;
                    const isActive = activeNav === tab.id;
                    const badge = renderBadge(tab);
                    return (
                      <button
                        key={tab.id}
                        type="button"
                        aria-label={tab.accessibleLabel}
                        aria-current={isActive ? 'page' : undefined}
                        title={isCompact ? tab.displayLabel : tab.description}
                        onClick={() => {
                          onSelectNav(tab.id);
                          if (isDrawer) onCloseMobile();
                        }}
                        className={`w-full flex items-center ${
                          isCompact ? 'justify-center px-0 py-2.5' : 'justify-between px-3 py-2.5'
                        } rounded-[10px] text-[13px] transition-all duration-150 cursor-pointer group ${
                          isActive
                            ? 'bg-gradient-to-b from-[#EB5A36] to-[#C9401F] text-white font-bold shadow-[0_6px_14px_-3px_rgba(201,64,31,0.4),inset_0_1px_0_rgba(255,255,255,0.34)]'
                            : 'text-[#273C34] hover:bg-white hover:text-[#12241F] hover:shadow-[0_2px_6px_-2px_rgba(15,36,30,0.08)] font-semibold'
                        }`}
                      >
                        <span className="flex items-center gap-2.5 min-w-0">
                          <Icon
                            aria-hidden="true"
                            className={`w-[17px] h-[17px] shrink-0 ${
                              isActive
                                ? 'text-white'
                                : 'text-[#4D645C] group-hover:text-[#0D7A5F]'
                            }`}
                            strokeWidth={isActive ? 2.25 : 1.9}
                          />
                          {!isCompact && (
                            <span aria-hidden="true" className="truncate">
                              {tab.displayLabel}
                            </span>
                          )}
                        </span>

                        {!isCompact && badge && (
                          <span
                            aria-hidden="true"
                            className={`font-mono text-[9.5px] font-bold px-2 py-0.5 rounded-[5px] shrink-0 ${
                              isActive
                                ? 'bg-black/15 text-white border border-white/20'
                                : badge === 'LIVE'
                                  ? 'bg-[#EAF5F0] text-[#0D7A5F] border border-[#B9DFD0]'
                                  : 'bg-[#EDF3F1] text-[#3B5048] border border-[#D4E0DC]'
                            }`}
                          >
                            {badge}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        {/* Bottom Progress & Engine Readout (No 01/08 numbers) */}
        <div className="p-3 border-t border-[#DCE5F5] shrink-0 space-y-2.5 bg-white/45">
          {!isCompact ? (
            <>
              <div className="grid grid-cols-8 gap-1 px-0.5" aria-hidden="true">
                {navItems.map((item, i) => (
                  <span
                    key={item.id}
                    className="h-1.5 rounded-full transition-colors duration-200"
                    style={{
                      backgroundColor:
                        i === activeIdx
                          ? '#EB5A36'
                          : i < activeIdx
                            ? '#0D7A5F'
                            : '#DCE5E1',
                    }}
                  />
                ))}
              </div>

              <button
                type="button"
                onClick={() => {
                  onSelectNav('Admin & System');
                  if (isDrawer) onCloseMobile();
                }}
                className="w-full flex items-center justify-between px-2.5 py-2 rounded-[9px] bg-white hover:bg-[#F5F9F8] border border-[#D4E0DC] shadow-[0_2px_6px_-2px_rgba(15,36,30,0.06)] text-[10.5px] font-mono transition cursor-pointer"
                title={
                  dbInfo?.pg_error
                    ? `${dbInfo.engine} — Lỗi PG: ${dbInfo.pg_error}`
                    : `Đang kết nối: ${dbInfo?.engine || 'Chưa kết nối'} (${dbInfo?.latency_ms ?? 0}ms)`
                }
              >
                <span className="flex items-center gap-1.5 text-[#192C25] font-semibold truncate">
                  <Database className="w-3.5 h-3.5 text-[#0D7A5F] shrink-0" />
                  <span className="truncate">
                    {dbInfo?.is_postgres ? 'PostgreSQL 16' : 'SQLite 3 Local'}
                  </span>
                </span>
                <span
                  className={`font-bold shrink-0 ml-1 ${
                    dbInfo?.status === 'offline'
                      ? 'text-[#BE123C]'
                      : dbInfo?.is_postgres
                        ? 'text-[#0D7A5F]'
                        : 'text-[#B45309]'
                  }`}
                >
                  {dbInfo?.status === 'offline'
                    ? 'OFF'
                    : `${dbInfo?.latency_ms ?? 0}ms`}
                </span>
              </button>
            </>
          ) : (
            <div className="flex flex-col items-center gap-2">
              <span
                className={`w-2.5 h-2.5 rounded-full ${
                  dbInfo?.status === 'offline'
                    ? 'bg-[#BE123C]'
                    : dbInfo?.is_postgres
                      ? 'bg-[#0D7A5F]'
                      : 'bg-[#B45309]'
                }`}
                title={dbInfo?.engine || 'DB'}
              />
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <>
      {/* Desktop Sticky Bright 3D Rail */}
      <aside
        className={`hidden lg:block shrink-0 sticky top-0 h-screen z-40 transition-[width] duration-200 ease-out ${
          collapsed ? 'w-[72px]' : 'w-[244px]'
        }`}
      >
        {sidebarContent(false)}
      </aside>

      {/* Mobile Slide-Over Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="aura-modal-backdrop fixed inset-0 bg-[#0F241E]/40 backdrop-blur-[2px]"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative w-[268px] max-w-[85vw] h-full z-10 shadow-2xl">
            {sidebarContent(true)}
          </aside>
        </div>
      )}
    </>
  );
}
