import React, { useState, useEffect, useRef } from 'react';
import {
  MoreHorizontal,
  RefreshCw,
  FolderOpen,
  Globe,
  Database,
  CheckCircle2,
} from 'lucide-react';

/**
 * Gọi hàm điều khiển cửa sổ native của pywebview (an toàn khi chạy trên web thường).
 */
export async function callDesktopNative(method) {
  try {
    const api = window.pywebview?.api;
    if (api && typeof api[method] === 'function') {
      return await api[method]();
    }
  } catch {
    // ignore outside pywebview
  }
  return null;
}

/**
 * Cụm nút điều khiển cửa sổ tích hợp đồng bộ nền (`••• | — □ ✕`),
 * hòa chung trực tiếp vào header / nền của AuraAI (không tạo thêm thanh bar thứ 2).
 * - variant="header": đồng bộ nền sáng trên thanh điều hướng chính.
 * - variant="floating": cụm viên thuốc nổi gọn góc trên phải cho màn hình Đăng nhập.
 */
export function DesktopWindowControls({ dbInfo, onOpenAdmin, variant = 'header' }) {
  const [maximized, setMaximized] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [appInfo, setAppInfo] = useState({ version: '3.3.1' });
  const wrapRef = useRef(null);

  useEffect(() => {
    const syncInfo = () => {
      try {
        window.pywebview?.api?.get_info?.().then((info) => {
          if (info) {
            setAppInfo(info);
            if (typeof info.maximized === 'boolean') setMaximized(info.maximized);
          }
        });
      } catch {
        // ignore
      }
    };
    syncInfo();
    window.addEventListener('pywebviewready', syncInfo);
    return () => window.removeEventListener('pywebviewready', syncInfo);
  }, []);

  useEffect(() => {
    if (!menuOpen) return;
    const onOutside = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
    };
    window.addEventListener('mousedown', onOutside);
    return () => window.removeEventListener('mousedown', onOutside);
  }, [menuOpen]);

  useEffect(() => {
    const resetMinimizeState = () => {
      const rootEl = document.getElementById('root');
      if (rootEl && rootEl.classList.contains('aura-app-minimizing')) {
        rootEl.classList.remove('aura-app-minimizing');
      }
    };
    window.addEventListener('focus', resetMinimizeState);
    document.addEventListener('visibilitychange', resetMinimizeState);
    return () => {
      window.removeEventListener('focus', resetMinimizeState);
      document.removeEventListener('visibilitychange', resetMinimizeState);
    };
  }, []);

  const handleMinimize = () => {
    const rootEl = document.getElementById('root');
    if (rootEl) rootEl.classList.add('aura-app-minimizing');
    setTimeout(() => {
      callDesktopNative('minimize');
      setTimeout(() => {
        if (rootEl) rootEl.classList.remove('aura-app-minimizing');
      }, 320);
    }, 135);
  };

  const handleToggleMaximize = async () => {
    const res = await callDesktopNative('toggle_maximize');
    if (res && typeof res.maximized === 'boolean') {
      setMaximized(res.maximized);
    } else {
      setMaximized((prev) => !prev);
    }
  };

  const handleClose = () => {
    setMenuOpen(false);
    const rootEl = document.getElementById('root');
    if (rootEl) rootEl.classList.add('aura-app-exiting');
    setTimeout(() => {
      callDesktopNative('close');
    }, 175);
  };

  const handleReload = () => {
    setMenuOpen(false);
    if (window.pywebview?.api?.reload_app) {
      callDesktopNative('reload_app');
    } else {
      window.location.reload();
    }
  };

  const handleOpenDataDir = () => {
    setMenuOpen(false);
    callDesktopNative('open_data_dir');
  };

  const handleOpenPublicBlog = () => {
    setMenuOpen(false);
    if (window.pywebview?.api?.open_public_blog) {
      callDesktopNative('open_public_blog');
    } else {
      window.open('/public/blog', '_blank', 'noopener,noreferrer');
    }
  };

  const handleOpenDbSettings = () => {
    setMenuOpen(false);
    if (onOpenAdmin) onOpenAdmin();
  };

  const isFloating = variant === 'floating';

  return (
    <div
      ref={wrapRef}
      className={
        isFloating
          ? 'fixed top-2.5 right-3 z-[60] select-none'
          : 'relative flex items-center select-none shrink-0'
      }
    >
      <div
        className={`flex items-center gap-0.5 rounded-[8px] px-1 py-0.5 transition ${
          isFloating
            ? 'bg-[#EEF4FF]/95 border border-[#C7D7F5] shadow-lg text-[#1E293B]'
            : 'bg-[#F0F5FF] border border-[#D4E0F5] text-[#334155]'
        }`}
      >
        {/* More Options `•••` */}
        <button
          type="button"
          onClick={() => setMenuOpen((v) => !v)}
          title="Menu ứng dụng AuraAI"
          aria-label="Menu ứng dụng"
          className={`w-7 h-7 rounded-full flex items-center justify-center transition cursor-pointer ${
            isFloating
              ? menuOpen
                ? 'bg-white/15 text-white'
                : 'hover:bg-white/10 hover:text-white'
              : menuOpen
              ? 'bg-slate-200 text-slate-900'
              : 'hover:bg-slate-200/80 hover:text-slate-900'
          }`}
        >
          <MoreHorizontal className="w-3.5 h-3.5" />
        </button>

        {/* Subtle Vertical Divider */}
        <span
          className={`w-px h-3.5 mx-0.5 ${isFloating ? 'bg-white/15' : 'bg-slate-300/90'}`}
          aria-hidden="true"
        />

        {/* Minimize */}
        <button
          type="button"
          onClick={handleMinimize}
          title="Thu nhỏ"
          aria-label="Thu nhỏ cửa sổ"
          className={`w-7 h-7 rounded-full flex items-center justify-center transition cursor-pointer ${
            isFloating
              ? 'hover:bg-white/10 hover:text-white'
              : 'hover:bg-slate-200/80 hover:text-slate-900'
          }`}
        >
          <svg width="11" height="11" viewBox="0 0 12 12" fill="none">
            <path d="M2 6h8" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
          </svg>
        </button>

        {/* Maximize / Restore */}
        <button
          type="button"
          onClick={handleToggleMaximize}
          title={maximized ? 'Thu gọn cửa sổ' : 'Phóng to toàn màn hình'}
          aria-label={maximized ? 'Thu gọn cửa sổ' : 'Phóng to cửa sổ'}
          className={`w-7 h-7 rounded-full flex items-center justify-center transition cursor-pointer ${
            isFloating
              ? 'hover:bg-white/10 hover:text-white'
              : 'hover:bg-slate-200/80 hover:text-slate-900'
          }`}
        >
          {maximized ? (
            <svg width="10" height="10" viewBox="0 0 12 12" fill="none">
              <rect x="2" y="3.5" width="6.5" height="6.5" rx="1.2" stroke="currentColor" strokeWidth="1.25" />
              <path d="M4 3.5V2.7c0-.66.54-1.2 1.2-1.2h4.1c.66 0 1.2.54 1.2 1.2v4.1c0 .66-.54 1.2-1.2 1.2H8.5" stroke="currentColor" strokeWidth="1.25" />
            </svg>
          ) : (
            <svg width="10" height="10" viewBox="0 0 12 12" fill="none">
              <rect x="2" y="2" width="8" height="8" rx="1.4" stroke="currentColor" strokeWidth="1.25" />
            </svg>
          )}
        </button>

        {/* Close */}
        <button
          type="button"
          onClick={handleClose}
          title="Đóng AuraAI"
          aria-label="Đóng ứng dụng"
          className="w-7 h-7 rounded-full flex items-center justify-center transition cursor-pointer hover:bg-[#E81123] hover:text-white"
        >
          <svg width="10" height="10" viewBox="0 0 12 12" fill="none">
            <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
          </svg>
        </button>
      </div>

      {/* Quick Desktop Menu Dropdown */}
      {menuOpen && (
        <div className="aura-pop-in absolute right-0 top-full mt-2 w-60 rounded-[10px] bg-white border border-[#C6D2CC] shadow-[0_14px_32px_-6px_rgba(14,37,31,0.18)] overflow-hidden z-[100] text-xs text-slate-700 select-none">
          <div className="h-[3px] bg-gradient-to-r from-[#5B7CFA] via-[#A78BFA] to-[#34D399]" aria-hidden="true" />
          <div className="py-1.5">
          <div className="px-3 py-1.5 border-b border-slate-100 flex items-center justify-between">
            <span className="font-bold text-slate-900">AuraAI Desktop</span>
            <span className="text-[10px] font-mono font-bold text-[#3730A3] bg-[#E0E7FF] border border-[#C7D2FE] px-1.5 py-0.5 rounded">
              v{appInfo.version || '3.3.1'}
            </span>
          </div>

          <div className="py-1">
            <button
              type="button"
              onClick={handleReload}
              className="w-full px-3 py-2 text-left hover:bg-slate-50 flex items-center gap-2.5 transition cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5 text-slate-500" />
              <span>Tải lại giao diện</span>
            </button>

            {onOpenAdmin && (
              <button
                type="button"
                onClick={handleOpenDbSettings}
                className="w-full px-3 py-2 text-left hover:bg-slate-50 flex items-center gap-2.5 transition cursor-pointer"
              >
                <Database className="w-3.5 h-3.5 text-emerald-600" />
                <span>Cấu hình Cơ sở dữ liệu &amp; Kênh</span>
              </button>
            )}

            <button
              type="button"
              onClick={handleOpenPublicBlog}
              className="w-full px-3 py-2 text-left hover:bg-slate-50 flex items-center gap-2.5 transition cursor-pointer"
            >
              <Globe className="w-3.5 h-3.5 text-indigo-600" />
              <span>Cổng Web Công Khai (/public/blog)</span>
            </button>

            <button
              type="button"
              onClick={handleOpenDataDir}
              className="w-full px-3 py-2 text-left hover:bg-slate-50 flex items-center gap-2.5 transition cursor-pointer"
            >
              <FolderOpen className="w-3.5 h-3.5 text-amber-600" />
              <span>Mở thư mục dữ liệu ứng dụng</span>
            </button>
          </div>

          {dbInfo && (
            <div className="px-3 py-1.5 border-t border-slate-100 flex items-center gap-1.5 text-[10px] text-slate-500 font-mono">
              <CheckCircle2 className={`w-3 h-3 ${dbInfo.is_postgres ? 'text-emerald-600' : 'text-amber-500'}`} />
              <span className="truncate">{dbInfo.engine || 'Local Engine'}</span>
            </div>
          )}
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * Dải kéo vô hình ở mép trên dành cho màn hình tràn viền (Login) — không tạo thanh riêng.
 */
export function DesktopTopDragOverlay() {
  return (
    <div
      onDoubleClick={() => callDesktopNative('toggle_maximize')}
      className="pywebview-drag-region fixed top-0 left-0 right-44 h-9 z-40"
      aria-hidden="true"
    />
  );
}

export default DesktopWindowControls;
