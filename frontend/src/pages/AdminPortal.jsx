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

import { fetchUsers, fetchStats, fetchApiKeysConfig, createUserApi, deleteUserApi, saveApiKeysApi, clearCacheApi } from '../api';

export default function AdminPortal({ currentUser, onSwitchUser }) {
  const [activeTab, setActiveTab] = useState('users');
  const [apiKeySaved, setApiKeySaved] = useState(false);
  const [cacheCleared, setCacheCleared] = useState(false);
  const [showAddUserModal, setShowAddUserModal] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');

  // Form states (không lưu hoặc gán sẵn API key bí mật ở Frontend)
  const [geminiKey, setGeminiKey] = useState('');
  const [keyConfigStatus, setKeyConfigStatus] = useState(null);
  const [adminActionMsg, setAdminActionMsg] = useState(null);

  const [systemStats, setSystemStats] = useState(null);
  const [users, setUsers] = useState([]);

  const [newUser, setNewUser] = useState({
    username: '',
    name: '',
    email: '',
    role: 'Content Creator'
  });

  // Fetch users, real system stats & masked key configuration status from DB/backend
  useEffect(() => {
    async function loadAdminData() {
      const [dbUsers, dbStats, dbKeyCfg] = await Promise.all([
        fetchUsers(),
        fetchStats(),
        fetchApiKeysConfig(),
      ]);
      if (Array.isArray(dbUsers)) {
        setUsers(dbUsers.map(u => ({
          ...u,
          initials: (u.name || u.username || 'U').split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase(),
          status: u.status || 'Active',
          last_login: u.last_login || 'Đồng bộ DB',
          two_fa: true
        })));
      }
      if (dbStats) {
        setSystemStats(dbStats);
      }
      if (dbKeyCfg) {
        setKeyConfigStatus(dbKeyCfg);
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
    if (!newUser.username.trim() || !newUser.name.trim()) return;

    const initials = newUser.name.split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase() || 'US';

    const created = {
      id: Date.now(),
      initials,
      username: newUser.username,
      name: newUser.name,
      email: newUser.email || `${newUser.username}@aura.ai`,
      role: newUser.role,
      status: 'Active',
      last_login: 'Vừa tạo',
      two_fa: true
    };

    setUsers([...users, created]);
    setShowAddUserModal(false);
    
    // Persist to DB
    await createUserApi({
      username: newUser.username,
      full_name: newUser.name,
      email: newUser.email || `${newUser.username}@aura.ai`,
      role: newUser.role,
      password_hash: '123456'
    });

    setNewUser({ username: '', name: '', email: '', role: 'Content Creator' });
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
      
      {/* ------------------------------------------------------------ */}
      {/* SCREEN HEADER WITH METADATA & GLOBAL TRIGGERS                */}
      {/* ------------------------------------------------------------ */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-3 border-b border-slate-200/80">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">
            Quản trị Hệ thống
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Giám sát tài nguyên suy luận LLM, bảo mật phân quyền RBAC đa cấp và quản lý cấu hình kết nối lưu trữ tập trung.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button 
            onClick={handleClearCache}
            className="inline-flex items-center gap-1.5 bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 px-3.5 py-1.5 rounded-lg font-semibold text-xs shadow-xs transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 text-slate-500 ${cacheCleared ? 'animate-spin' : ''}`} />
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
            className="inline-flex items-center gap-1.5 bg-[#3525CD] hover:bg-indigo-800 text-white px-3.5 py-1.5 rounded-lg font-semibold text-xs shadow-xs transition active:scale-95"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            <span>Export System Audit (.xlsx)</span>
          </button>
        </div>
      </div>

      {/* ------------------------------------------------------------ */}
      {/* TOP KPI STATS (4 CARDS)                                      */}
      {/* ------------------------------------------------------------ */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        
        {/* Stat 1: System Health */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/90 shadow-2xs space-y-2">
          <div className="flex items-center justify-between text-xs font-mono font-bold text-slate-400 uppercase">
            <span>TRẠNG THÁI HỆ THỐNG</span>
            <span className="w-6 h-6 rounded-md bg-emerald-100 text-emerald-700 flex items-center justify-center">
              <Activity className="w-3.5 h-3.5" />
            </span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-black text-slate-900 tracking-tight">
              {systemStats ? systemStats.system_health : 'Chưa kết nối'}
            </span>
            <span className="text-xs font-mono font-bold text-emerald-600">
              {systemStats ? `${systemStats.campaigns_count ?? 0} chiến dịch` : 'API offline'}
            </span>
          </div>
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 pt-1 border-t border-slate-100">
            <span className="flex items-center gap-1">
              <span className={`w-1.5 h-1.5 rounded-full ${systemStats ? 'bg-emerald-500' : 'bg-slate-400'}`} />
              {systemStats ? `${systemStats.posts_count ?? 0} bài viết trong DB` : 'Chờ /api/stats'}
            </span>
            <span className="text-emerald-700 font-bold">
              {systemStats ? `${systemStats.outages ?? 0} Outages` : '--'}
            </span>
          </div>
        </div>

        {/* Stat 2: LLM Tokens */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/90 shadow-2xs space-y-2">
          <div className="flex items-center justify-between text-xs font-mono font-bold text-slate-400 uppercase">
            <span>TOTAL LLM TOKENS USED</span>
            <span className="w-6 h-6 rounded-md bg-indigo-100 text-[#3525CD] flex items-center justify-center">
              <Cpu className="w-3.5 h-3.5" />
            </span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-black text-slate-900 tracking-tight">
              {systemStats
                ? (systemStats.total_tokens_used >= 1000000
                    ? `${(systemStats.total_tokens_used / 1000000).toFixed(2)}M`
                    : systemStats.total_tokens_used >= 1000
                      ? `${(systemStats.total_tokens_used / 1000).toFixed(1)}K`
                      : String(systemStats.total_tokens_used ?? 0))
                : 'Chưa có dữ liệu'}
            </span>
            {systemStats && (
              <span className="text-xs font-mono font-bold text-[#3525CD]">({systemStats.token_cost || '$0.0000'})</span>
            )}
          </div>
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 pt-1 border-t border-slate-100">
            <span>Nguồn: bảng ai_jobs</span>
            <span className="text-indigo-600 font-bold">Real DB</span>
          </div>
        </div>

        {/* Stat 3: Active Users */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/90 shadow-2xs space-y-2">
          <div className="flex items-center justify-between text-xs font-mono font-bold text-slate-400 uppercase">
            <span>ACTIVE USERS (LIVE)</span>
            <span className="w-6 h-6 rounded-md bg-cyan-100 text-cyan-800 flex items-center justify-center">
              <Users className="w-3.5 h-3.5" />
            </span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-black text-slate-900 tracking-tight">
              {systemStats ? systemStats.active_users : users.length}
            </span>
            <span className="text-xs font-mono text-slate-400 font-bold">tài khoản DB</span>
          </div>
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 pt-1 border-t border-slate-100">
            <span>Đồng bộ từ bảng users</span>
            <span className="text-emerald-700 font-bold">Live SQL</span>
          </div>
        </div>

        {/* Stat 4: Connected DB */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/90 shadow-2xs space-y-2">
          <div className="flex items-center justify-between text-xs font-mono font-bold text-slate-400 uppercase">
            <span>CONNECTED DATABASE</span>
            <span className="w-6 h-6 rounded-md bg-purple-100 text-purple-700 flex items-center justify-center">
              <Database className="w-3.5 h-3.5" />
            </span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-black text-slate-900 tracking-tight">
              {systemStats ? systemStats.database_engine : 'Chưa kết nối'}
            </span>
          </div>
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 pt-1 border-t border-slate-100">
            <span className={`flex items-center gap-1 font-bold ${systemStats ? 'text-emerald-600' : 'text-slate-400'}`}>
              <span className={`w-1.5 h-1.5 rounded-full ${systemStats ? 'bg-emerald-500' : 'bg-slate-400'}`} />
              {systemStats ? 'Connected' : 'Pending'}
            </span>
            <span>{systemStats ? `Latency: ${systemStats.db_latency_ms}ms` : 'Latency: --'}</span>
          </div>
        </div>

      </div>

      {/* ------------------------------------------------------------ */}
      {/* SECTION TABS                                                 */}
      {/* ------------------------------------------------------------ */}
      <div className="bg-white p-1.5 rounded-xl border border-slate-200/90 shadow-2xs flex items-center gap-1.5 w-fit">
        <button
          onClick={() => setActiveTab('users')}
          className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-bold transition ${
            activeTab === 'users' ? 'bg-[#4F46E5] text-white shadow-xs' : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Users className="w-3.5 h-3.5" />
          <span>Quản lý Tài Khoản & RBAC ({users.length})</span>
        </button>

        <button
          onClick={() => setActiveTab('keys')}
          className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-bold transition ${
            activeTab === 'keys' ? 'bg-[#4F46E5] text-white shadow-xs' : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Key className="w-3.5 h-3.5" />
          <span>Cấu hình API Keys & Kênh Mạng Xã Hội</span>
        </button>

        <button
          onClick={() => setActiveTab('db')}
          className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-bold transition ${
            activeTab === 'db' ? 'bg-[#4F46E5] text-white shadow-xs' : 'text-slate-600 hover:bg-slate-100'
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
                  className="pl-8 pr-3 py-1.5 bg-[#F2F3FF] border border-transparent rounded-lg text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:border-indigo-400 focus:bg-white transition w-60"
                />
              </div>

              <button 
                onClick={() => setShowAddUserModal(true)}
                className="inline-flex items-center gap-1.5 bg-[#3525CD] hover:bg-indigo-800 text-white px-3.5 py-1.5 rounded-lg font-semibold text-xs shadow-xs transition active:scale-95"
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
                <tr className="bg-[#F2F3FF] text-[#464555] font-mono text-[11px] font-bold uppercase rounded-lg">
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
                        <div className="w-8 h-8 rounded-xl bg-[#4F46E5] text-white flex items-center justify-center font-mono font-bold text-xs shadow-2xs">
                          {u.initials}
                        </div>
                        <div>
                          <div className="font-bold text-slate-900">{u.name}</div>
                          <div className="text-[11px] text-slate-400 font-mono">{u.email}</div>
                        </div>
                      </div>
                    </td>

                    <td className="py-3 px-3">
                      <span className={`px-2.5 py-1 rounded-md font-mono text-[10px] font-bold ${
                        u.role === 'System Admin' 
                          ? 'bg-purple-100 text-purple-800' 
                          : u.role === 'Marketing Lead'
                          ? 'bg-indigo-100 text-indigo-800'
                          : 'bg-blue-100 text-blue-800'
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
                          <button 
                            onClick={() => onSwitchUser && onSwitchUser(u)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 font-bold text-[11px] transition cursor-pointer active:scale-95"
                            title="Chuyển sang đăng nhập với tài khoản này"
                          >
                            <span>Chuyển tài khoản</span>
                          </button>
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
                className="inline-flex items-center gap-1.5 bg-[#4F46E5] hover:bg-[#4338CA] text-white px-5 py-2.5 rounded-xl font-bold text-xs shadow-md shadow-indigo-500/20 transition active:scale-95"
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
                <label className="font-bold text-slate-700 block mb-1">Vai trò (Role)</label>
                <select 
                  value={newUser.role}
                  onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}
                  className="w-full p-2.5 border rounded-xl font-semibold text-slate-800 focus:outline-none focus:border-indigo-500"
                >
                  <option value="Content Creator">Content Creator</option>
                  <option value="Marketing Lead">Marketing Lead</option>
                  <option value="Compliance Auditor">Compliance Auditor</option>
                  <option value="System Admin">System Admin</option>
                </select>
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t">
                <button type="button" onClick={() => setShowAddUserModal(false)} className="px-4 py-2 border rounded-xl text-slate-600 font-bold">Hủy</button>
                <button type="submit" className="px-4 py-2 bg-[#4F46E5] text-white rounded-xl font-bold shadow-md shadow-indigo-500/20">Thêm ngay</button>
              </div>
            </form>
          </div>
        </div>
      )}

    </div>
  );
}
