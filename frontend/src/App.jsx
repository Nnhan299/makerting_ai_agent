import React, { useState, useEffect, useRef } from 'react';
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Plus,
  Settings,
  LogOut,
  Menu,
  Radar,
  FolderKanban,
  Wand2,
  ShieldCheck,
  CalendarDays,
  BarChart3,
  Film,
  Settings2,
} from 'lucide-react';

import Login from './pages/Login';
import Sidebar from './components/Sidebar';
import { DesktopWindowControls, DesktopTopDragOverlay, callDesktopNative } from './components/DesktopTitlebar';
import StudioCanvas from './pages/StudioCanvas';
import Campaigns from './pages/Campaigns';
import BrandRules from './pages/BrandRules';
import CalendarReview from './pages/CalendarReview';
import AdminPortal from './pages/AdminPortal';
import MarketAnalysis from './pages/MarketAnalysis';
import PerformanceControl from './pages/PerformanceControl';
import VideoStudio from './pages/VideoStudio';

import {
  fetchHealth,
  fetchCampaigns,
  fetchPosts,
  fetchUsers,
  createCampaignApi,
  deleteCampaignApi,
  updateCampaignApi,
  updatePostApi,
} from './api';

const NAV_TAB_LIST = [
  {
    id: 'Market Analysis',
    displayLabel: 'Phân tích',
    accessibleLabel: 'Phân tích',
    code: 'MARKET INTEL',
    swatch: '#0D7A5F',
    group: 'strategy',
    description: 'Nghiên cứu thị trường 360°, SWOT & đối thủ',
    icon: Radar,
  },
  {
    id: 'Campaigns',
    displayLabel: 'Chiến dịch',
    accessibleLabel: 'Chiến dịch',
    code: 'CAMPAIGNS',
    swatch: '#10B981',
    group: 'strategy',
    description: 'Danh sách & trình tạo chiến dịch 9 bước',
    icon: FolderKanban,
  },
  {
    id: 'AI Pipeline',
    displayLabel: 'AI Studio',
    accessibleLabel: 'AI Studio',
    code: 'AI STUDIO',
    swatch: '#EB5A36',
    group: 'studio',
    description: 'Biên tập bài viết, tạo ảnh & Reflection Loop',
    icon: Wand2,
  },
  {
    id: 'Brand Rules',
    displayLabel: 'Quy tắc',
    accessibleLabel: 'Quy tắc',
    code: 'BRAND RULES',
    swatch: '#D97706',
    group: 'studio',
    description: 'Bộ luật thương hiệu, từ cấm & kiểm tra nhanh',
    icon: ShieldCheck,
  },
  {
    id: 'Video Studio',
    displayLabel: 'Video',
    accessibleLabel: '🎬 Video',
    code: 'VIDEO STUDIO',
    swatch: '#EA580C',
    group: 'studio',
    description: 'Dựng video ngắn 9:16 & kiểm duyệt KOC',
    icon: Film,
  },
  {
    id: 'Calendar & Review',
    displayLabel: 'Lịch đăng',
    accessibleLabel: 'Lịch đăng',
    code: 'CALENDAR',
    swatch: '#2563EB',
    group: 'delivery',
    description: 'Lịch phát hành đa kênh & phê duyệt bài viết',
    icon: CalendarDays,
  },
  {
    id: 'Performance & Control',
    displayLabel: 'Hiệu suất',
    accessibleLabel: 'Hiệu suất',
    code: 'ANALYTICS',
    swatch: '#0D9488',
    group: 'delivery',
    description: 'Đo lường ROAS, CTR, nhập CSV & đồng bộ số liệu',
    icon: BarChart3,
  },
  {
    id: 'Admin & System',
    displayLabel: 'Quản trị',
    accessibleLabel: 'Quản trị',
    code: 'ADMIN OS',
    swatch: '#0D7A5F',
    group: 'delivery',
    description: 'Phân quyền RBAC, API Keys, kênh & CSDL',
    icon: Settings2,
  },
];

export default function App() {
  const [isDesktopApp, setIsDesktopApp] = useState(() => {
    if (typeof window === 'undefined') return false;
    try {
      const qs = new URLSearchParams(window.location.search);
      return Boolean(window.pywebview) || qs.get('desktop') === '1';
    } catch {
      return false;
    }
  });
  const [activeNav, setActiveNavState] = useState('AI Pipeline');
  const [navDirection, setNavDirection] = useState('right');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const setActiveNav = (nextTab) => {
    setActiveNavState((prevTab) => {
      if (prevTab !== nextTab) {
        const prevIdx = NAV_TAB_LIST.findIndex((t) => t.id === prevTab);
        const nextIdx = NAV_TAB_LIST.findIndex((t) => t.id === nextTab);
        setNavDirection(nextIdx >= prevIdx ? 'right' : 'left');
      }
      return nextTab;
    });
  };

  const [isApproved, setIsApproved] = useState(false);
  const [projectDropdownOpen, setProjectDropdownOpen] = useState(false);
  const [userDropdownOpen, setUserDropdownOpen] = useState(false);
  const [dbInfo, setDbInfo] = useState({
    engine: 'Đang kiểm tra DB...',
    status: 'connecting',
    is_postgres: false,
    latency_ms: 0,
    pg_error: null,
  });

  const projectMenuRef = useRef(null);
  const userMenuRef = useRef(null);

  useEffect(() => {
    if (!projectDropdownOpen && !userDropdownOpen) return;
    const onOutside = (e) => {
      if (projectMenuRef.current && !projectMenuRef.current.contains(e.target)) {
        setProjectDropdownOpen(false);
      }
      if (userMenuRef.current && !userMenuRef.current.contains(e.target)) {
        setUserDropdownOpen(false);
      }
    };
    window.addEventListener('mousedown', onOutside);
    return () => window.removeEventListener('mousedown', onOutside);
  }, [projectDropdownOpen, userDropdownOpen]);

  // User Accounts & Authentication State
  const defaultUsers = [
    {
      id: 2,
      username: 'nhan',
      name: 'Nguyễn Hoàng Nhân (Lead)',
      initials: 'NH',
      email: 'nhan_2251220268@dau.edu.vn',
      role: 'Marketing Lead',
      status: 'Active',
    },
    {
      id: 1,
      username: 'admin',
      name: 'Quản trị viên Hệ thống',
      initials: 'QT',
      email: 'admin@marketing.ai',
      role: 'Admin',
      status: 'Active',
    },
    {
      id: 3,
      username: 'creator',
      name: 'Trần Thị Mai (Creator)',
      initials: 'TT',
      email: 'mai.tran@marketing.ai',
      role: 'Content Creator',
      status: 'Active',
    },
  ];

  const [users, setUsers] = useState(defaultUsers);
  const [currentUser, setCurrentUser] = useState(() => {
    try {
      const saved = localStorage.getItem('aura_active_user');
      if (saved) return JSON.parse(saved);
    } catch (e) {}
    return defaultUsers[0];
  });

  // Authentication Session State (yêu cầu đồng thời user và JWT token thật)
  const [isAuthenticated, setIsAuthenticated] = useState(() => {
    try {
      const saved = localStorage.getItem('aura_active_user');
      const tok = localStorage.getItem('aura_token');
      return !!(saved && tok && tok !== 'demo_token');
    } catch (e) {
      return false;
    }
  });

  const handleLoginSuccess = (user) => {
    setCurrentUser(user);
    setIsAuthenticated(true);
    try {
      localStorage.setItem('aura_active_user', JSON.stringify(user));
    } catch (e) {}
  };

  const handleLogout = async () => {
    try {
      await fetch('/api/auth/logout', { method: 'POST', credentials: 'include' }).catch(() => {});
      localStorage.removeItem('aura_active_user');
      localStorage.removeItem('aura_token');
    } catch (e) {}
    setIsAuthenticated(false);
    setUserDropdownOpen(false);
  };

  useEffect(() => {
    const onUnauthorized = () => {
      try {
        localStorage.removeItem('aura_active_user');
        localStorage.removeItem('aura_token');
      } catch (e) {}
      setIsAuthenticated(false);
    };
    window.addEventListener('aura:unauthorized', onUnauthorized);
    return () => window.removeEventListener('aura:unauthorized', onUnauthorized);
  }, []);

  // Global campaigns & posts list (100% populated from Database/API — no hardcoded sample rows)
  const [campaigns, setCampaigns] = useState([]);
  const [currentCampaign, setCurrentCampaign] = useState(null);
  const [linkedMarketReportId, setLinkedMarketReportId] = useState(null);
  const [posts, setPosts] = useState([]);

  const refreshPostsFromDb = async () => {
    const remotePosts = await fetchPosts();
    if (Array.isArray(remotePosts)) {
      setPosts(
        remotePosts.map((p) => {
          const dtStr = p.scheduled_date || '';
          const dayNum =
            dtStr && /^\d{4}-\d{2}-\d{2}/.test(dtStr) ? parseInt(dtStr.slice(8, 10), 10) : null;
          return {
            ...p,
            day: dayNum,
            date_str: dtStr ? `Ngày ${dtStr}` : 'Chưa lên lịch',
            copy: p.content || '',
          };
        })
      );
    }
  };

  // Load live data from PostgreSQL / SQLite on mount
  useEffect(() => {
    async function loadData() {
      const health = await fetchHealth();
      if (health) {
        setDbInfo({
          engine: health.engine || (health.is_postgres ? 'PostgreSQL 16' : 'SQLite 3 Fallback'),
          status: health.status || 'offline',
          is_postgres: Boolean(health.is_postgres),
          latency_ms: health.latency_ms ?? 0,
          pg_error: health.pg_error || null,
        });
      }

      const remoteCamps = await fetchCampaigns();
      if (Array.isArray(remoteCamps)) {
        setCampaigns(remoteCamps);
        if (remoteCamps.length > 0) {
          setCurrentCampaign((prev) =>
            prev && remoteCamps.some((c) => c.id === prev.id) ? prev : remoteCamps[0]
          );
        } else {
          setCurrentCampaign(null);
        }
      }

      await refreshPostsFromDb();

      const remoteUsers = await fetchUsers();
      if (Array.isArray(remoteUsers) && remoteUsers.length > 0) {
        setUsers(remoteUsers);
        setCurrentUser((prev) => {
          const found = remoteUsers.find(
            (u) => u.id === prev.id || u.username === prev.username
          );
          return found || remoteUsers[0];
        });
      }
    }

    loadData();
  }, [isAuthenticated]);

  const syncPostStatusInState = (postId, nextStatus) => {
    if (!postId || !nextStatus) return;
    setIsApproved(nextStatus === 'Approved' || nextStatus === 'Published');
    setPosts((prev) =>
      prev.map((p) => (Number(p.id) === Number(postId) ? { ...p, status: nextStatus } : p))
    );
  };

  const handleApprovePost = async (postId, nextStatus = 'Approved') => {
    if (!postId) {
      return {
        success: false,
        error: true,
        detail: 'Chưa xác định bài viết cần cập nhật trạng thái.',
      };
    }
    const res = await updatePostApi(postId, { status: nextStatus });
    if (res && res.success !== false && !res.error) {
      syncPostStatusInState(postId, nextStatus);
      return { ...res, success: true, status: nextStatus };
    }
    return (
      res || {
        success: false,
        error: true,
        detail: 'Không thể cập nhật trạng thái bài viết trong DB.',
      }
    );
  };

  const handleCreateCampaign = async (newCampData) => {
    const res = await createCampaignApi({
      name: newCampData.name,
      product_name: newCampData.product_name || newCampData.name,
      target_audience: newCampData.target_audience || '',
      budget: newCampData.budget || '$15,000 USD',
      channels: Array.isArray(newCampData.channels)
        ? newCampData.channels.join(', ')
        : newCampData.channels,
      start_date: newCampData.start_date,
      end_date: newCampData.end_date,
    });

    const updated = await fetchCampaigns();
    if (updated && updated.length > 0) {
      setCampaigns(updated);
    }
    return res;
  };

  const handleDeleteCampaign = async (id) => {
    await deleteCampaignApi(id);
    const updated = await fetchCampaigns();
    if (updated) {
      setCampaigns(updated);
      if (currentCampaign?.id === id && updated.length > 0) {
        setCurrentCampaign(updated[0]);
      } else if (updated.length === 0) {
        setCurrentCampaign(null);
      }
    }
  };

  const handleUpdateCampaign = async (id, data) => {
    await updateCampaignApi(id, data);
    const updated = await fetchCampaigns();
    if (updated && updated.length > 0) {
      setCampaigns(updated);
      const updatedCamp = updated.find((c) => c.id === id);
      if (updatedCamp) setCurrentCampaign(updatedCamp);
    }
  };

  useEffect(() => {
    const onPywebviewReady = () => setIsDesktopApp(true);
    window.addEventListener('pywebviewready', onPywebviewReady);
    return () => window.removeEventListener('pywebviewready', onPywebviewReady);
  }, []);

  // Unauthenticated Enterprise Login Screen
  if (!isAuthenticated) {
    return (
      <div className="min-h-screen relative aura-app-enter">
        {isDesktopApp && (
          <>
            <DesktopTopDragOverlay />
            <DesktopWindowControls dbInfo={dbInfo} variant="floating" />
          </>
        )}
        <Login onLoginSuccess={handleLoginSuccess} />
      </div>
    );
  }

  const activeTabMeta = NAV_TAB_LIST.find((t) => t.id === activeNav) || NAV_TAB_LIST[2];
  const activeTabIndex = NAV_TAB_LIST.findIndex((t) => t.id === activeNav);

  const handleStepNav = (delta) => {
    const nextIndex = (activeTabIndex + delta + NAV_TAB_LIST.length) % NAV_TAB_LIST.length;
    setActiveNav(NAV_TAB_LIST[nextIndex].id);
  };

  const userRoleColor =
    currentUser?.role === 'Admin' || currentUser?.role === 'System Admin'
      ? 'bg-[#C43E1F]'
      : currentUser?.role === 'Marketing Lead'
        ? 'bg-[#4F6BFF]'
        : 'bg-[#10B981]';

  return (
    <div className="min-h-screen bg-[url('/bg-pastel.png')] bg-cover bg-center bg-fixed text-[#1E293B] font-sans flex aura-app-enter">
      {/* 1. PERSISTENT BOTANICAL FOREST PIPELINE RAIL */}
      <Sidebar
        navItems={NAV_TAB_LIST}
        activeNav={activeNav}
        onSelectNav={setActiveNav}
        campaigns={campaigns}
        currentCampaign={currentCampaign}
        onSelectCampaign={setCurrentCampaign}
        postsCount={posts.length}
        dbInfo={dbInfo}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      {/* 2. RIGHT WORKSPACE COLUMN */}
      <div className="flex-1 min-w-0 flex flex-col min-h-screen">
        {/* SLIM CONTEXT HEADER BAR */}
        <header className="sticky top-0 z-30 bg-gradient-to-r from-[#F6F9FF]/95 via-[#F9F5FF]/95 to-[#F2FBF7]/95 backdrop-blur-sm border-b border-[#D6E0F2] shadow-[0_2px_12px_-4px_rgba(59,130,246,0.09)] shrink-0">
          <div
            className="h-[3px] w-full transition-colors duration-200"
            style={{ backgroundColor: activeTabMeta.swatch }}
            aria-hidden="true"
          />
          <div className="h-[54px] px-4 lg:px-6 flex items-center justify-between gap-3">
            {/* Left: Mobile Drawer Toggle + Stage Swatch Code + Active Campaign Switcher */}
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                aria-label="Mở menu điều hướng"
                className="lg:hidden p-2 rounded-[8px] bg-gradient-to-b from-[#128F70] to-[#0D7A5F] text-white shadow-sm transition cursor-pointer shrink-0"
              >
                <Menu className="w-4 h-4" />
              </button>

              <span className="hidden sm:inline-flex items-center gap-1.5 font-mono text-[10.5px] font-bold tracking-[0.04em] bg-[#EAF5F0] text-[#0D7A5F] border border-[#BCE2D2] px-2.5 py-1 rounded-[7px] shadow-[0_1px_2px_rgba(13,122,95,0.08)] shrink-0">
                <span
                  className="w-1.5 h-1.5 rounded-full"
                  style={{ backgroundColor: activeTabMeta.swatch }}
                />
                <span>{activeTabMeta.code}</span>
              </span>

              <div className="min-w-0 hidden md:flex items-center gap-2.5">
                {currentCampaign?.name ? (
                  <>
                    <span className="text-[14px] font-extrabold text-[#12241F] tracking-tight truncate max-w-[260px] xl:max-w-[360px]">
                      {currentCampaign.name}
                    </span>
                    <span className="text-[#B8C5BE] hidden xl:inline" aria-hidden="true">/</span>
                    <span className="text-[12px] font-medium text-[#4D645C] truncate hidden xl:inline max-w-[260px]">
                      {activeTabMeta.description}
                    </span>
                  </>
                ) : (
                  <span className="text-[13.5px] font-bold text-[#12241F] truncate leading-tight">
                    {activeTabMeta.description}
                  </span>
                )}
              </div>

              {/* Compact Campaign Switcher (shown on mobile or when sidebar is collapsed) */}
              <div
                className={`relative ${sidebarCollapsed ? 'block' : 'lg:hidden'}`}
                ref={projectMenuRef}
              >
                <button
                  type="button"
                  onClick={() => setProjectDropdownOpen((v) => !v)}
                  className="flex items-center gap-1.5 bg-[#F5F8F6] hover:bg-[#EBF0ED] border border-[#CFD9D3] px-2.5 py-1.5 rounded-[7px] text-xs font-semibold text-[#192C25] cursor-pointer transition"
                >
                  <span className="w-2 h-2 rounded-full bg-[#0D7A5F] shrink-0" />
                  <span className="max-w-[130px] truncate">
                    {currentCampaign?.name || 'Chưa chọn chiến dịch'}
                  </span>
                  <ChevronDown className="w-3 h-3 text-[#546A61]" />
                </button>

                {projectDropdownOpen && (
                  <div className="aura-pop-in absolute left-0 top-full mt-1.5 w-64 bg-gradient-to-b from-[#FFFFFF] to-[#F4F7FF] rounded-[12px] shadow-[0_14px_32px_-6px_rgba(79,107,255,0.18)] border border-[#D4E0F5] overflow-hidden z-50">
                    <div className="h-[3px] bg-gradient-to-r from-[#5B7CFA] via-[#A78BFA] to-[#34D399]" aria-hidden="true" />
                    <div className="p-1.5">
                      <div className="text-[10px] font-mono text-[#546A61] font-bold uppercase px-2.5 py-1 flex justify-between items-center">
                        <span>DỰ ÁN HIỆN CÓ</span>
                        <span className="text-[#0D7A5F] font-bold">Active</span>
                      </div>
                      <div className="space-y-0.5 mt-0.5 max-h-56 overflow-y-auto">
                        {campaigns.map((camp) => (
                          <button
                            key={camp.id}
                            type="button"
                            onClick={() => {
                              setCurrentCampaign(camp);
                              setProjectDropdownOpen(false);
                            }}
                            className={`w-full text-left px-2.5 py-1.5 rounded-[7px] text-xs font-medium flex items-center justify-between transition cursor-pointer ${
                              currentCampaign?.id === camp.id
                                ? 'bg-gradient-to-r from-[#5B7CFA] to-[#4361EE] text-white font-bold shadow-xs'
                                : 'text-[#273C34] hover:bg-[#EAF1FF]'
                            }`}
                          >
                            <span className="truncate">{camp.name}</span>
                            <span
                              className={`text-[10px] font-mono shrink-0 ml-2 ${
                                currentCampaign?.id === camp.id
                                  ? 'text-[#A8CFC1]'
                                  : 'text-[#677E76]'
                              }`}
                            >
                              {camp.status}
                            </span>
                          </button>
                        ))}
                      </div>
                      <div className="border-t border-[#E4EBE7] mt-1 pt-1">
                        <button
                          type="button"
                          onClick={() => {
                            setProjectDropdownOpen(false);
                            setActiveNav('Campaigns');
                          }}
                          className="w-full text-left px-2.5 py-1.5 rounded-[7px] text-xs font-bold text-[#C43E1F] hover:bg-[#FEF3F0] flex items-center gap-1.5 transition cursor-pointer"
                        >
                          <Plus className="w-3 h-3" />
                          <span>Quản lý chiến dịch...</span>
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Desktop Frameless Window Drag Spacer */}
            {isDesktopApp && (
              <div
                onDoubleClick={() => callDesktopNative('toggle_maximize')}
                className="pywebview-drag-region flex-1 self-stretch min-w-[24px]"
                aria-hidden="true"
              />
            )}

            {/* Right: Sequential Stepper, Live DB Sync Badge, User Profile & Window Controls */}
            <div className="flex items-center gap-2 shrink-0">
              {/* Quick Stepper between modules */}
              <div className="hidden xl:flex items-center border border-[#D4E0DC] rounded-[8px] bg-white shadow-[0_1px_3px_rgba(15,36,30,0.05)] overflow-hidden">
                <button
                  type="button"
                  onClick={() => handleStepNav(-1)}
                  title="Chặng trước"
                  aria-label="Chuyển chặng trước"
                  className="p-1.5 text-[#3B5048] hover:text-[#12241F] hover:bg-[#EEF5F2] transition cursor-pointer"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                </button>
                <span className="w-px h-4 bg-[#DCE5E1]" aria-hidden="true" />
                <button
                  type="button"
                  onClick={() => handleStepNav(1)}
                  title="Chặng tiếp theo"
                  aria-label="Chuyển chặng tiếp theo"
                  className="p-1.5 text-[#3B5048] hover:text-[#12241F] hover:bg-[#EEF5F2] transition cursor-pointer"
                >
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>

              {/* Live Database Sync Badge */}
              <button
                type="button"
                onClick={() => setActiveNav('Admin & System')}
                className={`hidden sm:inline-flex items-center gap-1.5 border px-2.5 py-1.5 rounded-[7px] text-[11px] font-mono font-semibold select-none cursor-pointer transition ${
                  dbInfo?.status === 'offline'
                    ? 'bg-[#FDF0F3] border-[#F5C2CE] text-[#9F1239]'
                    : dbInfo?.is_postgres
                      ? 'bg-[#EAF5F0] border-[#B9DFD0] text-[#095C47] hover:bg-[#DCF0E7]'
                      : 'bg-[#FEF5E6] border-[#F2D09B] text-[#8A3F06] hover:bg-[#FCEBD0]'
                }`}
                title={
                  dbInfo?.pg_error
                    ? `${dbInfo.engine} — Lỗi PG: ${dbInfo.pg_error} (Nhấn để cấu hình DB)`
                    : `Đang kết nối: ${dbInfo?.engine || 'Chưa kết nối'} (${dbInfo?.latency_ms ?? 0}ms)`
                }
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    dbInfo?.status === 'offline'
                      ? 'bg-[#BE123C]'
                      : dbInfo?.is_postgres
                        ? 'bg-[#0D7A5F]'
                        : 'bg-[#B45309]'
                  }`}
                />
                <span>
                  {dbInfo?.status === 'offline'
                    ? 'DB Offline'
                    : dbInfo?.is_postgres
                      ? 'PostgreSQL Live'
                      : 'SQLite Local'}
                </span>
              </button>

              {/* User Profile Dropdown (keeps button[title^='Tài khoản:'] inside <header>) */}
              <div className="relative" ref={userMenuRef}>
                <button
                  type="button"
                  onClick={() => setUserDropdownOpen((v) => !v)}
                  className="flex items-center gap-2 pl-1 pr-2.5 py-1 rounded-[8px] border border-[#D3DCD7] bg-[#F7F9F8] hover:bg-[#EBF0ED] hover:border-[#B8C5BE] transition cursor-pointer"
                  title={`Tài khoản: ${currentUser?.name} (${currentUser?.role})`}
                >
                  <span
                    className={`w-6 h-6 rounded-[6px] flex items-center justify-center text-white font-mono font-bold text-[10.5px] shrink-0 ${userRoleColor}`}
                  >
                    {currentUser?.initials || (currentUser?.name || 'NH').slice(0, 2).toUpperCase()}
                  </span>
                  <span className="hidden md:flex flex-col text-left leading-none">
                    <span className="text-[11.5px] font-bold text-[#12241F] max-w-[120px] truncate">
                      {currentUser?.name?.split(' (')[0] || currentUser?.username}
                    </span>
                    <span className="text-[9.5px] font-mono text-[#546A61] mt-0.5">
                      {currentUser?.role}
                    </span>
                  </span>
                  <ChevronDown className="w-3 h-3 text-[#546A61] hidden md:block" />
                </button>

                {userDropdownOpen && (
                  <div className="aura-pop-in absolute right-0 top-full mt-2 w-72 bg-white rounded-[12px] shadow-[0_18px_40px_-10px_rgba(14,37,31,0.22)] border border-[#C5D1CB] overflow-hidden z-50 text-xs">
                    <div className="h-[4px] swatch-band-spectrum" aria-hidden="true" />
                    <div className="p-3">
                      {/* Active User Summary */}
                      <div className="p-3 bg-gradient-to-br from-[#DBEAFE] via-[#EDE9FE] to-[#D1FAE5] text-[#0F172A] rounded-[10px] border border-[#BFDBFE] flex items-start gap-3">
                        <div
                          className={`w-10 h-10 rounded-[8px] flex items-center justify-center text-white font-bold font-mono text-sm shrink-0 shadow-xs ${
                            currentUser?.role === 'Admin' || currentUser?.role === 'System Admin'
                              ? 'bg-[#FF6B4A]'
                              : 'bg-[#10B981]'
                          }`}
                        >
                          {currentUser?.initials ||
                            (currentUser?.name || 'NH').slice(0, 2).toUpperCase()}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="font-bold text-[#0F172A] text-sm truncate">
                            {currentUser?.name}
                          </div>
                          <div className="text-[11px] text-[#475569] font-mono truncate">
                            {currentUser?.email}
                          </div>
                          <div className="flex items-center gap-1.5 mt-1.5">
                            <span className="px-2 py-0.5 rounded-[5px] bg-white/85 border border-[#C7D2FE] text-[#3730A3] font-mono font-bold text-[10px]">
                              {currentUser?.role}
                            </span>
                            <span className="text-[10px] text-[#047857] font-mono font-bold flex items-center gap-1">
                              <span className="w-1.5 h-1.5 rounded-full bg-[#10B981]" /> Online
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="pt-2.5 space-y-1">
                        <button
                          type="button"
                          onClick={() => {
                            setUserDropdownOpen(false);
                            setActiveNav('Admin & System');
                          }}
                          className="w-full text-left px-2.5 py-2 rounded-[8px] hover:bg-[#EEF2EF] flex items-center justify-between text-[#192C25] cursor-pointer transition"
                        >
                          <span className="flex items-center gap-2">
                            <Settings className="w-3.5 h-3.5 text-[#546A61]" />
                            <span className="font-semibold">Quản lý hệ thống &amp; Phân quyền</span>
                          </span>
                          <span className="text-[10px] font-mono text-[#677E76]">&rarr;</span>
                        </button>

                        <div className="px-2.5 py-2 text-[11px] text-[#546A61] font-mono flex items-center justify-between border-t border-dashed border-[#D3DCD7]">
                          <span>Cơ sở dữ liệu:</span>
                          <strong className="text-[#0D7A5F] font-bold">
                            {dbInfo?.engine || 'PostgreSQL 16'}
                          </strong>
                        </div>

                        <div className="pt-1 border-t border-[#E4EBE7]">
                          <button
                            type="button"
                            onClick={handleLogout}
                            className="w-full text-left px-3 py-2 rounded-[8px] bg-[#FDF0F3] hover:bg-[#FCE1E7] text-[#9F1239] font-bold flex items-center justify-between border border-[#F5C2CE] transition cursor-pointer"
                          >
                            <span className="flex items-center gap-2">
                              <LogOut className="w-3.5 h-3.5 text-[#BE123C]" />
                              <span>Đăng xuất (Sign out)</span>
                            </span>
                            <span className="text-[10px] font-mono text-[#BE123C] font-bold">
                              &rarr;
                            </span>
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {isDesktopApp && (
                <DesktopWindowControls
                  dbInfo={dbInfo}
                  onOpenAdmin={() => setActiveNav('Admin & System')}
                  variant="header"
                />
              )}
            </div>
          </div>
        </header>

        {/* DYNAMIC WORKSPACE STAGE WITH DIRECTIONAL TRANSITION */}
        <main className="flex-1 aura-workspace-stage p-4 lg:p-6 max-w-[1640px] w-full mx-auto overflow-x-clip">
          <div
            key={activeNav}
            className={navDirection === 'left' ? 'aura-tab-enter-left' : 'aura-tab-enter-right'}
          >
            {activeNav === 'Market Analysis' && (
              <MarketAnalysis
                currentCampaign={currentCampaign}
                currentUser={currentUser}
                onSendToCampaignBuilder={(reportId) => {
                  setLinkedMarketReportId(reportId);
                  setActiveNav('Campaigns');
                  window.scrollTo({ top: 0, behavior: 'auto' });
                }}
              />
            )}

            {activeNav === 'AI Pipeline' && (
              <StudioCanvas
                currentCampaign={currentCampaign}
                onApprovePost={handleApprovePost}
                onSyncPostStatus={syncPostStatusInState}
                isApproved={isApproved}
                setIsApproved={setIsApproved}
                onNavigateToCalendar={() => setActiveNav('Calendar & Review')}
              />
            )}

            {activeNav === 'Campaigns' && (
              <Campaigns
                campaigns={campaigns}
                setCampaigns={setCampaigns}
                currentUser={currentUser}
                linkedMarketReportId={linkedMarketReportId}
                onClearLinkedMarketReport={() => setLinkedMarketReportId(null)}
                onSelectCampaign={(camp) => {
                  setCurrentCampaign(camp);
                }}
                onRefreshCampaigns={async () => {
                  const updated = await fetchCampaigns();
                  if (updated && updated.length > 0) setCampaigns(updated);
                }}
                onNavigateToStudio={() => setActiveNav('AI Pipeline')}
                onNavigateToCalendar={() => setActiveNav('Calendar & Review')}
                onApiCreate={handleCreateCampaign}
                onApiDelete={handleDeleteCampaign}
                onApiUpdate={handleUpdateCampaign}
              />
            )}

            {activeNav === 'Brand Rules' && <BrandRules currentUser={currentUser} />}

            {activeNav === 'Calendar & Review' && (
              <CalendarReview
                posts={posts}
                setPosts={setPosts}
                currentCampaign={currentCampaign}
                onNavigateToStudio={() => setActiveNav('AI Pipeline')}
              />
            )}

            {activeNav === 'Performance & Control' && (
              <PerformanceControl
                campaigns={campaigns}
                posts={posts}
                onRefreshPosts={refreshPostsFromDb}
              />
            )}

            {activeNav === 'Video Studio' && (
              <VideoStudio currentCampaign={currentCampaign} posts={posts} />
            )}

            {activeNav === 'Admin & System' && <AdminPortal currentUser={currentUser} />}
          </div>
        </main>

        {/* COMPACT SWATCH SPEC STATUS FOOTER */}
        <footer className="bg-gradient-to-r from-[#F4F7FF] via-[#F8F5FF] to-[#F1FBF7] border-t border-[#D6E0F2] px-4 lg:px-6 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-[#4D645C] shrink-0">
          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
            <span className="inline-flex items-center gap-1 mr-1" aria-hidden="true">
              <span className="w-2 h-2 rounded-[2px] bg-[#5B7CFA]" />
              <span className="w-2 h-2 rounded-[2px] bg-[#0D7A5F]" />
              <span className="w-2 h-2 rounded-[2px] bg-[#D94826]" />
              <span className="w-2 h-2 rounded-[2px] bg-[#D99B26]" />
            </span>
            <span className="font-semibold text-[#192C25]">Aura Marketing Engine v3.0</span>
            <span className="text-[#9AB0A6]">·</span>
            <span className="text-[#0D7A5F] font-bold">System Operational</span>
            <span className="text-[#9AB0A6]">·</span>
            <span className="text-[#14332B] font-bold">
              DB Synced ({dbInfo?.engine || 'PostgreSQL 16'})
            </span>
          </div>
          <div className="text-[11px] font-mono text-[#5B7269]">
            © 2026 Aura AI Inc. All rights reserved.
          </div>
        </footer>
      </div>
    </div>
  );
}
