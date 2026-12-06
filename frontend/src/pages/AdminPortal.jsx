import React, { useState, useEffect } from 'react';
import {
  Settings,
  Key,
  Users,
  Database,
  Activity,
  Cpu,
  RefreshCw,
  Save,
  Lock,
  Plus,
  Trash2,
  Check,
  Search,
  ShieldCheck,
  FileSpreadsheet,
  AlertCircle,
  ExternalLink,
  Sliders,
  CheckCircle2
} from 'lucide-react';

import { fetchUsers, fetchStats, fetchApiKeysConfig, createUserApi, deleteUserApi, saveApiKeysApi, clearCacheApi, fetchChannelsStatus, saveChannelConfigApi, testChannelConnectionApi, fetchDatabaseConfig, testDatabaseConfigApi, saveDatabaseConfigApi } from '../api';

export default function AdminPortal({ currentUser }) {
  const [activeTab, setActiveTab] = useState('users');
  const [apiKeySaved, setApiKeySaved] = useState(false);
  const [cacheCleared, setCacheCleared] = useState(false);
  const [showAddUserModal, setShowAddUserModal] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');

  // Form states (không lưu hoặc gán sẵn API key bí mật ở Frontend)
  const [geminiKey, setGeminiKey] = useState('');
  const [keyConfigStatus, setKeyConfigStatus] = useState(null);
  const [channelsStatus, setChannelsStatus] = useState(null);
  const [channelForm, setChannelForm] = useState({
    fb_page_id: '',
    fb_page_access_token: '',
    wp_site_url: '',
    wp_username: '',
    wp_app_password: '',
    webhook_publish_url: '',
    webhook_secret: '',
  });
  const [channelTestMsg, setChannelTestMsg] = useState(null);
  const [testingChannel, setTestingChannel] = useState(null);
  const [adminActionMsg, setAdminActionMsg] = useState(null);

  // Trạng thái & cấu hình kết nối Database (PostgreSQL / SQLite)
  const [dbConfig, setDbConfig] = useState(null);
  const [dbForm, setDbForm] = useState({
    pg_host: 'localhost',
    pg_port: 5432,
    pg_db: 'marketing_ai',
    pg_user: 'postgres',
    pg_password: '',
    force_sqlite: false,
  });
  const [dbActionMsg, setDbActionMsg] = useState(null);
  const [dbBusy, setDbBusy] = useState(false);

  const [systemStats, setSystemStats] = useState(null);
  const [users, setUsers] = useState([]);

  const [newUser, setNewUser] = useState({
    username: '',
    name: '',
    email: '',
    password: '',
    role: 'Content Creator'
  });

  // Fetch users, real system stats, masked key configuration & channel publisher status from DB/backend
  useEffect(() => {
    async function loadAdminData() {
      const [dbUsers, dbStats, dbKeyCfg, dbChannels, dbCfg] = await Promise.all([
        fetchUsers(),
        fetchStats(),
        fetchApiKeysConfig(),
        fetchChannelsStatus(),
        fetchDatabaseConfig(),
      ]);
      if (Array.isArray(dbUsers)) {
        setUsers(dbUsers.map(u => ({
          ...u,
          initials: (u.name || u.username || 'U').split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase(),
          status: u.status || 'Active',
          last_login: u.last_login || 'Chưa đăng nhập',
          two_fa: Boolean(u.two_fa)
        })));
      }
      if (dbStats) {
        setSystemStats(dbStats);
      }
      if (dbKeyCfg) {
        setKeyConfigStatus(dbKeyCfg);
      }
      if (dbChannels) {
        setChannelsStatus(dbChannels);
      }
      if (dbCfg) {
        setDbConfig(dbCfg);
        setDbForm(prev => ({
          ...prev,
          pg_host: dbCfg.pg_host || 'localhost',
          pg_port: dbCfg.pg_port || 5432,
          pg_db: dbCfg.pg_db || 'marketing_ai',
          pg_user: dbCfg.pg_user || 'postgres',
          force_sqlite: Boolean(dbCfg.force_sqlite),
        }));
      }
    }
    loadAdminData();
  }, []);

  const handleSaveKeys = async (e) => {
    e.preventDefault();
    setAdminActionMsg(null);
    const res = await saveApiKeysApi(
      { gemini_api_key: geminiKey },
      currentUser?.role || ''
    );
    if (res?.error) {
      setAdminActionMsg({ type: 'err', text: res.detail || 'Không lưu được cấu hình khóa API.' });
      return;
    }
    setApiKeySaved(true);
    setGeminiKey('');
    const refreshed = await fetchApiKeysConfig();
    if (refreshed) setKeyConfigStatus(refreshed);
    setTimeout(() => setApiKeySaved(false), 3000);
  };

  const handleClearCache = async () => {
    setAdminActionMsg(null);
    const res = await clearCacheApi(currentUser?.role || '');
    if (res?.error) {
      setAdminActionMsg({ type: 'err', text: res.detail || 'Không đủ quyền xóa cache.' });
      return;
    }
    setCacheCleared(true);
    setTimeout(() => setCacheCleared(false), 2500);
  };

  const handleAddUser = async (e) => {
    e.preventDefault();
    setAdminActionMsg(null);
    if (!newUser.username.trim() || !newUser.name.trim()) return;
    if (!newUser.password || newUser.password.trim().length < 6) {
      setAdminActionMsg({ type: 'err', text: 'Mật khẩu tài khoản mới phải có tối thiểu 6 ký tự.' });
      return;
    }

    const res = await createUserApi({
      username: newUser.username.trim(),
      name: newUser.name.trim(),
      email: (newUser.email || '').trim() || `${newUser.username.trim()}@aura.ai`,
      role: newUser.role,
      password: newUser.password.trim(),
    });
    if (res?.error) {
      setAdminActionMsg({ type: 'err', text: res.detail || 'Chỉ Admin mới có quyền thêm tài khoản mới.' });
      return;
    }

    const dbUsers = await fetchUsers();
    if (Array.isArray(dbUsers)) {
      setUsers(dbUsers.map(u => ({
        ...u,
        initials: (u.name || u.username || 'U').split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase(),
        status: u.status || 'Active',
        last_login: u.last_login || 'Chưa đăng nhập',
        two_fa: Boolean(u.two_fa)
      })));
    }
    setShowAddUserModal(false);
    setNewUser({ username: '', name: '', email: '', password: '', role: 'Content Creator' });
    setAdminActionMsg({ type: 'ok', text: `Đã tạo tài khoản "${newUser.username.trim()}" thành công trong CSDL.` });
  };

  const handleSaveChannels = async (e) => {
    e.preventDefault();
    setChannelTestMsg(null);
    const res = await saveChannelConfigApi(channelForm);
    if (res?.error) {
      setChannelTestMsg({ type: 'err', text: res.detail || 'Không lưu được cấu hình kênh (yêu cầu quyền Admin).' });
      return;
    }
    setChannelTestMsg({ type: 'ok', text: res.message || 'Đã lưu cấu hình kênh xuất bản an toàn vào backend.' });
    setChannelForm(prev => ({ ...prev, fb_page_access_token: '', wp_app_password: '', webhook_secret: '' }));
    const [refreshedCfg, refreshedCh] = await Promise.all([fetchApiKeysConfig(), fetchChannelsStatus()]);
    if (refreshedCfg) setKeyConfigStatus(refreshedCfg);
    if (refreshedCh) setChannelsStatus(refreshedCh);
  };

  const handleTestChannel = async (chKey) => {
    setTestingChannel(chKey);
    setChannelTestMsg(null);
    const res = await testChannelConnectionApi(chKey, channelForm);
    setTestingChannel(null);
    if (res && res.ok) {
      setChannelTestMsg({ type: 'ok', text: `[${chKey}] Kết nối thành công: ${res.message || res.target_name || 'OK'}` });
    } else {
      setChannelTestMsg({ type: 'err', text: `[${chKey}] ${res?.detail || res?.message || 'Chưa kết nối được kênh.'}` });
    }
  };

  const handleTestDb = async () => {
    setDbBusy(true);
    setDbActionMsg(null);
    const res = await testDatabaseConfigApi({
      ...dbForm,
      pg_port: Number(dbForm.pg_port) || 5432,
    });
    setDbBusy(false);
    if (res && res.ok) {
      setDbActionMsg({ type: 'ok', text: `${res.message} (${res.version || 'PostgreSQL'})` });
    } else {
      setDbActionMsg({ type: 'err', text: res?.detail || res?.message || 'Không kết nối được PostgreSQL.' });
    }
  };

  const handleSaveDb = async (e) => {
    e.preventDefault();
    setDbBusy(true);
    setDbActionMsg(null);
    const res = await saveDatabaseConfigApi({
      ...dbForm,
      pg_port: Number(dbForm.pg_port) || 5432,
    });
    setDbBusy(false);
    if (res?.error) {
      setDbActionMsg({ type: 'err', text: res.detail || 'Lưu cấu hình cơ sở dữ liệu thất bại.' });
      return;
    }
    setDbActionMsg({ type: 'ok', text: `${res.message || 'Đã kết nối lại DB thành công!'} Đang làm mới dữ liệu...` });
    setDbForm(prev => ({ ...prev, pg_password: '' }));
    const [refStats, refCfg] = await Promise.all([fetchStats(), fetchDatabaseConfig()]);
    if (refStats) setSystemStats(refStats);
    if (refCfg) setDbConfig(refCfg);
    setTimeout(() => window.location.reload(), 900);
  };

  const handleDeleteUser = async (id) => {
    setAdminActionMsg(null);
    const res = await deleteUserApi(id, currentUser?.role || '');
    if (res?.error) {
      setAdminActionMsg({ type: 'err', text: res.detail || 'Chỉ Admin mới có quyền xóa tài khoản.' });
      return;
    }
    setUsers(users.filter(u => u.id !== id));
  };

  const filteredUsers = users.filter(u =>
    u.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
    u.email.toLowerCase().includes(searchTerm.toLowerCase()) ||
    u.role.toLowerCase().includes(searchTerm.toLowerCase())
  );

  return (
    <div className="space-y-6">

      {/* SCREEN HEADER BANNER */}
      <div className="swatch-header-banner">
        <div className="h-[4px] bg-gradient-to-r from-[#5B7CFA] via-[#A78BFA] to-[#34D399]" aria-hidden="true" />
        <div className="px-5 py-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <h1 className="text-[22px] font-extrabold text-[#12241F] tracking-tight leading-tight">
              Quản trị Hệ thống
            </h1>
            <p className="text-xs text-[#4D645C] mt-1">
              Giám sát tài nguyên suy luận LLM, bảo mật phân quyền RBAC đa cấp và quản lý cấu hình kết nối lưu trữ tập trung.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              onClick={handleClearCache}
              className="inline-flex items-center gap-1.5 bg-white hover:bg-[#F5F8F6] border border-[#CFD9D3] hover:border-[#14332B] text-[#14332B] px-3.5 py-2 rounded-[8px] font-bold text-xs transition cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-[#546A61] ${cacheCleared ? 'animate-spin' : ''}`} />
              <span>{cacheCleared ? 'Đã xóa Cache thành công ✓' : 'Xóa Bộ Nhớ Cache'}</span>
            </button>

            <button
              onClick={() => {
                const headers = 'ID,Tên,Username,Vai trò,Email,Trạng thái,2FA\n';
                const rows = users.map(u => `"${u.id}","${u.name}","${u.username}","${u.role}","${u.email}","${u.status}","${u.two_fa ? 'Bật' : 'Tắt'}"`).join('\n');
                const blob = new Blob([headers + rows], { type: 'text/csv;charset=utf-8;' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `AuraAI_System_Audit_${new Date().toISOString().slice(0, 10)}.csv`;
                a.click();
              }}
              className="swatch-btn-coral inline-flex items-center gap-1.5 px-3.5 py-2 text-xs cursor-pointer"
            >
              <FileSpreadsheet className="w-3.5 h-3.5" />
              <span>Export System Audit (.csv)</span>
            </button>
          </div>
        </div>
      </div>

      {/* TOP KPI SWATCH SHEETS (4 CARDS) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">

        {/* Stat 1: System Health */}
        <div className="swatch-sheet">
          <div className="h-[4px] bg-[#0D7A5F]" aria-hidden="true" />
          <div className="p-5 space-y-2.5">
            <div className="flex items-center justify-between text-[10.5px] font-mono font-bold text-[#4D645C] uppercase">
              <span>TRẠNG THÁI HỆ THỐNG</span>
              <span className="w-6 h-6 rounded-[6px] bg-[#EAF5F0] border border-[#B9DFD0] text-[#0D7A5F] flex items-center justify-center">
                <Activity className="w-3.5 h-3.5" />
              </span>
            </div>
            <div className="flex items-baseline gap-2 flex-wrap">
              <span className="swatch-kpi-value text-[28px] text-[#12241F]">
                {systemStats ? systemStats.system_health : 'Chưa kết nối'}
              </span>
              <span className="text-[11px] font-mono font-bold text-[#0D7A5F]">
                {systemStats ? `${systemStats.campaigns_count ?? 0} chiến dịch` : 'API offline'}
              </span>
            </div>
            <div className="flex items-center justify-between text-[10.5px] font-mono text-[#546A61] pt-2 border-t border-dashed border-[#D3DCD7]">
              <span className="flex items-center gap-1.5">
                <span className={`w-1.5 h-1.5 rounded-full ${systemStats ? 'bg-[#0D7A5F]' : 'bg-[#80938A]'}`} />
                {systemStats ? `${systemStats.posts_count ?? 0} bài viết trong DB` : 'Chờ /api/stats'}
              </span>
              <span className="text-[#095C47] font-bold">
                {systemStats ? `${systemStats.outages ?? 0} Outages` : '--'}
              </span>
            </div>
          </div>
        </div>

        {/* Stat 2: LLM Tokens */}
        <div className="swatch-sheet">
          <div className="h-[4px] bg-[#D94826]" aria-hidden="true" />
          <div className="p-5 space-y-2.5">
            <div className="flex items-center justify-between text-[10.5px] font-mono font-bold text-[#4D645C] uppercase">
              <span>TOTAL LLM TOKENS USED</span>
              <span className="w-6 h-6 rounded-[6px] bg-[#FEF3F0] border border-[#F8C5B6] text-[#C43E1F] flex items-center justify-center">
                <Cpu className="w-3.5 h-3.5" />
              </span>
            </div>
            <div className="flex items-baseline gap-2 flex-wrap">
              <span className="swatch-kpi-value text-[32px] text-[#12241F]">
                {systemStats
                  ? (systemStats.total_tokens_used >= 1000000
                    ? `${(systemStats.total_tokens_used / 1000000).toFixed(2)}M`
                    : systemStats.total_tokens_used >= 1000
                      ? `${(systemStats.total_tokens_used / 1000).toFixed(1)}K`
                      : String(systemStats.total_tokens_used ?? 0))
                  : 'Chưa có dữ liệu'}
              </span>
              {systemStats && (
                <span className="text-[11px] font-mono font-bold text-[#C43E1F]">({systemStats.token_cost || '$0.0000'})</span>
              )}
            </div>
            <div className="flex items-center justify-between text-[10.5px] font-mono text-[#546A61] pt-2 border-t border-dashed border-[#D3DCD7]">
              <span>Nguồn: bảng ai_jobs</span>
              <span className="text-[#14332B] font-bold">Real DB</span>
            </div>
          </div>
        </div>

        {/* Stat 3: Active Users */}
        <div className="swatch-sheet">
          <div className="h-[4px] bg-[#D99B26]" aria-hidden="true" />
          <div className="p-5 space-y-2.5">
            <div className="flex items-center justify-between text-[10.5px] font-mono font-bold text-[#4D645C] uppercase">
              <span>ACTIVE USERS (LIVE)</span>
              <span className="w-6 h-6 rounded-[6px] bg-[#FEF5E6] border border-[#F2D09B] text-[#B45309] flex items-center justify-center">
                <Users className="w-3.5 h-3.5" />
              </span>
            </div>
            <div className="flex items-baseline gap-2">
              <span className="swatch-kpi-value text-[32px] text-[#12241F]">
                {systemStats ? systemStats.active_users : users.length}
              </span>
              <span className="text-[11px] font-mono text-[#546A61] font-bold">tài khoản DB</span>
            </div>
            <div className="flex items-center justify-between text-[10.5px] font-mono text-[#546A61] pt-2 border-t border-dashed border-[#D3DCD7]">
              <span>Đồng bộ từ bảng users</span>
              <span className="text-[#095C47] font-bold">Live SQL</span>
            </div>
          </div>
        </div>

        {/* Stat 4: Connected DB */}
        <div className="swatch-sheet">
          <div className="h-[4px] bg-gradient-to-r from-[#5B7CFA] to-[#38BDF8]" aria-hidden="true" />
          <div className="p-5 space-y-2.5">
            <div className="flex items-center justify-between text-[10.5px] font-mono font-bold text-[#4D645C] uppercase">
              <span>CONNECTED DATABASE</span>
              <span className="w-6 h-6 rounded-[6px] bg-[#ECF4F1] border border-[#B0CFC3] text-[#14332B] flex items-center justify-center">
                <Database className="w-3.5 h-3.5" />
              </span>
            </div>
            <div className="flex items-baseline gap-2">
              <span className="swatch-kpi-value text-[24px] text-[#12241F] truncate">
                {systemStats ? systemStats.database_engine : 'Chưa kết nối'}
              </span>
            </div>
            <div className="flex items-center justify-between text-[10.5px] font-mono text-[#546A61] pt-2 border-t border-dashed border-[#D3DCD7]">
              <span className={`flex items-center gap-1.5 font-bold ${systemStats ? 'text-[#0D7A5F]' : 'text-[#677E76]'}`}>
                <span className={`w-1.5 h-1.5 rounded-full ${systemStats ? 'bg-[#0D7A5F]' : 'bg-[#80938A]'}`} />
                {systemStats ? 'Connected' : 'Pending'}
              </span>
              <span>{systemStats ? `Latency: ${systemStats.db_latency_ms}ms` : 'Latency: --'}</span>
            </div>
          </div>
        </div>

      </div>

      {/* SECTION TABS */}
      <div className="bg-[#EBF2FF] p-1 rounded-[10px] border border-[#CFE0FF] flex flex-wrap items-center gap-1 w-fit">
        <button
          onClick={() => setActiveTab('users')}
          className={`flex items-center gap-1.5 px-3.5 py-2 rounded-[8px] text-xs font-bold transition cursor-pointer ${
            activeTab === 'users' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A] hover:bg-white/80'
          }`}
        >
          <Users className="w-3.5 h-3.5" />
          <span>Quản lý Tài Khoản &amp; RBAC ({users.length})</span>
        </button>

        <button
          onClick={() => setActiveTab('keys')}
          className={`flex items-center gap-1.5 px-3.5 py-2 rounded-[8px] text-xs font-bold transition cursor-pointer ${
            activeTab === 'keys' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A] hover:bg-white/80'
          }`}
        >
          <Key className="w-3.5 h-3.5" />
          <span>Cấu hình API Keys &amp; Kênh Mạng Xã Hội</span>
        </button>

        <button
          onClick={() => setActiveTab('db')}
          className={`flex items-center gap-1.5 px-3.5 py-2 rounded-[8px] text-xs font-bold transition cursor-pointer ${
            activeTab === 'db' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A] hover:bg-white/80'
          }`}
        >
          <Database className="w-3.5 h-3.5" />
          <span>Giám Sát Cơ Sở Dữ Liệu</span>
        </button>
      </div>

      {/* ------------------------------------------------------------ */}
      {/* TAB 1: USER MANAGEMENT (RBAC TABLE)                          */}
      {/* ------------------------------------------------------------ */}
      {activeTab === 'users' && (
        <div className="bg-white rounded-2xl border border-slate-200/90 shadow-2xs p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100">
            <div>
              <h3 className="font-bold text-base text-slate-900">
                1. Quản Lý Tài Khoản & Phân Quyền
              </h3>
              <p className="text-xs text-slate-500">
                Ma trận kiểm soát quyền truy cập RBAC (Marketing Manager, Admin, Content Creator) & phiên hoạt động.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Tìm theo tên, email hoặc vai trò..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="pl-8 pr-3 py-1.5 bg-[#EBF0ED] border border-transparent rounded-lg text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:border-indigo-400 focus:bg-white transition w-60"
                />
              </div>

              <button
                onClick={() => setShowAddUserModal(true)}
                className="inline-flex items-center gap-1.5 bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white px-3.5 py-1.5 rounded-lg font-semibold text-xs shadow-[0_3px_10px_rgba(67,97,238,0.28)] transition active:scale-95"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Thêm Thành Viên</span>
              </button>
            </div>
          </div>

          {/* User Table */}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="bg-[#EBF0ED] text-[#273C34] font-mono text-[11px] font-bold uppercase rounded-lg">
                  <th className="py-2.5 px-3 rounded-l-lg">NHÂN VIÊN / USER</th>
                  <th className="py-2.5 px-3">VAI TRÒ (ROLE)</th>
                  <th className="py-2.5 px-3">TRẠNG THÁI</th>
                  <th className="py-2.5 px-3">ĐĂNG NHẬP GẦN NHẤT</th>
                  <th className="py-2.5 px-3">BẢO MẬT 2FA</th>
                  <th className="py-2.5 px-3 text-right rounded-r-lg">THAO TÁC</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredUsers.map(u => (
                  <tr key={u.id} className="hover:bg-slate-50 transition font-medium">
                    <td className="py-3 px-3">
                      <div className="flex items-center gap-3">
                        <div className="w-8 h-8 rounded-xl bg-[#C43E1F] text-white flex items-center justify-center font-mono font-bold text-xs shadow-2xs">
                          {u.initials}
                        </div>
                        <div>
                          <div className="font-bold text-[#12241F]">{u.name}</div>
                          <div className="text-[11px] text-[#4D645C] font-mono">{u.email}</div>
                        </div>
                      </div>
                    </td>

                    <td className="py-3 px-3">
                      <span className={`px-2.5 py-1 rounded-[5px] font-mono text-[10px] font-bold border ${
                        u.role === 'Admin' || u.role === 'System Admin'
                          ? 'bg-[#FEF3F0] text-[#9C2E14] border-[#F2C0B2]'
                          : u.role === 'Marketing Lead'
                            ? 'bg-[#ECF4F1] text-[#14332B] border-[#B0CFC3]'
                            : 'bg-[#EAF5F0] text-[#095C47] border-[#B9DFD0]'
                      }`}>
                        {u.role}
                      </span>
                    </td>

                    <td className="py-3 px-3">
                      <span className="text-emerald-700 font-bold flex items-center gap-1.5 text-xs">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                        {u.status}
                      </span>
                    </td>

                    <td className="py-3 px-3 text-slate-600 font-mono text-[11px]">
                      {u.last_login}
                    </td>

                    <td className="py-3 px-3 font-mono text-[11px]">
                      {u.two_fa ? (
                        <span className="text-emerald-700 font-bold flex items-center gap-1">
                          <CheckCircle2 className="w-3.5 h-3.5" /> Bật
                        </span>
                      ) : (
                        <span className="text-slate-400 flex items-center gap-1">
                          Chưa kích hoạt
                        </span>
                      )}
                    </td>

                    <td className="py-3 px-3 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        {currentUser?.id === u.id || currentUser?.username === u.username ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200 font-bold text-[11px]">
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                            <span>Đang dùng</span>
                          </span>
                        ) : (
                          <span className="text-[10px] font-mono text-slate-400 px-2 py-1" title="Đăng xuất và đăng nhập bằng JWT để đổi tài khoản">
                            JWT Protected
                          </span>
                        )}
                        {u.username !== 'admin' && (
                          <button
                            onClick={() => handleDeleteUser(u.id)}
                            className="text-slate-400 hover:text-red-600 p-1.5 rounded-lg hover:bg-red-50 transition cursor-pointer"
                            title="Xóa thành viên"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------ */}
      {/* TAB 2: API KEYS & CHANNELS CONFIGURATION                     */}
      {/* ------------------------------------------------------------ */}
      {activeTab === 'keys' && (
        <div className="bg-white rounded-2xl border border-slate-200/90 shadow-2xs p-6 space-y-5">
          <div>
            <h3 className="font-bold text-base text-slate-900">
              2. Quản Trị Trạng Thái Khóa API & Kênh Phân Phối (Backend `.env`)
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Khóa API được lưu giữ hoàn toàn tại biến môi trường phía Backend. Frontend chỉ hiển thị trạng thái đã cấu hình (che bảo mật).
            </p>
          </div>

          {keyConfigStatus && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs font-mono">
              <div className="p-3 rounded-xl border border-slate-200 bg-slate-50 space-y-1">
                <div className="text-slate-500">GEMINI_API_KEY</div>
                <div className={`font-bold ${keyConfigStatus.gemini_api_key_configured ? 'text-emerald-700' : 'text-amber-600'}`}>
                  {keyConfigStatus.gemini_api_key_configured ? `Đã cấu hình (${keyConfigStatus.gemini_api_key_masked})` : 'Chưa cấu hình'}
                </div>
              </div>
              <div className="p-3 rounded-xl border border-slate-200 bg-slate-50 space-y-1">
                <div className="text-slate-500">CLOUDFLARE_API_TOKEN</div>
                <div className={`font-bold ${keyConfigStatus.cloudflare_configured ? 'text-emerald-700' : 'text-slate-500'}`}>
                  {keyConfigStatus.cloudflare_configured ? `Đã cấu hình (${keyConfigStatus.cloudflare_masked})` : 'Chưa cấu hình'}
                </div>
              </div>
              <div className="p-3 rounded-xl border border-slate-200 bg-slate-50 space-y-1">
                <div className="text-slate-500">FB_PAGE_ID / ACCESS_TOKEN</div>
                <div className={`font-bold ${keyConfigStatus.fb_configured ? 'text-emerald-700' : 'text-amber-600'}`}>
                  {keyConfigStatus.fb_configured ? `Đã cấu hình (${keyConfigStatus.fb_page_id_masked})` : 'Chưa cấu hình (Simulated)'}
                </div>
              </div>
              <div className="p-3 rounded-xl border border-slate-200 bg-slate-50 space-y-1">
                <div className="text-slate-500">YT_CLIENT_SECRETS / TOKEN</div>
                <div className={`font-bold ${keyConfigStatus.yt_configured ? 'text-emerald-700' : 'text-amber-600'}`}>
                  {keyConfigStatus.yt_configured ? 'Đã cấu hình OAuth2' : 'Chưa cấu hình (Simulated)'}
                </div>
              </div>
            </div>
          )}

          {adminActionMsg && (
            <div className={`p-3 rounded-xl text-xs font-semibold border ${adminActionMsg.type === 'err' ? 'bg-rose-50 text-rose-700 border-rose-200' : 'bg-emerald-50 text-emerald-700 border-emerald-200'}`}>
              {adminActionMsg.text}
            </div>
          )}

          <form onSubmit={handleSaveKeys} className="space-y-4 max-w-2xl text-xs">
            <div className="space-y-1">
              <label className="font-bold text-slate-800 flex items-center gap-1.5">
                <Cpu className="w-3.5 h-3.5 text-indigo-600" />
                <span>Cập nhật GEMINI_API_KEY (Model: {keyConfigStatus?.llm_model || 'theo .env'})</span>
              </label>
              <input
                type="password"
                value={geminiKey}
                placeholder={keyConfigStatus?.gemini_api_key_configured ? `Đã cấu hình (${keyConfigStatus.gemini_api_key_masked}) — nhập để thay mới` : 'Chưa cấu hình GEMINI_API_KEY — dán khóa mới nếu cần'}
                onChange={(e) => setGeminiKey(e.target.value)}
                className="w-full p-2.5 bg-slate-50 border border-slate-200 rounded-xl font-mono text-xs text-slate-900 focus:outline-none focus:border-indigo-500"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="font-bold text-slate-800">Hạn mức Ảnh AI / ngày</label>
                <div className="p-2.5 bg-slate-50 border border-slate-200 rounded-xl font-mono text-slate-700">
                  MAX_DAILY_IMAGE_JOBS = {keyConfigStatus?.max_daily_image_jobs ?? '--'}
                </div>
              </div>
              <div className="space-y-1">
                <label className="font-bold text-slate-800">Hạn mức Video AI / ngày</label>
                <div className="p-2.5 bg-slate-50 border border-slate-200 rounded-xl font-mono text-slate-700">
                  MAX_DAILY_VIDEO_JOBS = {keyConfigStatus?.max_daily_video_jobs ?? '--'}
                </div>
              </div>
            </div>

            <div className="pt-2 flex items-center justify-between">
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 bg-[#C43E1F] hover:bg-[#A63318] text-white px-5 py-2.5 rounded-xl font-bold text-xs shadow-md shadow-indigo-500/20 transition active:scale-95"
              >
                <Save className="w-3.5 h-3.5" />
                <span>Cập nhật GEMINI_API_KEY (Admin)</span>
              </button>

              {apiKeySaved && (
                <div className="text-emerald-700 font-bold flex items-center gap-1 text-xs">
                  <Check className="w-4 h-4" /> Đã cập nhật khóa backend an toàn!
                </div>
              )}
            </div>
          </form>

          {/* Kênh xuất bản Web & Fanpage (Facebook, WordPress, Webhook, YouTube, AuraAI Web) */}
          <div className="pt-5 border-t border-slate-200 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="font-bold text-sm text-slate-900">
                  Kết nối Kênh Đăng Bài Thật (Fanpage Facebook · Website WordPress · Custom Webhook · AuraAI Web)
                </h4>
                <p className="text-xs text-slate-500">
                  Điền thông số kết nối thực tế và bấm Kiểm tra kết nối để đăng bài trực tiếp từ Studio &amp; Lịch đăng.
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5 text-[11px]">
                {['facebook_page', 'youtube_shorts', 'wordpress', 'webhook', 'aura_web'].map((ch) => (
                  <button
                    key={ch}
                    type="button"
                    disabled={testingChannel === ch}
                    onClick={() => handleTestChannel(ch)}
                    className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-indigo-50 hover:text-indigo-700 border border-slate-200 font-semibold transition cursor-pointer disabled:opacity-50"
                  >
                    {testingChannel === ch ? 'Đang test...' : `Test ${ch}`}
                  </button>
                ))}
              </div>
            </div>

            {channelsStatus?.channels && (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-[11px]">
                {channelsStatus.channels.map(ch => (
                  <div key={ch.id} className="p-3 rounded-xl border border-slate-200 bg-slate-50/70 space-y-1">
                    <div className="flex items-center justify-between font-bold text-slate-800">
                      <span>{ch.name}</span>
                      <span className={`px-1.5 py-0.5 rounded font-mono text-[10px] ${ch.configured ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-800'}`}>
                        {ch.configured ? 'Sẵn sàng' : 'Chưa cấu hình'}
                      </span>
                    </div>
                    <p className="text-slate-500 leading-snug">{ch.note}</p>
                  </div>
                ))}
              </div>
            )}

            {channelTestMsg && (
              <div className={`p-3 rounded-xl text-xs font-semibold border ${channelTestMsg.type === 'err' ? 'bg-rose-50 text-rose-700 border-rose-200' : 'bg-emerald-50 text-emerald-700 border-emerald-200'}`}>
                {channelTestMsg.text}
              </div>
            )}

            <form onSubmit={handleSaveChannels} className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div>
                <label className="font-bold text-slate-700 block mb-1">Facebook Page ID (`FB_PAGE_ID`)</label>
                <input
                  type="text"
                  value={channelForm.fb_page_id}
                  onChange={e => setChannelForm({ ...channelForm, fb_page_id: e.target.value })}
                  placeholder="VD: 123456789012345"
                  className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 block mb-1">Facebook Page Access Token</label>
                <input
                  type="password"
                  value={channelForm.fb_page_access_token}
                  onChange={e => setChannelForm({ ...channelForm, fb_page_access_token: e.target.value })}
                  placeholder="Dán Page Access Token mới (che bảo mật)"
                  className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 block mb-1">Website WordPress URL (`WP_SITE_URL`)</label>
                <input
                  type="url"
                  value={channelForm.wp_site_url}
                  onChange={e => setChannelForm({ ...channelForm, wp_site_url: e.target.value })}
                  placeholder="https://website-cua-ban.com"
                  className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="font-bold text-slate-700 block mb-1">WP Username</label>
                  <input
                    type="text"
                    value={channelForm.wp_username}
                    onChange={e => setChannelForm({ ...channelForm, wp_username: e.target.value })}
                    placeholder="admin"
                    className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                  />
                </div>
                <div>
                  <label className="font-bold text-slate-700 block mb-1">WP App Password</label>
                  <input
                    type="password"
                    value={channelForm.wp_app_password}
                    onChange={e => setChannelForm({ ...channelForm, wp_app_password: e.target.value })}
                    placeholder="xxxx xxxx xxxx"
                    className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                  />
                </div>
              </div>
              <div>
                <label className="font-bold text-slate-700 block mb-1">Custom Website / CMS Webhook URL</label>
                <input
                  type="url"
                  value={channelForm.webhook_publish_url}
                  onChange={e => setChannelForm({ ...channelForm, webhook_publish_url: e.target.value })}
                  placeholder="https://hook.make.com/... hoặc https://cms.domain.com/api/posts"
                  className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 block mb-1">Webhook Secret (Ký HMAC-SHA256)</label>
                <input
                  type="password"
                  value={channelForm.webhook_secret}
                  onChange={e => setChannelForm({ ...channelForm, webhook_secret: e.target.value })}
                  placeholder="Khóa bí mật ký X-AuraAI-Signature (tùy chọn)"
                  className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                />
              </div>
              <div className="md:col-span-2">
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 rounded-xl font-bold text-xs shadow-sm transition cursor-pointer"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>Lưu cấu hình Kênh Xuất Bản (Admin)</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------ */}
      {/* TAB 3: DATABASE & STORAGE MONITORING (LIVE STATS ONLY)       */}
      {/* ------------------------------------------------------------ */}
      {activeTab === 'db' && (
        <div className="bg-white rounded-2xl border border-slate-200/90 shadow-2xs p-6 space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-slate-100">
            <div>
              <h3 className="font-bold text-base text-slate-900">
                3. Trạng Thái Cơ Sở Dữ Liệu Thực Tế
              </h3>
              <p className="text-xs text-slate-500">Số liệu truy vấn trực tiếp từ `/api/stats` (PostgreSQL 16 hoặc SQLite fallback).</p>
            </div>
            <span className={`px-2.5 py-1 rounded-full font-mono font-bold text-xs ${systemStats ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-500'}`}>
              {systemStats ? systemStats.system_health : 'Chưa kết nối'}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs font-mono">
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
              <span className="text-slate-400 text-[10px] uppercase">DATABASE ENGINE</span>
              <div className="font-bold text-slate-800 truncate">{systemStats ? systemStats.database_engine : 'Chưa có dữ liệu'}</div>
            </div>
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
              <span className="text-slate-400 text-[10px] uppercase">ĐỘ TRỄ TRUY VẤN</span>
              <div className="font-bold text-emerald-600 text-base">{systemStats ? `${systemStats.db_latency_ms} ms` : 'Chưa có dữ liệu'}</div>
            </div>
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
              <span className="text-slate-400 text-[10px] uppercase">DỮ LIỆU HIỆN CÓ</span>
              <div className="font-bold text-indigo-600 text-base">
                {systemStats ? `${systemStats.campaigns_count} chiến dịch · ${systemStats.posts_count} bài viết` : 'Chưa có dữ liệu'}
              </div>
            </div>
          </div>

          {dbConfig?.last_pg_error && !dbConfig?.is_postgres && (
            <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 space-y-1">
              <div className="font-bold flex items-center gap-1.5">
                <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
                <span>PostgreSQL chưa kết nối được — đang chạy tạm trên SQLite cục bộ</span>
              </div>
              <p className="font-mono text-[11px] text-amber-800">{dbConfig.last_pg_error}</p>
              {dbConfig.sqlite_path && (
                <p className="text-[11px] text-amber-700">Tệp SQLite hiện tại: <span className="font-mono">{dbConfig.sqlite_path}</span></p>
              )}
            </div>
          )}

          {dbActionMsg && (
            <div className={`p-3 rounded-xl text-xs font-semibold border ${dbActionMsg.type === 'err' ? 'bg-rose-50 text-rose-700 border-rose-200' : 'bg-emerald-50 text-emerald-700 border-emerald-200'}`}>
              {dbActionMsg.text}
            </div>
          )}

          <form onSubmit={handleSaveDb} className="pt-4 border-t border-slate-200 space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="font-bold text-sm text-slate-900">Cấu hình kết nối PostgreSQL / SQLite (Kết nối lại không cần tắt phần mềm)</h4>
                <p className="text-xs text-slate-500">Điền đúng thông số máy chủ PostgreSQL để đồng bộ toàn bộ chiến dịch thật, hoặc bật chế độ SQLite độc lập.</p>
              </div>
              <label className="inline-flex items-center gap-2 font-semibold text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={dbForm.force_sqlite}
                  onChange={e => setDbForm({ ...dbForm, force_sqlite: e.target.checked })}
                  className="rounded border-slate-300 text-indigo-600"
                />
                <span>Chỉ dùng SQLite cục bộ</span>
              </label>
            </div>

            {!dbForm.force_sqlite && (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
                <div>
                  <label className="font-bold text-slate-700 block mb-1">Host</label>
                  <input
                    type="text"
                    value={dbForm.pg_host}
                    onChange={e => setDbForm({ ...dbForm, pg_host: e.target.value })}
                    className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                    placeholder="localhost"
                  />
                </div>
                <div>
                  <label className="font-bold text-slate-700 block mb-1">Port</label>
                  <input
                    type="number"
                    value={dbForm.pg_port}
                    onChange={e => setDbForm({ ...dbForm, pg_port: e.target.value })}
                    className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                    placeholder="5432"
                  />
                </div>
                <div>
                  <label className="font-bold text-slate-700 block mb-1">Database</label>
                  <input
                    type="text"
                    value={dbForm.pg_db}
                    onChange={e => setDbForm({ ...dbForm, pg_db: e.target.value })}
                    className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                    placeholder="marketing_ai"
                  />
                </div>
                <div>
                  <label className="font-bold text-slate-700 block mb-1">Username</label>
                  <input
                    type="text"
                    value={dbForm.pg_user}
                    onChange={e => setDbForm({ ...dbForm, pg_user: e.target.value })}
                    className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                    placeholder="postgres"
                  />
                </div>
                <div>
                  <label className="font-bold text-slate-700 block mb-1">Mật khẩu PostgreSQL</label>
                  <input
                    type="password"
                    value={dbForm.pg_password}
                    onChange={e => setDbForm({ ...dbForm, pg_password: e.target.value })}
                    className="w-full p-2 bg-slate-50 border border-slate-200 rounded-lg font-mono"
                    placeholder={dbConfig?.pg_password_set ? '•••••••• (nhập để đổi)' : 'Nhập mật khẩu'}
                  />
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 pt-1">
              {!dbForm.force_sqlite && (
                <button
                  type="button"
                  disabled={dbBusy}
                  onClick={handleTestDb}
                  className="inline-flex items-center gap-1.5 bg-slate-100 hover:bg-slate-200 text-slate-800 px-4 py-2 rounded-xl font-bold text-xs border border-slate-200 transition cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${dbBusy ? 'animate-spin' : ''}`} />
                  <span>Kiểm tra kết nối PostgreSQL</span>
                </button>
              )}
              <button
                type="submit"
                disabled={dbBusy}
                className="inline-flex items-center gap-1.5 bg-[#C43E1F] hover:bg-[#A63318] text-white px-4 py-2 rounded-xl font-bold text-xs shadow-sm transition cursor-pointer disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                <span>{dbForm.force_sqlite ? 'Chuyển sang SQLite cục bộ' : 'Lưu & Kết nối lại PostgreSQL (Admin)'}</span>
              </button>
            </div>
          </form>
        </div>
      )}

      {/* ------------------------------------------------------------ */}
      {/* ADD USER MODAL                                               */}
      {/* ------------------------------------------------------------ */}
      {showAddUserModal && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl border border-slate-100">
            <div className="flex justify-between items-center pb-2 border-b">
              <h3 className="font-bold text-base text-slate-900">Thêm Thành Viên Mới</h3>
              <button onClick={() => setShowAddUserModal(false)} className="text-slate-400 hover:text-slate-600 font-bold">✕</button>
            </div>

            <form onSubmit={handleAddUser} className="space-y-3 text-xs">
              <div>
                <label className="font-bold text-slate-700 block mb-1">Tên đầy đủ *</label>
                <input
                  type="text"
                  required
                  placeholder="Ví dụ: Hoàng Tuấn Anh"
                  value={newUser.name}
                  onChange={(e) => setNewUser({ ...newUser, name: e.target.value })}
                  className="w-full p-2.5 border rounded-xl focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div>
                <label className="font-bold text-slate-700 block mb-1">Tên đăng nhập (Username) *</label>
                <input
                  type="text"
                  required
                  placeholder="Ví dụ: anh.creator"
                  value={newUser.username}
                  onChange={(e) => setNewUser({ ...newUser, username: e.target.value })}
                  className="w-full p-2.5 border rounded-xl focus:outline-none focus:border-indigo-500 font-mono"
                />
              </div>

              <div>
                <label className="font-bold text-slate-700 block mb-1">Email</label>
                <input
                  type="email"
                  placeholder="anh.creator@aura.ai"
                  value={newUser.email}
                  onChange={(e) => setNewUser({ ...newUser, email: e.target.value })}
                  className="w-full p-2.5 border rounded-xl focus:outline-none focus:border-indigo-500 font-mono"
                />
              </div>

              <div>
                <label className="font-bold text-slate-700 block mb-1">Mật khẩu khởi tạo (tối thiểu 6 ký tự) *</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  placeholder="Nhập mật khẩu bảo mật (>= 6 ký tự)"
                  value={newUser.password}
                  onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                  className="w-full p-2.5 border rounded-xl focus:outline-none focus:border-indigo-500 font-mono"
                />
              </div>

              <div>
                <label className="font-bold text-slate-700 block mb-1">Vai trò (Role)</label>
                <select
                  value={newUser.role}
                  onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}
                  className="w-full p-2.5 border rounded-xl font-semibold text-slate-800 focus:outline-none focus:border-indigo-500"
                >
                  <option value="Content Creator">Content Creator</option>
                  <option value="Marketing Lead">Marketing Lead</option>
                  <option value="Admin">Admin</option>
                </select>
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t">
                <button type="button" onClick={() => setShowAddUserModal(false)} className="px-4 py-2 border rounded-xl text-slate-600 font-bold">Hủy</button>
                <button type="submit" className="px-4 py-2 bg-[#C43E1F] text-white rounded-xl font-bold shadow-md shadow-indigo-500/20">Thêm ngay</button>
              </div>
            </form>
          </div>
        </div>
      )}

    </div>
  );
}
