import React, { useState, useMemo, useEffect } from 'react';
import {
  Send,
  CheckCircle,
  Clock,
  ExternalLink,
  Calendar as CalendarIcon,
  Check,
  ChevronLeft,
  ChevronRight,
  Filter,
  AlertTriangle,
  FileSpreadsheet,
  Edit3,
} from 'lucide-react';

import { publishPostNow, publishPostApi, updatePostApi } from '../api';

function getInitialMonthKey(posts = []) {
  for (const p of posts) {
    const dt = String(p.scheduled_date || '');
    if (/^\d{4}-\d{2}/.test(dt)) return dt.slice(0, 7);
  }
  return new Date().toISOString().slice(0, 7); // YYYY-MM
}

function shiftMonth(ym, delta) {
  const [y, m] = ym.split('-').map(Number);
  const dt = new Date(y, (m - 1) + delta, 1);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}`;
}

function formatMonthVi(ym) {
  const [y, m] = ym.split('-').map(Number);
  return `Tháng ${m}, ${y}`;
}

export default function CalendarReview({ posts = [], setPosts, currentCampaign = null, onNavigateToStudio }) {
  const [viewMode, setViewMode] = useState('calendar'); // 'calendar' | 'list'
  const [channelFilter, setChannelFilter] = useState('all');
  const [stageFilter, setStageFilter] = useState('all');
  const [monthKey, setMonthKey] = useState(() => getInitialMonthKey(posts));
  const [selectedPostId, setSelectedPostId] = useState(null);
  const [publishedPosts, setPublishedPosts] = useState({});

  const allPosts = Array.isArray(posts) ? posts : [];

  useEffect(() => {
    if (allPosts.length > 0 && !allPosts.some(p => p.id === selectedPostId)) {
      setSelectedPostId(allPosts[0].id);
    }
  }, [allPosts.length]);

  const filteredPosts = useMemo(() => {
    return allPosts.filter(p => {
      const chOk = channelFilter === 'all' || (p.channel || '').toLowerCase().includes(channelFilter.toLowerCase());
      const stOk = stageFilter === 'all' || (p.stage || '').toLowerCase() === stageFilter.toLowerCase();
      return chOk && stOk;
    });
  }, [allPosts, channelFilter, stageFilter]);

  const monthPosts = useMemo(() => {
    return filteredPosts.filter(p => String(p.scheduled_date || '').startsWith(monthKey));
  }, [filteredPosts, monthKey]);

  const approvedCount = monthPosts.filter(p => p.status === 'Approved' || p.status === 'Published').length;
  const pendingCount = monthPosts.filter(p => p.status !== 'Approved' && p.status !== 'Published').length;

  const selectedPost = filteredPosts.find(p => p.id === selectedPostId) || monthPosts[0] || filteredPosts[0] || null;

  // Xây dựng lưới các ngày thực của tháng đang chọn (YYYY-MM)
  const calendarDays = useMemo(() => {
    const [year, month] = monthKey.split('-').map(Number);
    const daysInMonth = new Date(year, month, 0).getDate();
    const firstDayJs = new Date(year, month - 1, 1).getDay(); // 0=CN..6=T7
    const leadingBlanks = (firstDayJs + 6) % 7; // Chuyển sang T2=0..CN=6

    const cells = [];
    for (let i = 0; i < leadingBlanks; i++) cells.push({ blank: true, key: `blank-${i}` });
    for (let d = 1; d <= daysInMonth; d++) {
      const dateIso = `${monthKey}-${String(d).padStart(2, '0')}`;
      const dayPosts = monthPosts.filter(p => String(p.scheduled_date || '').slice(0, 10) === dateIso);
      cells.push({ blank: false, day: d, dateIso, posts: dayPosts, key: dateIso });
    }
    return cells;
  }, [monthKey, monthPosts]);

  const handlePublishNow = async (id) => {
    const res = await publishPostNow(id);
    const postUrl = res?.post_url || '';
    if (!res) {
      await publishPostApi(id);
    }
    setPublishedPosts(prev => ({
      ...prev,
      [id]: {
        published_at: new Date().toLocaleTimeString(),
        post_url: postUrl,
        simulated: res?.simulated ?? true,
      },
    }));
    if (setPosts) {
      setPosts(prev => prev.map(p => p.id === id ? { ...p, status: 'Published' } : p));
    }
  };

  const handleApprove = async (id) => {
    await updatePostApi(id, { status: 'Approved' });
    if (setPosts) {
      setPosts(prev => prev.map(p => p.id === id ? { ...p, status: 'Approved' } : p));
    }
  };

  const handleExportCsv = () => {
    const headers = 'ID,Tiêu đề,Giai đoạn,Kênh,Ngày đăng,Điểm tuân thủ,Trạng thái\n';
    const rows = monthPosts.map(p => `"${p.id}","${(p.title || '').replace(/"/g, '""')}","${p.stage}","${p.channel}","${p.scheduled_date || ''}","${p.compliance_score ?? 'Chưa kiểm duyệt'}","${p.status}"`).join('\n');
    const blob = new Blob([headers + rows], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `AuraAI_Calendar_${monthKey}.csv`;
    a.click();
  };

  return (
    <div className="space-y-5">
      {/* HEADER CONTROL BAR */}
      <div className="bg-white p-3.5 rounded-2xl border border-slate-200/90 shadow-2xs flex flex-col lg:flex-row items-start lg:items-center justify-between gap-4">
        <div className="flex items-center gap-3 flex-wrap">
          <div className="flex items-center bg-[#F2F3FF] p-1 rounded-lg">
            <button
              onClick={() => setViewMode('calendar')}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition cursor-pointer ${
                viewMode === 'calendar' ? 'bg-white text-[#3525CD] shadow-xs' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <CalendarIcon className="w-3.5 h-3.5" />
              <span>Lịch tháng</span>
            </button>
            <button
              onClick={() => setViewMode('list')}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition cursor-pointer ${
                viewMode === 'list' ? 'bg-white text-[#3525CD] shadow-xs' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Filter className="w-3.5 h-3.5" />
              <span>Timeline / Danh sách</span>
            </button>
          </div>

          {/* Dynamic Month Navigation & Real Post Count */}
          <div className="flex items-center gap-2 bg-[#F2F3FF] px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-800">
            <button
              type="button"
              onClick={() => setMonthKey(m => shiftMonth(m, -1))}
              className="text-slate-500 hover:text-slate-800 cursor-pointer"
              title="Tháng trước"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>
            <span>{formatMonthVi(monthKey)}</span>
            <button
              type="button"
              onClick={() => setMonthKey(m => shiftMonth(m, 1))}
              className="text-slate-500 hover:text-slate-800 cursor-pointer"
              title="Tháng sau"
            >
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
            <span className="text-[#3525CD] font-mono font-bold pl-1.5 border-l border-slate-300">
              {monthPosts.length} BÀI ĐĂNG
            </span>
          </div>
        </div>

        {/* Channel Filter & Export */}
        <div className="flex items-center gap-3 flex-wrap w-full lg:w-auto justify-between lg:justify-end">
          <div className="flex items-center gap-1">
            <span className="text-[10px] font-mono font-bold text-slate-400 uppercase mr-1">KÊNH:</span>
            {['all', 'tiktok', 'facebook', 'instagram', 'youtube'].map(ch => (
              <button
                key={ch}
                onClick={() => setChannelFilter(ch)}
                className={`px-2.5 py-1 rounded-full text-xs font-semibold capitalize transition cursor-pointer ${
                  channelFilter === ch
                    ? 'bg-[#4F46E5] text-white shadow-xs'
                    : 'bg-[#F2F3FF] text-slate-600 hover:bg-slate-200'
                }`}
              >
                {ch === 'all' ? 'Tất cả' : ch}
              </button>
            ))}
          </div>

          <button
            onClick={handleExportCsv}
            disabled={monthPosts.length === 0}
            className="inline-flex items-center gap-1.5 bg-[#006C49] hover:bg-[#005236] disabled:opacity-40 text-white px-3.5 py-1.5 rounded-lg font-semibold text-xs shadow-xs transition cursor-pointer"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            <span>Xuất CSV Lịch ({monthPosts.length})</span>
          </button>
        </div>
      </div>

      {/* VIEW MODE 1: CALENDAR SPLIT BOARD */}
      {viewMode === 'calendar' ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left 8 Cols: Dynamic Month Grid */}
          <div className="lg:col-span-8 bg-white rounded-2xl border border-slate-200/90 p-5 shadow-2xs space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 flex-wrap gap-2">
              <div className="flex items-center gap-2">
                <h3 className="font-bold text-sm text-slate-900">
                  Kế hoạch phát hành đa kênh — {currentCampaign?.name || 'Tất cả chiến dịch'}
                </h3>
                <span className="text-[10px] font-mono bg-indigo-50 text-indigo-700 px-2 py-0.5 rounded font-bold border border-indigo-200">
                  DB Live
                </span>
              </div>

              <div className="flex items-center gap-3 text-xs font-mono">
                <span className="flex items-center gap-1.5 text-slate-600">
                  <span className="w-2 h-2 rounded-full bg-[#006C49]" />
                  Approved ({approvedCount})
                </span>
                <span className="flex items-center gap-1.5 text-slate-600">
                  <span className="w-2 h-2 rounded-full bg-[#BA1A1A]" />
                  Pending Review ({pendingCount})
                </span>
              </div>
            </div>

            <div className="grid grid-cols-7 gap-1.5 text-center font-mono text-[11px] font-bold text-slate-500 py-1 bg-[#F2F3FF] rounded-lg">
              <div>T2</div><div>T3</div><div>T4</div><div>T5</div><div>T6</div>
              <div className="text-[#3525CD]">T7</div>
              <div className="text-[#3525CD]">CN</div>
            </div>

            {allPosts.length === 0 ? (
              <div className="py-12 text-center bg-slate-50 rounded-xl border border-dashed border-slate-200 text-xs text-slate-500 space-y-1">
                <div className="font-bold text-slate-700">Chưa có bài viết nào trong CSDL</div>
                <div>Hãy chạy AI Pipeline trong AI Studio hoặc Campaign Builder để tạo lịch đăng thật.</div>
              </div>
            ) : (
              <div className="grid grid-cols-7 gap-1.5">
                {calendarDays.map(cell => {
                  if (cell.blank) {
                    return <div key={cell.key} className="bg-slate-50/40 rounded-xl min-h-[104px]" />;
                  }
                  const dayPosts = cell.posts;
                  return (
                    <div
                      key={cell.key}
                      className={`rounded-xl p-1.5 min-h-[104px] flex flex-col gap-1 border ${
                        dayPosts.length > 0 ? 'bg-white border-slate-200' : 'bg-[#F2F3FF]/30 border-transparent'
                      }`}
                    >
                      <div className="flex items-center justify-between px-0.5">
                        <span className="font-mono text-[11px] font-bold text-slate-700">{cell.day}</span>
                        {dayPosts.length > 0 && (
                          <span className="text-[9px] font-mono font-bold text-indigo-600">{dayPosts.length} bài</span>
                        )}
                      </div>
                      {dayPosts.slice(0, 2).map(dp => {
                        const isSel = selectedPost?.id === dp.id;
                        const isApp = dp.status === 'Approved' || dp.status === 'Published';
                        return (
                          <div
                            key={dp.id}
                            onClick={() => setSelectedPostId(dp.id)}
                            className={`p-1.5 rounded-lg border text-[10px] cursor-pointer transition space-y-0.5 ${
                              isSel ? 'bg-indigo-50 border-indigo-500 ring-1 ring-indigo-300' : 'bg-slate-50 border-slate-200 hover:border-indigo-300'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-mono font-bold text-[9px] text-indigo-800 truncate">{dp.channel}</span>
                              {isApp ? <CheckCircle className="w-2.5 h-2.5 text-emerald-600 shrink-0" /> : <Clock className="w-2.5 h-2.5 text-amber-500 shrink-0" />}
                            </div>
                            <div className="font-semibold text-slate-900 line-clamp-2 leading-tight">{dp.title}</div>
                          </div>
                        );
                      })}
                      {dayPosts.length > 2 && (
                        <div className="text-[9px] font-mono text-slate-400 text-center">+{dayPosts.length - 2} khác</div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right 4 Cols: Selected Post Inspector */}
          <div className="lg:col-span-4 bg-white rounded-2xl border border-slate-200/90 p-5 shadow-2xs space-y-4">
            {!selectedPost ? (
              <div className="py-10 text-center text-xs text-slate-400">
                Chưa chọn bài viết nào (hoặc danh sách đang trống).
              </div>
            ) : (
              <>
                <div className="flex items-center justify-between pb-2 border-b border-slate-100">
                  <h4 className="font-bold text-sm text-slate-900">Chi tiết bài đăng #{selectedPost.id}</h4>
                  <span className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded-full ${
                    selectedPost.status === 'Approved' || selectedPost.status === 'Published'
                      ? 'bg-emerald-100 text-emerald-800'
                      : 'bg-amber-100 text-amber-800'
                  }`}>
                    ● {selectedPost.status}
                  </span>
                </div>

                {selectedPost.media_url ? (
                  <div className="rounded-xl overflow-hidden aspect-video bg-slate-100 relative">
                    <img src={selectedPost.media_url} alt="Post preview" className="w-full h-full object-cover" />
                    <span className="absolute bottom-2 left-2 bg-slate-900/80 text-white text-[10px] font-mono px-2 py-0.5 rounded">
                      {selectedPost.channel} • {selectedPost.scheduled_date || 'Chưa hẹn'}
                    </span>
                  </div>
                ) : (
                  <div className="rounded-xl bg-slate-50 border border-dashed border-slate-200 py-6 text-center text-[11px] text-slate-400">
                    {selectedPost.channel} • {selectedPost.scheduled_date || 'Chưa lên lịch ngày'} (Chưa gắn ảnh/video)
                  </div>
                )}

                <div className="space-y-1.5 text-xs">
                  <div className="font-mono text-[10px] text-slate-400">{selectedPost.scheduled_date || 'Chưa rõ ngày'}</div>
                  <h4 className="font-bold text-slate-900 text-sm leading-snug">{selectedPost.title}</h4>
                  <p className="text-slate-600 line-clamp-3 leading-relaxed text-[11px] pt-1">{selectedPost.content || selectedPost.copy}</p>
                </div>

                <div className="p-3 rounded-xl bg-[#F2F3FF] flex items-center justify-between text-xs">
                  <div>
                    <span className="text-slate-500 text-[10px] font-mono block">Điểm tuân thủ quy chế</span>
                    <span className="text-xl font-bold font-mono text-slate-900">
                      {selectedPost.compliance_score != null ? (
                        <>{selectedPost.compliance_score}<span className="text-xs text-slate-400">/100</span></>
                      ) : (
                        <span className="text-xs font-semibold text-slate-500">Chưa có dữ liệu kiểm duyệt</span>
                      )}
                    </span>
                  </div>
                  {selectedPost.compliance_score != null && (
                    <span className={`px-2 py-1 rounded-lg text-xs font-bold font-mono ${
                      selectedPost.compliance_score >= 90 ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                    }`}>
                      {selectedPost.compliance_score >= 90 ? 'Brand Safe' : 'Cần chú ý'}
                    </span>
                  )}
                </div>

                <div className="space-y-2 pt-2 border-t border-slate-100">
                  {publishedPosts[selectedPost.id] ? (
                    <div className="p-3 bg-emerald-50 border border-emerald-200 rounded-xl text-xs space-y-1 text-emerald-800 font-medium">
                      <div className="flex items-center gap-1.5 font-bold">
                        <CheckCircle className="w-4 h-4 text-emerald-600" />
                        <span>Đã phát sóng lúc {publishedPosts[selectedPost.id].published_at}</span>
                        {publishedPosts[selectedPost.id].simulated && (
                          <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px]">Mô phỏng</span>
                        )}
                      </div>
                      {publishedPosts[selectedPost.id].post_url && (
                        <a href={publishedPosts[selectedPost.id].post_url} target="_blank" rel="noreferrer" className="text-indigo-600 hover:underline flex items-center gap-1 text-[11px]">
                          <ExternalLink className="w-3 h-3" /> Xem liên kết bài đăng
                        </a>
                      )}
                    </div>
                  ) : (
                    <>
                      <button
                        onClick={() => handlePublishNow(selectedPost.id)}
                        className="w-full py-2.5 px-4 rounded-xl bg-[#059669] hover:bg-[#047857] text-white font-bold text-xs flex items-center justify-center gap-2 shadow-xs transition cursor-pointer"
                      >
                        <Send className="w-3.5 h-3.5" />
                        <span>⚡ Phát sóng tức thì (Publish Now)</span>
                      </button>

                      <div className="grid grid-cols-2 gap-2 text-xs">
                        <button
                          onClick={() => handleApprove(selectedPost.id)}
                          className="py-2 px-3 rounded-xl border border-slate-200 hover:bg-slate-50 font-bold text-slate-700 flex items-center justify-center gap-1 transition cursor-pointer"
                        >
                          <Check className="w-3.5 h-3.5 text-emerald-600" />
                          <span>Duyệt bài</span>
                        </button>
                        <button
                          onClick={onNavigateToStudio}
                          className="py-2 px-3 rounded-xl bg-indigo-50 hover:bg-indigo-100 text-[#3525CD] font-bold flex items-center justify-center gap-1 transition border border-indigo-200 cursor-pointer"
                        >
                          <Edit3 className="w-3.5 h-3.5" />
                          <span>Mở Studio</span>
                        </button>
                      </div>
                    </>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      ) : (
        /* VIEW MODE 2: TIMELINE / LIST VIEW */
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {filteredPosts.length === 0 ? (
            <div className="md:col-span-2 py-12 text-center bg-white rounded-2xl border border-dashed border-slate-200 text-xs text-slate-500">
              Chưa có bài viết nào khớp với bộ lọc hiện tại.
            </div>
          ) : filteredPosts.map(post => (
            <div key={post.id} className="bg-white rounded-2xl border border-slate-200/90 shadow-2xs p-5 flex flex-col justify-between space-y-3">
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs font-mono">
                  <div className="flex items-center gap-2">
                    <span className="bg-indigo-50 text-indigo-700 font-bold px-2 py-0.5 rounded text-[10px]">{post.stage}</span>
                    <span className="text-slate-400 font-medium">#{post.channel}</span>
                  </div>
                  <span className="text-slate-500 font-semibold">{post.scheduled_date || 'Chưa lên lịch'}</span>
                </div>
                <div className="flex gap-3 items-start">
                  {post.media_url && (
                    <img src={post.media_url} alt="Thumbnail" className="w-16 h-16 rounded-xl object-cover shrink-0 border border-slate-200" />
                  )}
                  <div>
                    <h4 className="font-bold text-sm text-slate-900 leading-snug">{post.title}</h4>
                    <p className="text-xs text-slate-500 line-clamp-2 mt-1">{post.content || post.copy}</p>
                  </div>
                </div>
              </div>
              <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-xs">
                <div className="flex items-center gap-1.5 font-mono">
                  <span className="text-slate-400">Compliance:</span>
                  <span className="font-bold text-emerald-600">{post.compliance_score != null ? `${post.compliance_score}/100` : 'Chưa chấm'}</span>
                </div>
                <div className="flex items-center gap-2">
                  <button onClick={onNavigateToStudio} className="text-xs font-bold text-indigo-600 hover:underline cursor-pointer">Mở Studio</button>
                  <button onClick={() => handlePublishNow(post.id)} className="bg-[#4F46E5] hover:bg-[#4338CA] text-white font-bold text-xs px-3 py-1.5 rounded-lg shadow-xs cursor-pointer">⚡ Đăng ngay</button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
