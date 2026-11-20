import React, { useState, useRef } from 'react';
import {
  Film, Video, Upload, Loader2, CheckCircle2, AlertTriangle,
  Clock, Zap, ExternalLink, Play
} from 'lucide-react';
import { generatePostVideo, auditKocVideo, publishPostNow } from '../api';

const API_BASE = import.meta.env.VITE_API_URL || '/api';

export default function VideoStudio({ currentCampaign, posts = [] }) {
  const [activeTab, setActiveTab] = useState('produce');

  // ── Tab 1: Short Video Producer ──────────────────────────────────────────
  const [selectedPostId, setSelectedPostId] = useState('');
  const [isProducing, setIsProducing] = useState(false);
  const [videoResult, setVideoResult] = useState(null);
  const [videoError, setVideoError] = useState('');
  const [isPublishing, setIsPublishing] = useState(false);
  const [publishResult, setPublishResult] = useState(null);

  const handleProduceVideo = async () => {
    if (!selectedPostId) { setVideoError('Vui lòng chọn bài viết.'); return; }
    setIsProducing(true); setVideoError(''); setVideoResult(null); setPublishResult(null);
    const res = await generatePostVideo(Number(selectedPostId), []);
    setIsProducing(false);
    if (res && res.video_url) {
      setVideoResult(res);
    } else {
      setVideoError(res?.detail || 'Lỗi tạo video. Kiểm tra backend đang chạy và thư mục media/.');
    }
  };

  const handlePublishVideo = async () => {
    if (!selectedPostId) return;
    setIsPublishing(true);
    const res = await publishPostNow(Number(selectedPostId));
    setIsPublishing(false);
    if (res) setPublishResult(res);
  };

  // ── Tab 2: KOC Video Auditor ─────────────────────────────────────────────
  const [kocFile, setKocFile] = useState(null);
  const [kocObjectUrl, setKocObjectUrl] = useState('');
  const [isAuditing, setIsAuditing] = useState(false);
  const [auditResult, setAuditResult] = useState(null);
  const [auditError, setAuditError] = useState('');
  const videoRef = useRef(null);

  const handleAuditUpload = (e) => {
    const file = e.target.files[0];
    if (file) {
      if (kocObjectUrl) URL.revokeObjectURL(kocObjectUrl);
      const url = URL.createObjectURL(file);
      setKocFile(file);
      setKocObjectUrl(url);
      setAuditResult(null);
      setAuditError('');
    }
  };

  const handleRunAudit = async () => {
    if (!kocFile) { setAuditError('Vui lòng upload video.'); return; }
    setIsAuditing(true); setAuditError('');
    const formData = new FormData();
    formData.append('file', kocFile);
    const res = await auditKocVideo(formData);
    setIsAuditing(false);
    if (res && res.compliance_score !== undefined) {
      setAuditResult(res);
    } else {
      setAuditError(res?.detail || 'Lỗi kiểm duyệt. Kiểm tra backend đang chạy.');
    }
  };

  const seekTo = (seconds) => {
    if (videoRef.current) {
      videoRef.current.currentTime = seconds;
      videoRef.current.play();
    }
  };

  const fmt = (secs) => {
    const m = Math.floor(secs / 60).toString().padStart(2, '0');
    const s = Math.floor(secs % 60).toString().padStart(2, '0');
    return `${m}:${s}`;
  };

  const scoreColor = (s) => s >= 85 ? 'emerald' : s >= 65 ? 'amber' : 'red';

  return (
    <div className="max-w-4xl mx-auto space-y-5">

      {/* ── Header ── */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5">
        <div className="flex items-center gap-3 mb-4">
          <div className="w-9 h-9 rounded-xl bg-purple-600 flex items-center justify-center shadow-sm">
            <Film className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="font-black text-lg text-slate-900 leading-tight">Video Studio</h1>
            <p className="text-xs text-slate-500">
              Dựng video ngắn 9:16 & kiểm duyệt tuân thủ video KOC
              {currentCampaign && <span className="ml-1 text-purple-600 font-semibold">• {currentCampaign.name}</span>}
            </p>
          </div>
        </div>

        {/* Tabs */}
        <div className="flex gap-1 bg-slate-100 p-1 rounded-xl w-fit">
          {[
            { id: 'produce', label: '🎬 Dựng Video Ngắn' },
            { id: 'audit',   label: '🔍 Kiểm duyệt KOC' }
          ].map(t => (
            <button
              key={t.id}
              onClick={() => setActiveTab(t.id)}
              className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                activeTab === t.id
                  ? 'bg-white shadow text-purple-700'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* ═══════════════════════════════════════════════════════════
          TAB 1 — Dựng Video Ngắn
      ═══════════════════════════════════════════════════════════ */}
      {activeTab === 'produce' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <h2 className="font-bold text-slate-800 flex items-center gap-2 text-sm">
            <Video className="w-4 h-4 text-purple-600" />
            Tạo Video Ngắn 9:16 từ Bài Viết
          </h2>

          <div className="flex gap-3 items-end">
            <div className="flex-1">
              <label className="text-xs font-semibold text-slate-600 block mb-1">Chọn bài viết</label>
              <select
                value={selectedPostId}
                onChange={e => { setSelectedPostId(e.target.value); setVideoResult(null); setPublishResult(null); }}
                className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-purple-400"
              >
                <option value="">-- Chọn bài viết --</option>
                {posts.map(p => (
                  <option key={p.id} value={p.id}>
                    #{p.id} — {(p.title || p.hook || `Bài viết ${p.id}`).slice(0, 60)}
                  </option>
                ))}
              </select>
            </div>
            <button
              onClick={handleProduceVideo}
              disabled={isProducing || !selectedPostId}
              className="flex items-center gap-2 px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white rounded-lg text-sm font-bold transition disabled:opacity-50 whitespace-nowrap"
            >
              {isProducing
                ? <><Loader2 className="w-4 h-4 animate-spin" /> Đang dựng...</>
                : <><Zap className="w-4 h-4" /> Dựng Video</>}
            </button>
          </div>

          {/* Error */}
          {videoError && (
            <div className="flex items-center gap-2 text-red-600 text-xs bg-red-50 border border-red-200 rounded-lg px-3 py-2">
              <AlertTriangle className="w-4 h-4 shrink-0" /> {videoError}
            </div>
          )}

          {/* Result */}
          {videoResult && (
            <div className="border border-purple-200 rounded-xl p-4 bg-purple-50 space-y-3">
              <div className="flex items-center gap-2 text-purple-700 font-bold text-sm">
                <CheckCircle2 className="w-4 h-4" /> Video đã dựng thành công!
              </div>

              {/* Stats */}
              <div className="grid grid-cols-3 gap-3 text-xs">
                {[
                  { label: 'Thời lượng', value: videoResult.duration_sec ? `${videoResult.duration_sec.toFixed(1)}s` : '—' },
                  { label: 'Kích thước', value: videoResult.file_size_bytes ? `${(videoResult.file_size_bytes / 1024).toFixed(0)} KB` : '—' },
                  { label: 'Định dạng',  value: '9:16 MP4' }
                ].map(s => (
                  <div key={s.label} className="bg-white rounded-lg p-2 border border-purple-100">
                    <div className="text-slate-500">{s.label}</div>
                    <div className="font-bold text-slate-800">{s.value}</div>
                  </div>
                ))}
              </div>

              {/* Player */}
              <video
                controls
                className="w-full max-w-[200px] mx-auto rounded-xl border border-purple-200 shadow"
                style={{ aspectRatio: '9/16' }}
                src={`${API_BASE.replace('/api', '')}${videoResult.video_url}`}
              />

              {/* Publish */}
              <div className="flex gap-2 flex-wrap">
                <button
                  onClick={handlePublishVideo}
                  disabled={isPublishing}
                  className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold transition disabled:opacity-50"
                >
                  {isPublishing
                    ? <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    : <ExternalLink className="w-3.5 h-3.5" />}
                  Đăng lên Reels / Shorts
                </button>
              </div>

              {publishResult && (
                <div className="text-xs text-emerald-700 font-semibold flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  {publishResult.status === 'published' ? 'Đã đăng thành công!' : `Trạng thái: ${publishResult.status}`}
                  {publishResult.post_url && (
                    <a href={publishResult.post_url} target="_blank" rel="noreferrer"
                      className="underline text-indigo-600 ml-1">
                      Xem bài đăng →
                    </a>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* ═══════════════════════════════════════════════════════════
          TAB 2 — KOC Video Auditor
      ═══════════════════════════════════════════════════════════ */}
      {activeTab === 'audit' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <h2 className="font-bold text-slate-800 flex items-center gap-2 text-sm">
            <Upload className="w-4 h-4 text-orange-600" />
            Kiểm duyệt Tuân thủ Video KOC
          </h2>

          {/* Upload Zone */}
          <div className="border-2 border-dashed border-slate-200 rounded-xl p-6 text-center space-y-2 hover:border-orange-300 transition">
            <Upload className="w-8 h-8 text-slate-400 mx-auto" />
            <p className="text-sm text-slate-600 font-medium">Upload video KOC (.mp4, .mov)</p>
            <p className="text-xs text-slate-400">Agent 03 sẽ trích xuất âm thanh, bóc tách phiên âm và phát hiện vi phạm</p>
            <input
              type="file"
              accept="video/mp4,video/quicktime,video/*"
              onChange={handleAuditUpload}
              className="hidden"
              id="koc-upload"
            />
            <label
              htmlFor="koc-upload"
              className="inline-block cursor-pointer px-4 py-2 bg-slate-800 text-white rounded-lg text-xs font-bold hover:bg-slate-700 transition"
            >
              Chọn file
            </label>
            {kocFile && (
              <p className="text-xs text-emerald-600 font-semibold mt-1">
                ✓ {kocFile.name} ({(kocFile.size / 1024 / 1024).toFixed(1)} MB)
              </p>
            )}
          </div>

          {/* Video Preview */}
          {kocObjectUrl && (
            <video
              ref={videoRef}
              controls
              className="w-full rounded-xl border border-slate-200 max-h-72 object-contain"
              src={kocObjectUrl}
            />
          )}

          <button
            onClick={handleRunAudit}
            disabled={isAuditing || !kocFile}
            className="flex items-center gap-2 px-4 py-2 bg-orange-600 hover:bg-orange-700 text-white rounded-lg text-sm font-bold transition disabled:opacity-50"
          >
            {isAuditing
              ? <><Loader2 className="w-4 h-4 animate-spin" /> Đang kiểm duyệt...</>
              : '🔍 Chạy kiểm duyệt tuân thủ'}
          </button>

          {/* Audit Error */}
          {auditError && (
            <div className="flex items-center gap-2 text-red-600 text-xs bg-red-50 border border-red-200 rounded-lg px-3 py-2">
              <AlertTriangle className="w-4 h-4 shrink-0" /> {auditError}
            </div>
          )}

          {/* Audit Result */}
          {auditResult && (() => {
            const c = scoreColor(auditResult.compliance_score);
            const colorMap = {
              emerald: { bg: 'bg-emerald-50', border: 'border-emerald-200', text: 'text-emerald-700', icon: <CheckCircle2 className="w-6 h-6 text-emerald-600 shrink-0" /> },
              amber:   { bg: 'bg-amber-50',   border: 'border-amber-200',   text: 'text-amber-700',   icon: <AlertTriangle className="w-6 h-6 text-amber-500 shrink-0" /> },
              red:     { bg: 'bg-red-50',     border: 'border-red-200',     text: 'text-red-700',     icon: <AlertTriangle className="w-6 h-6 text-red-600 shrink-0" /> }
            };
            const style = colorMap[c];
            return (
              <div className="space-y-4">
                {/* Score Summary */}
                <div className={`flex items-center gap-3 p-4 rounded-xl border ${style.bg} ${style.border}`}>
                  {style.icon}
                  <div>
                    <div className={`font-black text-3xl ${style.text}`}>
                      {auditResult.compliance_score}/100
                    </div>
                    <div className="text-xs text-slate-600">
                      {auditResult.timestamp_violations?.length || 0} vi phạm phát hiện
                      {auditResult.transcript_segments?.length > 0 && ` • ${auditResult.transcript_segments.length} đoạn phiên âm`}
                    </div>
                  </div>
                </div>

                {/* Violations (clickable timestamps) */}
                {auditResult.timestamp_violations?.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="font-bold text-sm text-slate-800 flex items-center gap-1.5">
                      <Clock className="w-4 h-4 text-orange-600" />
                      Danh sách vi phạm — click để tua video đến timestamp
                    </h3>
                    {auditResult.timestamp_violations.map((v, i) => (
                      <button
                        key={i}
                        onClick={() => seekTo(v.timestamp_sec)}
                        className="w-full text-left flex items-start gap-3 px-3 py-2.5 rounded-lg border border-orange-200 bg-orange-50 hover:bg-orange-100 transition"
                      >
                        <span className="shrink-0 font-mono text-xs bg-orange-600 text-white px-1.5 py-0.5 rounded font-bold mt-0.5">
                          {fmt(v.timestamp_sec)}
                        </span>
                        <div className="min-w-0 text-left">
                          <div className="text-xs font-semibold text-orange-800">{v.violation_type}</div>
                          <div className="text-[11px] text-slate-600 mt-0.5">{v.text_segment}</div>
                          {v.legal_article && (
                            <div className="text-[11px] text-red-600 font-mono mt-0.5">{v.legal_article}</div>
                          )}
                        </div>
                      </button>
                    ))}
                  </div>
                )}

                {/* Transcript */}
                {auditResult.transcript_segments?.length > 0 && (
                  <details className="text-xs">
                    <summary className="cursor-pointer font-semibold text-slate-700 py-1 select-none">
                      📝 Bản phiên âm đầy đủ ({auditResult.transcript_segments.length} đoạn)
                    </summary>
                    <div className="mt-2 space-y-1 max-h-56 overflow-y-auto pr-1">
                      {auditResult.transcript_segments.map((seg, i) => (
                        <div key={i} className="flex gap-2 items-start py-0.5">
                          <button
                            onClick={() => seekTo(seg.start_sec || 0)}
                            className="shrink-0 font-mono text-indigo-600 hover:underline w-10 text-right"
                          >
                            {fmt(seg.start_sec || 0)}
                          </button>
                          <span className="text-slate-600">{seg.text}</span>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            );
          })()}
        </div>
      )}
    </div>
  );
}
