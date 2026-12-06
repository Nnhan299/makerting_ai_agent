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

import { publishPostNow, updatePostApi } from '../api';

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
  const [publishTarget, setPublishTarget] = useState('auto');
  const [publishError, setPublishError] = useState('');
  const [isPublishingId, setIsPublishingId] = useState(null);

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
    setPublishError('');
    setIsPublishingId(id);
    const res = await publishPostNow(id, publishTarget === 'auto' ? null : publishTarget);
    setIsPublishingId(null);
    if (!res || res.error || res.success === false) {
      setPublishError(res?.detail || res?.error || 'Xuất bản thất bại. Hãy chắc chắn bài viết đã được Duyệt (Approved).');
      return;
    }
    const postUrl = res?.post_url || '';
    setPublishedPosts(prev => ({
      ...prev,
      [id]: {
        published_at: new Date().toLocaleTimeString(),
        post_url: postUrl,
        platform: res?.platform || publishTarget,
        simulated: Boolean(res?.simulated),
      },
    }));
    if (setPosts) {
      setPosts(prev => prev.map(p => p.id === id ? { ...p, status: 'Published' } : p));
    }
  };

  const handleApprove = async (id) => {
    const res = await updatePostApi(id, { status: 'Approved' });
    if (res && res.success !== false && !res.error && setPosts) {
      setPosts(prev => prev.map(p => Number(p.id) === Number(id) ? { ...p, status: 'Approved' } : p));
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
      {/* HEADER CONTROL BANNER */}
      <div className="swatch-header-banner">
        <div className="h-[4px] bg-[#1D4ED8]" aria-hidden="true" />
        <div className="px-5 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 flex-wrap">
            <div className="flex items-center bg-[#EBF2FF] p-1 rounded-[10px] border border-[#CFE0FF]">
              <button
                onClick={() => setViewMode('calendar')}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-[8px] text-xs font-bold whitespace-nowrap transition cursor-pointer ${viewMode === 'calendar' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A]'
                  }`}
              >
                <CalendarIcon className="w-3.5 h-3.5" />
                <span>Lịch tháng</span>
              </button>
              <button
                onClick={() => setViewMode('list')}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-[8px] text-xs font-bold whitespace-nowrap transition cursor-pointer ${viewMode === 'list' ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs' : 'text-[#334155] hover:text-[#0F172A]'
                  }`}
              >
                <Filter className="w-3.5 h-3.5" />
                <span>Timeline / Danh sách</span>
              </button>
            </div>

            <div className="flex items-center gap-1.5 bg-[#F5F8F6] border border-[#CFD9D3] px-2.5 py-1.5 rounded-[8px] text-xs font-bold text-[#12241F]">
              <button
                type="button"
                onClick={() => setMonthKey(m => shiftMonth(m, -1))}
                className="text-[#4D645C] hover:text-[#12241F] cursor-pointer p-0.5 rounded hover:bg-[#E4EBE7]"
                title="Tháng trước"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              <span className="min-w-[100px] text-center whitespace-nowrap">{formatMonthVi(monthKey)}</span>
              <button
                type="button"
                onClick={() => setMonthKey(m => shiftMonth(m, 1))}
                className="text-[#4D645C] hover:text-[#12241F] cursor-pointer p-0.5 rounded hover:bg-[#E4EBE7]"
                title="Tháng sau"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
              <span className="swatch-code-forest ml-1">
                {monthPosts.length} BÀI ĐĂNG
              </span>
            </div>
          </div>

          <button
            onClick={handleExportCsv}
            disabled={monthPosts.length === 0}
            className="inline-flex items-center gap-1.5 bg-[#0D7A5F] hover:bg-[#095C47] disabled:opacity-40 text-white px-3.5 py-2 rounded-[8px] font-bold text-xs whitespace-nowrap shadow-xs transition cursor-pointer"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            <span>Xuất CSV Lịch ({monthPosts.length})</span>
          </button>
        </div>

        <div className="px-5 py-2 bg-[#F7F9F8] border-t border-[#E3EAE6] flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-[10px] font-mono font-bold text-[#546A61] uppercase mr-1">KÊNH:</span>
            {['all', 'tiktok', 'facebook', 'instagram', 'youtube'].map(ch => (
              <button
                key={ch}
                onClick={() => setChannelFilter(ch)}
                className={`px-2.5 py-1 rounded-[6px] text-xs font-bold capitalize transition cursor-pointer border ${channelFilter === ch
                  ? 'bg-[#C43E1F] text-white border-[#C43E1F]'
                  : 'bg-white text-[#3B5048] border-[#D3DCD7] hover:border-[#14332B] hover:text-[#12241F]'
                  }`}
              >
                {ch === 'all' ? 'Tất cả' : ch}
              </button>
            ))}
          </div>
          <span className="text-[10.5px] font-mono text-[#546A61]">
            Chiến dịch: <strong className="text-[#14332B]">{currentCampaign?.name || 'Tất cả'}</strong>
          </span>
        </div>
      </div>

      {/* VIEW MODE 1: CALENDAR SPLIT BOARD */}
      {viewMode === 'calendar' ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left 8 Cols: Dynamic Month Grid */}
          <div className="lg:col-span-8 swatch-sheet">
            <div className="h-[4px] bg-gradient-to-r from-[#5B7CFA] via-[#A78BFA] to-[#34D399]" aria-hidden="true" />
            <div className="p-5 space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-[#E3EAE6] flex-wrap gap-2">
                <div className="flex items-center gap-2.5">
                  <h3 className="font-extrabold text-[15px] text-[#12241F]">
                    Kế hoạch phát hành đa kênh — {currentCampaign?.name || 'Tất cả chiến dịch'}
                  </h3>
                  <span className="swatch-code-emerald">
                    DB Live
                  </span>
                </div>

                <div className="flex items-center gap-4 text-xs font-mono">
                  <span className="flex items-center gap-1.5 text-[#273C34] font-semibold">
                    <span className="w-2.5 h-2.5 rounded-[2px] bg-[#0D7A5F]" />
                    Approved ({approvedCount})
                  </span>
                  <span className="flex items-center gap-1.5 text-[#273C34] font-semibold">
                    <span className="w-2.5 h-2.5 rounded-[2px] bg-[#D99B26]" />
                    Pending Review ({pendingCount})
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-7 gap-1.5 text-center font-mono text-[11px] font-bold py-2 bg-gradient-to-r from-[#DBEAFE] via-[#EDE9FE] to-[#D1FAE5] text-[#1E293B] border border-[#CBD5E1] rounded-[8px]">
                <div>T2</div><div>T3</div><div>T4</div><div>T5</div><div>T6</div>
                <div className="text-[#C9401F]">T7</div>
                <div className="text-[#C9401F]">CN</div>
              </div>

              {allPosts.length === 0 ? (
                <div className="py-12 text-center bg-[#F5F8F6] rounded-[9px] border border-dashed border-[#C6D2CC] text-xs text-[#4D645C] space-y-1">
                  <div className="font-bold text-[#12241F]">Chưa có bài viết nào trong CSDL</div>
                  <div>Hãy chạy AI Pipeline trong AI Studio hoặc Campaign Builder để tạo lịch đăng thật.</div>
                </div>
              ) : (
                <div className="grid grid-cols-7 gap-1.5">
                  {calendarDays.map(cell => {
                    if (cell.blank) {
                      return <div key={cell.key} className="bg-[#EEF2EF]/50 rounded-[8px] min-h-[104px]" />;
                    }
                    const dayPosts = cell.posts;
                    return (
                      <div
                        key={cell.key}
                        className={`rounded-[8px] p-1.5 min-h-[104px] flex flex-col gap-1 border transition ${dayPosts.length > 0 ? 'bg-white border-[#CBD5CF]' : 'bg-[#F5F8F6] border-[#E5ECE8]'
                          }`}
                      >
                        <div className="flex items-center justify-between px-0.5">
                          <span className="font-mono text-[11px] font-bold text-[#273C34]">{cell.day}</span>
                          {dayPosts.length > 0 && (
                            <span className="text-[9px] font-mono font-bold text-[#C43E1F]">{dayPosts.length} bài</span>
                          )}
                        </div>
                        {dayPosts.slice(0, 2).map(dp => {
                          const isSel = selectedPost?.id === dp.id;
                          const isApp = dp.status === 'Approved' || dp.status === 'Published';
                          return (
                            <div
                              key={dp.id}
                              onClick={() => setSelectedPostId(dp.id)}
                              style={{ borderTopWidth: '2.5px', borderTopColor: isSel ? '#D94826' : isApp ? '#0D7A5F' : '#D99B26' }}
                              className={`p-1.5 rounded-[6px] border text-[10px] cursor-pointer transition space-y-0.5 ${isSel
                                ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white border-[#4361EE] shadow-xs'
                                : 'bg-[#F4F7FF] text-[#1E293B] border-[#D7E3F7] hover:bg-white hover:border-[#5B7CFA]'
                                }`}
                            >
                              <div className="flex items-center justify-between gap-1">
                                <span className={`font-mono font-bold text-[8.5px] uppercase truncate ${isSel ? 'text-[#A6CEC1]' : 'text-[#3B5048]'}`}>{dp.channel}</span>
                                {isApp
                                  ? <CheckCircle className={`w-2.5 h-2.5 shrink-0 ${isSel ? 'text-[#6EE7B7]' : 'text-[#0D7A5F]'}`} />
                                  : <Clock className={`w-2.5 h-2.5 shrink-0 ${isSel ? 'text-[#FCD34D]' : 'text-[#B45309]'}`} />}
                              </div>
                              <div className={`font-semibold line-clamp-2 leading-tight ${isSel ? 'text-white' : 'text-[#12241F]'}`}>{dp.title}</div>
                            </div>
                          );
                        })}
                        {dayPosts.length > 2 && (
                          <div className="text-[9px] font-mono text-[#546A61] text-center font-semibold">+{dayPosts.length - 2} khác</div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Right 4 Cols: Selected Post Inspector */}
          <div className="lg:col-span-4 swatch-sheet">
            <div className="h-[4px] bg-[#D94826]" aria-hidden="true" />
            <div className="p-5 space-y-4">
              {!selectedPost ? (
                <div className="py-10 text-center text-xs text-[#546A61]">
                  Chưa chọn bài viết nào (hoặc danh sách đang trống).
                </div>
              ) : (
                <>
                  <div className="flex items-center justify-between pb-3 border-b border-[#E3EAE6]">
                    <h4 className="font-extrabold text-[15px] text-[#12241F]">Chi tiết bài đăng #{selectedPost.id}</h4>
                    <span className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded-[5px] border ${selectedPost.status === 'Approved' || selectedPost.status === 'Published'
                      ? 'bg-[#EAF5F0] text-[#095C47] border-[#B9DFD0]'
                      : 'bg-[#FEF5E6] text-[#8A3F06] border-[#F2D09B]'
                      }`}>
                      {selectedPost.status}
                    </span>
                  </div>

                  {selectedPost.media_url ? (
                    <div className="rounded-[9px] overflow-hidden aspect-video bg-[#EBF0ED] border border-[#D3DCD7] relative">
                      <img src={selectedPost.media_url} alt="Post preview" className="w-full h-full object-cover" />
                      <span className="absolute bottom-2 left-2 bg-white/90 text-[#0F172A] border border-[#CBD5E1] text-[10px] font-mono font-semibold px-2 py-0.5 rounded-[5px] shadow-xs">
                        {selectedPost.channel} • {selectedPost.scheduled_date || 'Chưa hẹn'}
                      </span>
                    </div>
                  ) : (
                    <div className="rounded-[9px] bg-[#F5F8F6] border border-dashed border-[#C6D2CC] py-6 text-center text-[11px] text-[#546A61] font-mono">
                      {selectedPost.channel} • {selectedPost.scheduled_date || 'Chưa lên lịch ngày'} (Chưa gắn ảnh/video)
                    </div>
                  )}

                  <div className="space-y-1.5 text-xs">
                    <div className="font-mono text-[10px] font-semibold text-[#546A61]">{selectedPost.scheduled_date || 'Chưa rõ ngày'}</div>
                    <h4 className="font-extrabold text-[#12241F] text-[14.5px] leading-snug">{selectedPost.title}</h4>
                    <p className="text-[#3B5048] line-clamp-3 leading-relaxed text-[12px] pt-1">{selectedPost.content || selectedPost.copy}</p>
                  </div>

                  <div className="p-3.5 rounded-[9px] bg-[#F5F8F6] border border-[#D3DCD7] flex items-end justify-between text-xs">
                    <div>
                      <span className="text-[#546A61] text-[10px] font-mono font-bold uppercase block">Điểm tuân thủ quy chế</span>
                      <div className="swatch-kpi-value text-[34px] text-[#0D7A5F] mt-1">
                        {selectedPost.compliance_score != null ? (
                          <>{selectedPost.compliance_score}<span className="text-xs font-bold text-[#546A61] ml-0.5">/100</span></>
                        ) : (
                          <span className="text-xs font-semibold text-[#546A61]">Chưa có dữ liệu kiểm duyệt</span>
                        )}
                      </div>
                    </div>
                    {selectedPost.compliance_score != null && (
                      <span className={`px-2 py-1 rounded-[5px] text-[10.5px] font-bold font-mono border ${selectedPost.compliance_score >= 90
                        ? 'bg-[#EAF5F0] text-[#095C47] border-[#B9DFD0]'
                        : 'bg-[#FEF5E6] text-[#8A3F06] border-[#F2D09B]'
                        }`}>
                        {selectedPost.compliance_score >= 90 ? 'Brand Safe' : 'Cần chú ý'}
                      </span>
                    )}
                  </div>

                  <div className="space-y-2.5 pt-3 border-t border-dashed border-[#CFD9D3]">
                    {publishError && (
                      <div className="p-2.5 bg-[#FDF0F3] border border-[#F5C2CE] rounded-[8px] text-[11px] text-[#9F1239] font-semibold flex items-start gap-1.5">
                        <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        <span>{publishError}</span>
                      </div>
                    )}
                    {publishedPosts[selectedPost.id] ? (
                      <div className="p-3 bg-[#EAF5F0] border border-[#B9DFD0] rounded-[8px] text-xs space-y-1 text-[#095C47] font-medium">
                        <div className="flex items-center gap-1.5 font-bold flex-wrap">
                          <CheckCircle className="w-4 h-4 text-[#0D7A5F]" />
                          <span>Đã phát sóng ({publishedPosts[selectedPost.id].platform}) lúc {publishedPosts[selectedPost.id].published_at}</span>
                          {publishedPosts[selectedPost.id].simulated && (
                            <span className="px-1.5 py-0.5 rounded bg-[#FEF5E6] text-[#8A3F06] text-[10px] font-mono">Mô phỏng</span>
                          )}
                        </div>
                        {publishedPosts[selectedPost.id].post_url && (
                          <a href={publishedPosts[selectedPost.id].post_url} target="_blank" rel="noreferrer" className="text-[#14332B] font-bold hover:underline flex items-center gap-1 text-[11px]">
                            <ExternalLink className="w-3 h-3" /> Xem liên kết bài đăng
                          </a>
                        )}
                      </div>
                    ) : (
                      <>
                        <select
                          value={publishTarget}
                          onChange={(e) => setPublishTarget(e.target.value)}
                          className="w-full px-2.5 py-2 rounded-[8px] border border-[#CFD9D3] bg-[#F5F8F6] text-xs font-semibold text-[#12241F]"
                          title="Chọn nền tảng đích xuất bản"
                        >
                          <option value="auto">Tự động theo kênh bài ({selectedPost.channel || 'Facebook'})</option>
                          <option value="facebook_page">Facebook Fanpage (Ảnh / Bài viết)</option>
                          <option value="facebook_reels">Facebook Reels (Video 9:16)</option>
                          <option value="youtube_shorts">YouTube Shorts (Video)</option>
                          <option value="aura_web">Website AuraAI (Trang Web công khai trực tiếp)</option>
                          <option value="wordpress">Website WordPress (REST API)</option>
                          <option value="webhook">Custom Website / Webhook (n8n / Make / CMS)</option>
                        </select>
                        <button
                          onClick={() => handlePublishNow(selectedPost.id)}
                          disabled={isPublishingId === selectedPost.id}
                          className="swatch-btn-coral w-full py-2.5 px-4 disabled:opacity-50 text-xs flex items-center justify-center gap-2 cursor-pointer"
                        >
                          <Send className="w-3.5 h-3.5" />
                          <span>{isPublishingId === selectedPost.id ? 'Đang xuất bản...' : 'Phát sóng tức thì (Publish Now)'}</span>
                        </button>

                        <div className="grid grid-cols-2 gap-2 text-xs">
                          <button
                            onClick={() => handleApprove(selectedPost.id)}
                            className="py-2 px-3 rounded-[8px] border border-[#CFD9D3] bg-white hover:bg-[#EAF5F0] hover:border-[#0D7A5F] font-bold text-[#12241F] flex items-center justify-center gap-1.5 transition cursor-pointer"
                          >
                            <Check className="w-3.5 h-3.5 text-[#0D7A5F]" />
                            <span>Duyệt bài</span>
                          </button>
                          <button
                            onClick={onNavigateToStudio}
                            className="py-2 px-3 rounded-[8px] bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white font-bold flex items-center justify-center gap-1.5 transition cursor-pointer shadow-xs"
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
        </div>
      ) : (
        /* VIEW MODE 2: TIMELINE / LIST VIEW */
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {filteredPosts.length === 0 ? (
            <div className="md:col-span-2 py-12 text-center bg-white rounded-[10px] border border-dashed border-[#C6D2CC] text-xs text-[#4D645C]">
              Chưa có bài viết nào khớp với bộ lọc hiện tại.
            </div>
          ) : filteredPosts.map(post => {
            const isApp = post.status === 'Approved' || post.status === 'Published';
            return (
              <div key={post.id} className="swatch-sheet swatch-sheet-hover flex flex-col justify-between">
                <div>
                  <div className="h-[4px] w-full" style={{ backgroundColor: isApp ? '#0D7A5F' : '#D99B26' }} aria-hidden="true" />
                  <div className="p-5 space-y-2.5">
                    <div className="flex items-center justify-between text-xs font-mono">
                      <div className="flex items-center gap-2">
                        <span className="swatch-code-forest text-[10px]">{post.stage || 'POST'}</span>
                        <span className="text-[#4D645C] font-semibold">#{post.channel}</span>
                      </div>
                      <span className="text-[#3B5048] font-bold">{post.scheduled_date || 'Chưa lên lịch'}</span>
                    </div>
                    <div className="flex gap-3 items-start">
                      {post.media_url && (
                        <img src={post.media_url} alt="Thumbnail" className="w-16 h-16 rounded-[8px] object-cover shrink-0 border border-[#D3DCD7]" />
                      )}
                      <div className="min-w-0">
                        <h4 className="font-extrabold text-sm text-[#12241F] leading-snug">{post.title}</h4>
                        <p className="text-xs text-[#4D645C] line-clamp-2 mt-1 leading-relaxed">{post.content || post.copy}</p>
                      </div>
                    </div>
                  </div>
                </div>
                <div className="px-5 py-3 bg-[#F7F9F8] border-t border-dashed border-[#CFD9D3] flex items-center justify-between text-xs">
                  <div className="flex items-center gap-1.5 font-mono">
                    <span className="text-[#546A61]">Compliance:</span>
                    <span className="font-extrabold text-[#0D7A5F]">{post.compliance_score != null ? `${post.compliance_score}/100` : 'Chưa chấm'}</span>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <button onClick={onNavigateToStudio} className="text-xs font-bold text-[#14332B] hover:text-[#C43E1F] hover:underline cursor-pointer">Mở Studio</button>
                    <button onClick={() => handlePublishNow(post.id)} className="swatch-btn-coral text-xs px-3 py-1.5 cursor-pointer">Đăng ngay</button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
