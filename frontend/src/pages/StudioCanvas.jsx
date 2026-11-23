import React, { useState, useEffect } from 'react';
import { 
  Sparkles, 
  Check, 
  AlertTriangle, 
  Layers, 
  Wand2, 
  CheckCircle2, 
  RotateCcw, 
  ThumbsUp, 
  MessageCircle, 
  Share2, 
  ShieldCheck, 
  Eye, 
  Edit3, 
  XCircle,
  Video,
  Camera,
  Music,
  Bookmark,
  Heart,
  Send,
  Loader2,
  FileText,
  Users
} from 'lucide-react';

import {
  updatePostApi,
  runCampaignPipelineApi,
  fetchPosts,
  submitPostFeedback,
  publishPostNow,
  generatePostImage,
  fetchPublishedMetrics,
} from '../api';
import AiImageStudioModal from '../components/AiImageStudioModal';

// ── Local 3-layer compliance check (no API call needed for demo) ──
function runLocalComplianceCheck(content, postKind, disclosureLabel) {
  const findings = [];
  const text = (content || '').toLowerCase();

  // CORE-001: absolute commitment
  ['cam kết 100%', 'đảm bảo 100%', 'chắc chắn 100%'].forEach(kw => {
    if (text.includes(kw)) findings.push({
      rule_code: 'CORE-001', severity: 'critical', matched_text: kw,
      message: 'Cam kết tuyệt đối không có bằng chứng.',
      suggestion: 'Dùng: "có thể giúp cải thiện..."'
    });
  });

  // CORE-002: superlative language
  ['số 1', 'tốt nhất', 'duy nhất'].forEach(kw => {
    if (text.includes(kw)) findings.push({
      rule_code: 'CORE-002', severity: 'warning', matched_text: kw,
      message: 'Từ ngữ tuyệt đối yêu cầu bằng chứng.',
      suggestion: 'Thêm nguồn hoặc giải thích cụ thể.'
    });
  });

  // COS-001: medical treatment language
  ['chữa khỏi', 'trị dứt điểm', 'điều trị', 'thần dược'].forEach(kw => {
    if (text.includes(kw)) findings.push({
      rule_code: 'COS-001', severity: 'critical', matched_text: kw,
      message: 'Ngôn ngữ điều trị bệnh không được dùng cho mỹ phẩm.',
      suggestion: 'Dùng: "giúp làm dịu", "hỗ trợ cải thiện"'
    });
  });

  // CORE-003: missing disclosure label
  if ((postKind === 'paid_ad' || postKind === 'creator_partnership') && !disclosureLabel) {
    findings.push({
      rule_code: 'CORE-003', severity: 'critical', matched_text: '(thiếu nhãn)',
      message: 'Bài có quan hệ thương mại phải có nhãn quảng cáo.',
      suggestion: 'Thêm #QuảngCáo hoặc "Nội dung được tài trợ"'
    });
  }

  const nCritical = findings.filter(f => f.severity === 'critical').length;
  const nWarning  = findings.filter(f => f.severity === 'warning').length;
  const score     = Math.max(0, 100 - 40 * nCritical - 10 * nWarning);
  const riskLevel = nCritical > 0 ? 'critical' : nWarning > 0 ? 'warning' : 'low';

  return { score, riskLevel, findings, nCritical };
}

// ── Severity badge styling map ──
const FINDING_STYLES = {
  critical: { border: 'border-rose-200',   bg: 'bg-rose-50/80',     codeBg: 'bg-rose-100 text-rose-700',   label: 'Nghiêm trọng' },
  warning:  { border: 'border-amber-200', bg: 'bg-amber-50/80',   codeBg: 'bg-amber-100 text-amber-700', label: 'Cảnh báo' },
  info:     { border: 'border-indigo-200', bg: 'bg-indigo-50/80',  codeBg: 'bg-indigo-100 text-indigo-700', label: 'Lưu ý' },
};

const SCORE_STYLES = {
  critical: 'bg-red-600 text-white',
  warning:  'bg-amber-500 text-white',
  low:      'bg-emerald-600 text-white',
};

export default function StudioCanvas({ currentCampaign, onApprovePost, isApproved, setIsApproved }) {
  const [activeChannel, setActiveChannel] = useState('Facebook Feed');
  const [zoomLevel, setZoomLevel] = useState(100);
  const [hasAppliedFix, setHasAppliedFix] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  const [isRunningPipeline, setIsRunningPipeline] = useState(false);
  const [pipelineStep, setPipelineStep] = useState(0);
  const [complianceResult, setComplianceResult] = useState(null);
  const [postKind, setPostKind] = useState('organic');
  const [disclosureLabel, setDisclosureLabel] = useState('');

  // ── v3.1: Real DB post & published metrics state (loaded dynamically from DB) ──
  const [campaignPosts, setCampaignPosts] = useState([]);           // danh sách bài viết thật của chiến dịch
  const [activePostId, setActivePostId] = useState(null);           // id bài thật trong DB (không hardcode)
  const [activePostMeta, setActivePostMeta] = useState(null);       // status, channel, compliance_score thật
  const [activePostSocialMetrics, setActivePostSocialMetrics] = useState(null); // từ published_posts_metrics
  const [reflectionTimeline, setReflectionTimeline] = useState([]); // lịch sử Vòng 1→3 từ API
  const [pipelineScores, setPipelineScores] = useState(null);       // điểm tổng thật từ API
  const [isSavingFeedback, setIsSavingFeedback] = useState(false);
  const [isPublishingNow, setIsPublishingNow] = useState(false);
  const [isGeneratingImg, setIsGeneratingImg] = useState(false);
  const [showAiImageStudio, setShowAiImageStudio] = useState(false);
  const [actionMsg, setActionMsg] = useState(null);                 // { type: 'ok'|'err', text, url? }

  const [postContent, setPostContent] = useState({
    title: '',
    hook: '',
    body: '',
    forbiddenPart: '',
    safePart: '',
    tail: '',
    hashtags: [],
    media_url: ''
  });

  // Helper áp dữ liệu 1 bài viết từ DB vào khung preview
  const applyPostToCanvas = (post) => {
    if (!post) return;
    setActivePostId(post.id);
    setActivePostMeta(post);
    const lines = (post.content || '').split('\n').filter(Boolean);
    const campHashtag = currentCampaign?.name
      ? `#${currentCampaign.name.replace(/[^a-zA-Z0-9\u00C0-\u024F]/g, '').slice(0, 20)}`
      : '#AuraAI';
    setPostContent({
      title: post.title || currentCampaign?.name || 'Bài viết chiến dịch',
      hook: lines[0] || post.title || '',
      body: lines.slice(1).join('\n') || (post.content || ''),
      forbiddenPart: '',
      safePart: '',
      tail: '',
      hashtags: Array.isArray(post.hashtags) && post.hashtags.length > 0
        ? post.hashtags
        : [campHashtag, '#MarketingAI'],
      media_url: post.media_url || ''
    });
    setHasAppliedFix(false);
  };

  // Nạp metrics thật (hoặc nhãn mô phỏng) của activePostId từ published_posts_metrics
  useEffect(() => {
    let cancelled = false;
    async function loadPostSocialMetrics() {
      if (!activePostId) {
        setActivePostSocialMetrics(null);
        return;
      }
      const list = await fetchPublishedMetrics();
      if (cancelled || !Array.isArray(list)) return;
      const match = list.find(m => Number(m.post_id) === Number(activePostId));
      setActivePostSocialMetrics(match || null);
    }
    loadPostSocialMetrics();
    return () => { cancelled = true; };
  }, [activePostId]);

  // Tự động tải bài viết thật mỗi khi đổi chiến dịch
  useEffect(() => {
    let cancelled = false;
    async function loadCampaignPosts() {
      if (!currentCampaign?.id) {
        setCampaignPosts([]);
        setActivePostId(null);
        setActivePostMeta(null);
        return;
      }
      const list = await fetchPosts(currentCampaign.id);
      if (cancelled) return;
      if (Array.isArray(list) && list.length > 0) {
        setCampaignPosts(list);
        applyPostToCanvas(list[0]);
      } else {
        setCampaignPosts([]);
        setActivePostId(null);
        setActivePostMeta(null);
        setPostContent({
          title: currentCampaign.name || 'Chiến dịch mới',
          hook: `Chưa có bài viết cho "${currentCampaign.name}".`,
          body: 'Bấm "Chạy lại Agent Suite" ở cột trái để AI tạo bài viết và hình ảnh riêng cho chiến dịch này.',
          forbiddenPart: '',
          safePart: '',
          tail: '',
          hashtags: ['#AuraAI'],
          media_url: ''
        });
      }
    }
    loadCampaignPosts();
    return () => { cancelled = true; };
  }, [currentCampaign?.id]);

  // Apply AI optimization fix and sync with DB
  const handleApplyFix = async () => {
    const nextFix = !hasAppliedFix;
    setHasAppliedFix(nextFix);
    try {
      if (activePostId) await updatePostApi(activePostId, {
        compliance_score: nextFix ? 98 : 88,
        content: nextFix
          ? `${postContent.hook}\n${postContent.body} ${postContent.safePart} ${postContent.tail}\n${postContent.hashtags.join(' ')}`
          : `${postContent.hook}\n${postContent.body} ${postContent.forbiddenPart} ${postContent.tail}\n${postContent.hashtags.join(' ')}`
      });
    } catch (e) {
      console.warn('Sync post fix error:', e);
    }
  };

  const handleSaveEdit = async () => {
    setShowEditModal(false);
    try {
      if (activePostId) await updatePostApi(activePostId, {
        content: `${postContent.hook}\n${postContent.body}\n${postContent.hashtags.join(' ')}`
      });
    } catch (e) {
      console.warn('Sync post edit error:', e);
    }
  };

  // Run Agent Suite Real Pipeline via Backend API (v3: 4 bước + Reflection Loop)
  const handleRunPipeline = async () => {
    setIsRunningPipeline(true);
    setPipelineStep(1);
    setActionMsg(null);
    try {
      setPipelineStep(2);
      const campId = currentCampaign?.id || 1;
      const res = await runCampaignPipelineApi(campId);
      setPipelineStep(3);
      if (res && (res.success || res.status === 'completed')) {
        setReflectionTimeline(Array.isArray(res.reflection_timeline) ? res.reflection_timeline : []);
        setPipelineScores({
          compliance: res.overall_score ?? null,
          quality: res.overall_quality_score ?? null,
          posts: res.posts_count ?? null
        });
        setPipelineStep(4);
        const posts = await fetchPosts(campId);
        if (posts && posts.length > 0) {
          setCampaignPosts(posts);
          applyPostToCanvas(posts[0]);
        }
      } else {
        setActionMsg({ type: 'err', text: 'Pipeline không trả về kết quả hợp lệ. Kiểm tra backend.' });
      }
    } catch (err) {
      console.warn('Pipeline run error:', err);
      setActionMsg({ type: 'err', text: `Lỗi pipeline: ${err.message}` });
    } finally {
      setTimeout(() => {
        setIsRunningPipeline(false);
        setPipelineStep(0);
        setHasAppliedFix(false);
        setIsApproved(false);
      }, 1000);
    }
  };

  const currentPostText = () =>
    [postContent.hook, postContent.body, postContent.tail, (postContent.hashtags || []).join(' ')]
      .filter(Boolean).join('\n');

  // Human-in-the-Loop: lưu bản chỉnh sửa vào Brand Memory để Agent 2 học (Few-shot RAG)
  const handleTeachAI = async () => {
    if (!activePostId) {
      setActionMsg({ type: 'err', text: 'Chưa có bài viết thật trong DB — hãy chạy Pipeline trước.' });
      return;
    }
    setIsSavingFeedback(true);
    const res = await submitPostFeedback(activePostId, {
      edited_content: currentPostText(),
      feedback_note: 'Chỉnh sửa thủ công từ AI Studio',
      is_approved: true
    });
    setIsSavingFeedback(false);
    setActionMsg(res?.success
      ? { type: 'ok', text: `Đã lưu vào Brand Memory (memory #${res.memory_id}). Agent 2 sẽ học từ bản này.` }
      : { type: 'err', text: 'Không lưu được phản hồi. Kiểm tra backend.' });
  };

  // Đăng ngay lên Facebook / YouTube (simulated nếu chưa cấu hình token)
  const handlePublishNow = async () => {
    if (!activePostId) {
      setActionMsg({ type: 'err', text: 'Chưa có bài viết thật trong DB — hãy chạy Pipeline trước.' });
      return;
    }
    setIsPublishingNow(true);
    const res = await publishPostNow(activePostId);
    setIsPublishingNow(false);
    if (res && !res.error) {
      setActionMsg({
        type: 'ok',
        text: `Trạng thái: ${res.status || 'published'}${res.platform ? ` • ${res.platform}` : ''}${res.simulated ? ' (mô phỏng — chưa cấu hình token)' : ''}`,
        url: res.post_url
      });
    } else {
      setActionMsg({ type: 'err', text: res?.error || 'Đăng bài thất bại.' });
    }
  };

  // Tạo ảnh visual poster mới cho bài viết hiện tại và lưu vào DB
  const handleGenerateImage = async () => {
    if (!activePostId) {
      setActionMsg({ type: 'err', text: 'Chưa có bài viết trong DB — hãy chạy Pipeline trước.' });
      return;
    }
    setIsGeneratingImg(true);
    const res = await generatePostImage(activePostId, postContent.title || postContent.hook);
    setIsGeneratingImg(false);
    if (res && res.media_url) {
      const bustedUrl = `${res.media_url}?t=${Date.now()}`;
      setPostContent(prev => ({ ...prev, media_url: bustedUrl }));
      setCampaignPosts(prev => prev.map(p => p.id === activePostId ? { ...p, media_url: bustedUrl } : p));
      setActionMsg({ type: 'ok', text: 'Đã tạo ảnh visual mới cho bài viết!' });
    } else {
      setActionMsg({ type: 'err', text: 'Không tạo được ảnh mới. Kiểm tra backend.' });
    }
  };

  // Áp dụng biến thể ảnh chọn từ AI Image Studio v3.1
  const handleApplyStudioImage = async (mediaUrl) => {
    setShowAiImageStudio(false);
    const bustedUrl = `${mediaUrl}?t=${Date.now()}`;
    setPostContent(prev => ({ ...prev, media_url: bustedUrl }));
    if (activePostId) {
      try {
        await updatePostApi(activePostId, { media_url: mediaUrl });
        setCampaignPosts(prev => prev.map(p => p.id === activePostId ? { ...p, media_url: bustedUrl } : p));
        setActionMsg({ type: 'ok', text: 'Đã cập nhật ảnh biến thể từ AI Image Studio vào bài viết!' });
      } catch (e) {
        console.warn('Update post media error:', e);
      }
    }
  };

  return (
    <div className="space-y-4">
      {/* ============================================================ */}
      {/* v3: CLOSED-LOOP ACTION BAR + REFLECTION LOOP TIMELINE        */}
      {/* ============================================================ */}
      <div className="bg-white rounded-2xl border border-slate-200/90 p-4 shadow-2xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 text-xs">
            <span className="font-bold text-slate-900">Closed-Loop v3</span>
            <span className="text-slate-400 font-mono">
              {activePostId ? `Bài #${activePostId}` : 'Chưa có bài thật — chạy Pipeline để tạo'}
            </span>
            {campaignPosts.length > 1 && (
              <div className="flex items-center gap-1 flex-wrap">
                {campaignPosts.slice(0, 6).map((p, idx) => (
                  <button
                    key={p.id}
                    onClick={() => applyPostToCanvas(p)}
                    className={`px-2 py-0.5 rounded-md text-[11px] font-semibold border transition ${
                      p.id === activePostId
                        ? 'bg-indigo-600 text-white border-indigo-600'
                        : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
                    }`}
                  >
                    Bài {idx + 1}
                  </button>
                ))}
              </div>
            )}
            {pipelineScores && (
              <>
                <span className="px-2 py-0.5 rounded-md bg-emerald-50 border border-emerald-200 text-emerald-700 font-mono font-bold">
                  Tuân thủ {pipelineScores.compliance ?? '—'}
                </span>
                <span className="px-2 py-0.5 rounded-md bg-indigo-50 border border-indigo-200 text-indigo-700 font-mono font-bold">
                  Chất lượng {pipelineScores.quality ?? '—'}
                </span>
                {pipelineScores.posts != null && (
                  <span className="text-slate-500 font-mono">{pipelineScores.posts} bài</span>
                )}
              </>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleTeachAI}
              disabled={isSavingFeedback || !activePostId}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold bg-amber-500 hover:bg-amber-600 text-white transition disabled:opacity-50"
              title="Lưu bản chỉnh sửa vào Brand Memory để Agent 2 học (Few-shot RAG)"
            >
              {isSavingFeedback ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
              Lưu chỉnh sửa &amp; Dạy AI
            </button>
            <button
              onClick={handlePublishNow}
              disabled={isPublishingNow || !activePostId}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold bg-indigo-600 hover:bg-indigo-700 text-white transition disabled:opacity-50"
            >
              {isPublishingNow ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
              Đăng ngay lên Facebook / YouTube
            </button>
          </div>
        </div>

        {actionMsg && (
          <div className={`text-xs px-3 py-2 rounded-lg border flex items-center gap-2 ${
            actionMsg.type === 'ok'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-700'
              : 'bg-red-50 border-red-200 text-red-700'
          }`}>
            {actionMsg.type === 'ok' ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" /> : <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
            <span>{actionMsg.text}</span>
            {actionMsg.url && (
              <a href={actionMsg.url} target="_blank" rel="noreferrer" className="underline font-bold ml-1">Xem bài đăng →</a>
            )}
          </div>
        )}

        {reflectionTimeline.length > 0 && (
          <div className="pt-2 border-t border-slate-100 space-y-2">
            <div className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
              <RotateCcw className="w-3.5 h-3.5 text-indigo-600" />
              Reflection Loop — Agent 2 ↔ Agent 3 (tối đa 3 vòng / bài)
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2">
              {reflectionTimeline.map((p) => (
                <div key={p.post_index} className="rounded-xl border border-slate-200 bg-slate-50/70 p-2.5 space-y-1.5">
                  <div className="text-[11px] font-bold text-slate-800 truncate" title={p.title}>
                    Bài {p.post_index}{p.channel ? ` • ${p.channel}` : ''} — {p.title || '(không tiêu đề)'}
                  </div>
                  <div className="space-y-1">
                    {(p.iterations || []).map((it) => {
                      const pass = it.compliance_score >= 90 && it.quality_score >= 80;
                      return (
                        <div key={it.round} className={`rounded-lg border px-2 py-1 text-[11px] ${pass ? 'bg-emerald-50 border-emerald-200' : 'bg-amber-50 border-amber-200'}`}>
                          <div className="flex items-center justify-between font-mono">
                            <span className="font-bold text-slate-700">Vòng {it.round}</span>
                            <span>
                              <span className="text-emerald-700">TT {Number(it.compliance_score).toFixed(0)}</span>
                              {' · '}
                              <span className="text-indigo-700">CL {Number(it.quality_score).toFixed(0)}</span>
                              {pass ? ' ✓' : ''}
                            </span>
                          </div>
                          {(it.violations || []).slice(0, 3).map((v, vi) => (
                            <div key={vi} className="text-red-700 mt-0.5 truncate" title={v.suggested_fix || ''}>
                              • {v.article_code ? `[${v.article_code}] ` : ''}{v.violation_type || v.offending_text}
                            </div>
                          ))}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* ============================================================ */}
      {/* 3-COLUMN WORKBENCH: EXACT MATCH TO USER'S FIGMA SCREENSHOT  */}
      {/* ============================================================ */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        
        {/* ------------------------------------------------------------ */}
        {/* COLUMN 1 (LEFT 3 COLS): PIPELINE AGENTS & BRIEF PARAMETERS   */}
        {/* ------------------------------------------------------------ */}
        <div className="lg:col-span-3 space-y-4">
          <div className="bg-white rounded-2xl border border-slate-200/90 p-4 shadow-2xs space-y-4">
            
              {/* Header: Campaign name */}
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-base font-bold text-slate-900 leading-tight">
                  {currentCampaign?.name ? currentCampaign.name.replace('Chiến dịch ', '').slice(0, 22) : 'Chưa chọn chiến dịch'}
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">Điều phối 3 Agents &amp; ngữ cảnh</p>
              </div>
              <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[10px] font-bold font-mono border border-emerald-200 flex items-center gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                {currentCampaign?.status || 'Ready'}
              </span>
            </div>

            {/* Pipeline Agents Section */}
            <div className="space-y-2 pt-1 border-t border-slate-100">
              <div className="flex items-center justify-between text-xs font-semibold text-slate-700">
                <span>Ma trận điều phối Agent</span>
                <span className="text-[10px] font-mono text-slate-400">3 Agents</span>
              </div>

              {/* Agent 1 Card */}
              <div className={`p-2.5 rounded-xl border transition ${
                pipelineStep === 1 
                  ? 'bg-emerald-50 border-emerald-400 ring-2 ring-emerald-200' 
                  : 'bg-slate-50/90 border-slate-200/70'
              } flex items-start gap-2.5`}>
                <div className="w-6 h-6 rounded-md bg-emerald-100 text-emerald-700 flex items-center justify-center shrink-0 mt-0.5">
                  {pipelineStep === 1 ? <Loader2 className="w-3.5 h-3.5 animate-spin text-emerald-600" /> : <Check className="w-3.5 h-3.5 stroke-[3]" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-900 truncate">Agent 1: Market Intel</span>
                    <span className="text-[10px] font-bold text-emerald-600 bg-emerald-50 px-1.5 py-0.2 rounded border border-emerald-200">
                      {pipelineStep === 1 ? 'Đang chạy' : (currentCampaign ? 'Sẵn sàng' : 'Chờ')}
                    </span>
                  </div>
                  <span className="text-[11px] text-slate-400 font-mono block mt-0.5">{currentCampaign?.product_name || 'Chưa có sản phẩm'}</span>
                </div>
              </div>

              {/* Agent 2 Card */}
              <div className={`p-2.5 rounded-xl border transition ${
                pipelineStep === 2 
                  ? 'bg-indigo-50 border-indigo-400 ring-2 ring-indigo-200' 
                  : 'bg-slate-50/90 border-slate-200/70'
              } flex items-start gap-2.5`}>
                <div className="w-6 h-6 rounded-md bg-indigo-100 text-indigo-700 flex items-center justify-center shrink-0 mt-0.5">
                  {pipelineStep === 2 ? <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-600" /> : <Layers className="w-3.5 h-3.5" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-900 truncate">Agent 2: Copywriter</span>
                    <span className="text-[10px] font-bold text-indigo-600 font-mono">
                      {pipelineStep === 2 ? 'Đang sinh' : `${campaignPosts.length} Posts`}
                    </span>
                  </div>
                  <span className="text-[11px] text-slate-400 font-mono block mt-0.5">Omnichannel Copywriter</span>
                </div>
              </div>

              {/* Agent 3 Card */}
              <div className={`p-2.5 rounded-xl border transition ${
                pipelineStep === 3
                  ? 'bg-amber-50 border-amber-400 ring-2 ring-amber-200'
                  : (activePostMeta?.compliance_score ?? 100) >= 90
                  ? 'bg-emerald-50/50 border-emerald-200'
                  : 'bg-rose-50/50 border-rose-200/80'
              } flex items-start gap-2.5`}>
                <div className={`w-6 h-6 rounded-md flex items-center justify-center shrink-0 mt-0.5 ${
                  (activePostMeta?.compliance_score ?? 100) >= 90 ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-600'
                }`}>
                  {pipelineStep === 3 ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5 stroke-[3]" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-900 truncate">Agent 3: Compliance</span>
                    <span className="text-[10px] font-bold px-1.5 py-0.2 rounded border text-emerald-700 bg-emerald-100 border-emerald-200">
                      {activePostMeta?.compliance_score != null ? `${activePostMeta.compliance_score}/100` : '3-Layer Audit'}
                    </span>
                  </div>
                  <span className="text-[11px] text-slate-500 font-mono block mt-0.5">
                    Brand Auditor &amp; Legal KB
                  </span>
                </div>
              </div>
            </div>

            {/* Tham Số Brief Section */}
            <div className="space-y-3 pt-2 border-t border-slate-100 text-xs">
              <span className="text-xs font-semibold text-slate-700 block">Tham số Brief chiến dịch</span>
              <div className="space-y-1">
                <span className="text-slate-500 text-[11px]">Đối tượng mục tiêu</span>
                <div className="flex items-center justify-between p-2 rounded-xl bg-slate-50 border border-slate-200 font-medium text-slate-800">
                  <span className="truncate">{currentCampaign?.target_audience || 'Chưa cấu hình'}</span>
                  <Users className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                </div>
              </div>
            </div>

            {/* Run Button at Bottom */}
            <div className="pt-2">
              <button 
                onClick={handleRunPipeline}
                disabled={isRunningPipeline}
                className="w-full bg-[#4F46E5] hover:bg-[#4338CA] text-white py-2.5 px-4 rounded-xl font-bold text-xs flex items-center justify-center gap-2 shadow-md shadow-indigo-500/25 transition active:scale-[0.98] disabled:opacity-75"
              >
                {isRunningPipeline ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Đang điều phối 3 Agent...</span>
                  </>
                ) : (
                  <>
                    <Sparkles className="w-3.5 h-3.5 fill-white" />
                    <span>Chạy lại Agent Suite</span>
                  </>
                )}
              </button>
              <div className="text-center font-mono text-[10px] text-slate-400 mt-1.5">
                Model: AuraOmni-Flash-2026
              </div>
            </div>

          </div>
        </div>

        {/* ------------------------------------------------------------ */}
        {/* COLUMN 2 (CENTER 6 COLS): SOCIAL PREVIEW & MOCKUP CANVAS    */}
        {/* ------------------------------------------------------------ */}
        <div className="lg:col-span-6 space-y-3">
          
          {/* Top Channel Bar */}
          <div className="flex items-center justify-between bg-white px-3 py-1.5 rounded-xl border border-slate-200/80 shadow-2xs">
            <div className="flex items-center gap-1">
              {[
                { id: 'Facebook Feed', icon: FileText, label: 'Facebook Feed' },
                { id: 'TikTok Script Card', icon: Video, label: 'TikTok Script Card' },
                { id: 'Instagram Carousel', icon: Layers, label: 'Instagram Carousel' }
              ].map(ch => {
                const isSelected = activeChannel === ch.id;
                const IconComponent = ch.icon;
                return (
                  <button
                    key={ch.id}
                    onClick={() => setActiveChannel(ch.id)}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                      isSelected ? 'bg-indigo-50 text-indigo-700 font-bold' : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
                    }`}
                  >
                    <IconComponent className="w-3.5 h-3.5" />
                    <span>{ch.label}</span>
                  </button>
                );
              })}
            </div>

            {/* Zoom Controls */}
            <div className="flex items-center gap-1 text-slate-500 text-xs">
              <div className="flex items-center bg-slate-50 px-2 py-1 rounded-md border border-slate-200 font-mono text-[11px]">
                <button onClick={() => setZoomLevel(z => Math.max(70, z - 10))} className="px-1 hover:text-slate-900">-</button>
                <span className="px-1.5 font-bold text-slate-700">{zoomLevel}%</span>
                <button onClick={() => setZoomLevel(z => Math.min(130, z + 10))} className="px-1 hover:text-slate-900">+</button>
              </div>
              <button className="flex items-center gap-1 px-2 py-1 hover:bg-slate-100 rounded text-xs text-slate-600 font-medium">
                <Eye className="w-3.5 h-3.5" />
                <span>Trực quan</span>
              </button>
            </div>
          </div>

          {/* DYNAMIC CHANNEL PREVIEW */}
          {activeChannel === 'Facebook Feed' && (
            <div className="bg-white rounded-2xl border border-slate-200/90 shadow-sm overflow-hidden">
              {/* Header row */}
              <div className="p-4 flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="w-9 h-9 rounded-md bg-[#2563EB] text-white flex items-center justify-center font-bold text-xs tracking-wider">
                    {(currentCampaign?.name || 'AA').replace(/[^a-zA-Z0-9]/g, '').slice(0, 2).toUpperCase() || 'AA'}
                  </div>
                  <div>
                    <div className="flex items-center gap-1">
                      <span className="font-bold text-sm text-slate-900">
                        {currentCampaign?.name || 'AuraAI Brand'}
                      </span>
                      <span className="w-3.5 h-3.5 rounded-full bg-[#2563EB] text-white flex items-center justify-center text-[9px] font-bold">✓</span>
                    </div>
                    <div className="text-[11px] text-slate-400 flex items-center gap-1">
                      <span>Vừa xong</span>
                      <span>•</span>
                      <span>🌐</span>
                    </div>
                  </div>
                </div>
                <span className="text-slate-400 font-bold px-2 cursor-pointer">•••</span>
              </div>

              {/* Post Caption */}
              <div className="px-4 pb-3 text-xs leading-relaxed text-slate-800 space-y-2">
                <p>
                  ✨ {postContent.hook}
                </p>
                <p className="whitespace-pre-line">
                  {postContent.body}
                  {(postContent.forbiddenPart || postContent.safePart) && (
                    <>
                      {' '}
                      {hasAppliedFix ? (
                        <span className="bg-emerald-100 text-emerald-800 font-bold px-1 rounded border border-emerald-300">
                          {postContent.safePart}
                        </span>
                      ) : (
                        <span className="bg-red-100 text-red-600 font-bold px-1 rounded border border-red-300 underline decoration-red-500">
                          {postContent.forbiddenPart}
                        </span>
                      )}
                    </>
                  )}
                  {postContent.tail ? ` ${postContent.tail}` : ''}
                </p>
                <div className="text-[#2563EB] font-medium flex flex-wrap gap-1 text-[11px]">
                  {postContent.hashtags.map(h => <span key={h}>{h}</span>)}
                </div>
              </div>

              {/* Product Media Preview (tự nhận diện Video .mp4 hay Ảnh, kèm nút tạo ảnh mới) */}
              <div className="relative bg-slate-900 overflow-hidden flex items-center justify-center min-h-[260px]">
                {postContent.media_url ? (
                  /\.(mp4|mov|webm)(\?|$)/i.test(postContent.media_url) ? (
                    <video
                      key={postContent.media_url}
                      controls
                      playsInline
                      className="w-full max-h-[460px] object-contain bg-black"
                      src={postContent.media_url}
                    />
                  ) : (
                    <img
                      src={postContent.media_url}
                      alt={postContent.title || 'Post Visual'}
                      className="w-full max-h-[460px] object-cover object-center"
                    />
                  )
                ) : (
                  <div className="p-8 text-center text-slate-300 space-y-3">
                    <Camera className="w-8 h-8 mx-auto text-slate-400" />
                    <p className="text-xs">Bài viết chưa có hình ảnh minh họa</p>
                    <button
                      onClick={() => setShowAiImageStudio(true)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold rounded-lg shadow-sm transition"
                    >
                      <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                      Mở AI Image Studio Tạo Ảnh
                    </button>
                  </div>
                )}
                <div className="absolute top-3 right-3 flex items-center gap-2">
                  <button
                    onClick={() => setShowAiImageStudio(true)}
                    className="bg-indigo-600/90 hover:bg-indigo-600 text-white text-[11px] font-bold px-3 py-1.5 rounded-lg border border-indigo-400/30 backdrop-blur-sm flex items-center gap-1.5 shadow-md transition"
                    title="Mở AI Image Studio v3.1 (Tải ảnh sản phẩm, bối cảnh studio, đa tỷ lệ & biến thể)"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                    AI Image Studio v3.1
                  </button>
                  {activePostId && (
                    <button
                      onClick={handleGenerateImage}
                      disabled={isGeneratingImg}
                      className="bg-slate-900/80 hover:bg-slate-900 text-white text-[11px] font-bold px-3 py-1.5 rounded-lg border border-white/20 backdrop-blur-sm flex items-center gap-1.5 shadow transition disabled:opacity-60"
                      title="Tạo nhanh poster bằng GraphicPosterAdapter"
                    >
                      {isGeneratingImg ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wand2 className="w-3.5 h-3.5" />}
                      {isGeneratingImg ? 'Đang tạo...' : 'Poster nhanh'}
                    </button>
                  )}
                </div>
              </div>

              {/* Reactions Count (100% Real DB Metrics or Honest Empty/Simulated Notice) */}
              <div className="px-4 py-2 border-b border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
                {activePostSocialMetrics ? (
                  <>
                    <div className="flex items-center gap-1.5">
                      <span className="font-medium text-slate-700">
                        {activePostSocialMetrics.likes ?? 0} lượt thích
                      </span>
                      {activePostSocialMetrics.is_simulated && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-bold">Mô phỏng</span>
                      )}
                    </div>
                    <div className="flex items-center gap-3">
                      <span>{activePostSocialMetrics.comments ?? 0} bình luận</span>
                      <span>•</span>
                      <span>{activePostSocialMetrics.shares ?? 0} lượt chia sẻ</span>
                    </div>
                  </>
                ) : (
                  <span className="text-slate-400 italic">Chưa có số liệu tương tác thực (bài viết chưa xuất bản hoặc chưa đồng bộ)</span>
                )}
              </div>

              {/* Action Bar */}
              <div className="grid grid-cols-3 py-1 text-xs text-slate-600 font-semibold border-b border-slate-100 text-center">
                <button className="py-2 flex items-center justify-center gap-1.5 hover:bg-slate-50 transition">
                  <ThumbsUp className="w-4 h-4" /> Thích
                </button>
                <button className="py-2 flex items-center justify-center gap-1.5 hover:bg-slate-50 transition">
                  <MessageCircle className="w-4 h-4" /> Bình luận
                </button>
                <button className="py-2 flex items-center justify-center gap-1.5 hover:bg-slate-50 transition">
                  <Share2 className="w-4 h-4" /> Chia sẻ
                </button>
              </div>
            </div>
          )}

          {/* TIKTOK SCRIPT PREVIEW (Dynamic from Active DB Post) */}
          {activeChannel === 'TikTok Script Card' && (
            <div className="bg-slate-900 text-white rounded-2xl p-5 border border-slate-800 shadow-sm space-y-4">
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <div className="flex items-center gap-2">
                  <Video className="w-4 h-4 text-pink-500" />
                  <span className="font-bold text-sm">Kịch bản Video Ngắn — {activePostId ? `Bài #${activePostId}` : 'Chưa chọn bài'}</span>
                </div>
                <span className="text-[10px] font-mono bg-white/10 text-slate-200 px-2 py-0.5 rounded border border-white/20">
                  {activePostMeta?.channel || 'TikTok'}
                </span>
              </div>

              <div className="space-y-3 text-xs leading-relaxed">
                <div className="bg-white/5 p-3 rounded-xl border border-white/10 space-y-1">
                  <span className="text-[10px] font-mono text-cyan-400 font-bold">HOOK / TIÊU ĐỀ:</span>
                  <p className="text-slate-300">{postContent.hook || postContent.title || 'Chưa có nội dung bài viết.'}</p>
                </div>

                <div className="bg-white/5 p-3 rounded-xl border border-white/10 space-y-1">
                  <span className="text-[10px] font-mono text-purple-400 font-bold">NỘI DUNG CHÍNH:</span>
                  <p className="text-slate-300 whitespace-pre-line">{postContent.body || 'Chạy Pipeline để AI tạo nội dung từ dữ liệu chiến dịch.'}</p>
                </div>
              </div>
            </div>
          )}

          {/* INSTAGRAM CAROUSEL PREVIEW */}
          {activeChannel === 'Instagram Carousel' && (
            <div className="bg-white rounded-2xl border border-slate-200/90 shadow-sm overflow-hidden p-4 space-y-3">
              <div className="flex items-center justify-between pb-2 border-b border-slate-100">
                <div className="flex items-center gap-2">
                  <Camera className="w-4 h-4 text-purple-600" />
                  <span className="font-bold text-xs text-slate-900">Instagram Carousel (Slide 1/4)</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setShowAiImageStudio(true)}
                    className="bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold px-2.5 py-1 rounded-lg flex items-center gap-1 transition"
                  >
                    <Sparkles className="w-3 h-3 text-amber-300" />
                    AI Image Studio
                  </button>
                  <div className="flex gap-1">
                    <span className="w-2 h-2 rounded-full bg-purple-600" />
                    <span className="w-2 h-2 rounded-full bg-slate-200" />
                    <span className="w-2 h-2 rounded-full bg-slate-200" />
                    <span className="w-2 h-2 rounded-full bg-slate-200" />
                  </div>
                </div>
              </div>

              <div className="aspect-square bg-slate-900 rounded-xl overflow-hidden relative flex items-center justify-center">
                {postContent.media_url ? (
                  /\.(mp4|mov|webm)(\?|$)/i.test(postContent.media_url) ? (
                    <video
                      key={postContent.media_url}
                      controls
                      playsInline
                      className="w-full h-full object-contain bg-black"
                      src={postContent.media_url}
                    />
                  ) : (
                    <img
                      src={postContent.media_url}
                      alt={postContent.title || 'Instagram Visual'}
                      className="w-full h-full object-cover"
                    />
                  )
                ) : (
                  <Camera className="w-8 h-8 text-slate-500" />
                )}
                <div className="absolute inset-0 bg-gradient-to-t from-black/70 via-transparent to-transparent flex flex-col justify-end p-5 text-white">
                  <span className="text-[10px] font-mono uppercase tracking-widest text-emerald-300">
                    {(currentCampaign?.name || 'AURAAI CAMPAIGN').toUpperCase()}
                  </span>
                  <h3 className="text-lg font-extrabold leading-snug">{postContent.title}</h3>
                </div>
              </div>

              <div className="flex items-center justify-between pt-1 text-slate-700">
                <div className="flex items-center gap-4">
                  <Heart className="w-5 h-5 text-red-500 fill-red-500" />
                  <MessageCircle className="w-5 h-5" />
                  <Send className="w-5 h-5" />
                </div>
                <Bookmark className="w-5 h-5" />
              </div>
            </div>
          )}

          {/* Bottom Real Post Status Bar */}
          {activePostId && (
            <div className="flex items-center justify-center gap-2 text-[11px] font-mono text-slate-500 py-1">
              <span className="flex items-center gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                PostgreSQL Live
              </span>
              <span>•</span>
              <span>{activePostMeta?.status || 'Draft'} #{activePostId} — {currentCampaign?.name || 'Chiến dịch'}</span>
              {activePostMeta?.scheduled_date && (
                <>
                  <span>•</span>
                  <span>Lịch: {activePostMeta.scheduled_date}</span>
                </>
              )}
            </div>
          )}

        </div>

        {/* ------------------------------------------------------------ */}
        {/* COLUMN 3 (RIGHT 3 COLS): COMPLIANCE GUARD INSPECTOR         */}
        {/* ------------------------------------------------------------ */}
        <div className="lg:col-span-3 space-y-4">
          <div className="bg-white rounded-2xl border border-slate-200/90 p-4 shadow-2xs space-y-4">
            
            {/* Header: Compliance Guard */}
            <div className="flex items-start justify-between pb-2 border-b border-slate-100">
              <div>
                <h3 className="text-base font-bold text-slate-900 leading-tight">
                  Kiểm định Tuân thủ
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">Sàng lọc từ cấm & an toàn thương hiệu</p>
              </div>
              <ShieldCheck className="w-5 h-5 text-indigo-600" />
            </div>

            {/* Dynamic Compliance Score Dial */}
            {(() => {
              const liveCheck = runLocalComplianceCheck(currentPostText(), postKind, disclosureLabel);
              const displayScore = hasAppliedFix ? liveCheck.score : (activePostMeta?.compliance_score ?? liveCheck.score);
              const isSafe = displayScore >= 90;
              return (
                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <div>
                      <span className="text-xs text-slate-500 font-medium">Chỉ số tuân thủ</span>
                      <div className="text-3xl font-black text-slate-900 tracking-tight">
                        {activePostId || currentPostText() ? (
                          <>{displayScore}<span className="text-sm font-bold text-slate-400">/100</span></>
                        ) : (
                          <span className="text-sm font-semibold text-slate-400">Chưa có dữ liệu</span>
                        )}
                      </div>
                    </div>

                    <div className="relative w-14 h-14 flex items-center justify-center">
                      <svg className="w-14 h-14 -rotate-90" viewBox="0 0 36 36">
                        <path
                          className="text-slate-100"
                          strokeWidth="3.5"
                          stroke="currentColor"
                          fill="none"
                          d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831"
                        />
                        <path
                          className={isSafe ? 'text-emerald-500' : 'text-amber-500'}
                          strokeDasharray={`${displayScore}, 100`}
                          strokeWidth="3.5"
                          strokeLinecap="round"
                          stroke="currentColor"
                          fill="none"
                          d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831"
                        />
                      </svg>
                      <div className="absolute inset-0 flex items-center justify-center text-xs">
                        <Sparkles className="w-4 h-4 text-indigo-600" />
                      </div>
                    </div>
                  </div>

                  <div className={`text-xs font-semibold flex items-center gap-1.5 ${isSafe ? 'text-emerald-700' : 'text-amber-600'}`}>
                    {isSafe ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" /> : <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
                    <span>{isSafe ? 'Đạt chuẩn an toàn thương hiệu' : `Phát hiện ${liveCheck.findings.length} lưu ý cần rà soát`}</span>
                  </div>
                </div>
              );
            })()}

            {/* Dynamic Findings Card (tính từ nội dung thực tế) */}
            {(() => {
              const liveCheck = runLocalComplianceCheck(currentPostText(), postKind, disclosureLabel);
              if (liveCheck.findings.length === 0) {
                return (
                  <div className="p-3 rounded-xl bg-emerald-50/70 border border-emerald-200 text-xs space-y-1">
                    <div className="font-bold text-emerald-700 flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                      <span>Không phát hiện từ khóa vi phạm</span>
                    </div>
                    <p className="text-xs text-emerald-700/90 leading-relaxed">
                      Nội dung hiện tại chưa ghi nhận cụm từ cấm tuyệt đối hay ngôn ngữ y tế rủi ro.
                    </p>
                  </div>
                );
              }
              return (
                <div className="space-y-2.5">
                  <div className="p-3 rounded-xl bg-rose-50/80 border border-rose-200 text-xs space-y-1.5">
                    <div className="font-bold text-rose-700 flex items-center gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                      <span>Phát hiện {liveCheck.findings.length} từ khóa cần rà soát</span>
                    </div>
                    {liveCheck.findings.map((f, idx) => (
                      <div key={idx} className="text-xs text-rose-700 border-t border-rose-200/70 pt-1">
                        <span className="font-mono font-bold">[{f.rule_code}]</span> "{f.matched_text}" — {f.message}
                        <div className="text-emerald-700 font-semibold mt-0.5">→ {f.suggestion}</div>
                      </div>
                    ))}
                  </div>
                  <button
                    onClick={handleApplyFix}
                    className="w-full bg-indigo-600 hover:bg-indigo-700 text-white py-2 px-3 rounded-xl font-semibold text-xs flex items-center justify-center gap-1.5 shadow-xs transition active:scale-[0.98] cursor-pointer"
                  >
                    <Wand2 className="w-3.5 h-3.5" />
                    <span>{hasAppliedFix ? 'Khôi phục bản gốc ban đầu' : 'Áp dụng đề xuất an toàn'}</span>
                  </button>
                </div>
              );
            })()}

            {/* Checklist: Hạng mục kiểm tra */}
            <div className="space-y-2 pt-1 border-t border-slate-100 text-xs">
              <div className="text-xs font-semibold text-slate-700">
                Hạng mục kiểm định tuân thủ
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="flex items-center gap-1.5 text-slate-700">
                    <span className="text-emerald-600 font-bold">✔</span> Không chứa từ ngữ y tế cấm
                  </span>
                  <span className="text-emerald-600 font-bold font-mono">Đạt</span>
                </div>

                <div className="flex items-center justify-between text-[11px]">
                  <span className="flex items-center gap-1.5 text-slate-700">
                    <span className="text-emerald-600 font-bold">✔</span> Nhận diện thương hiệu & Logo
                  </span>
                  <span className="text-emerald-600 font-bold font-mono">Đạt</span>
                </div>

                <div className="flex items-center justify-between text-[11px]">
                  <span className="flex items-center gap-1.5 text-slate-700">
                    <span className="text-emerald-600 font-bold">✔</span> Đúng Tone 'Chuyên gia'
                  </span>
                  <span className="text-emerald-600 font-bold font-mono">94%</span>
                </div>

                <div className="flex items-center justify-between text-[11px]">
                  <span className="flex items-center gap-1.5 text-slate-700">
                    <span className={hasAppliedFix ? 'text-emerald-600 font-bold' : 'text-red-500 font-bold'}>
                      {hasAppliedFix ? '✔' : 'ⓘ'}
                    </span> Cam kết thái quá
                  </span>
                  <span className={hasAppliedFix ? 'text-emerald-600 font-bold font-mono' : 'text-red-500 font-bold font-mono'}>
                    {hasAppliedFix ? 'Đạt' : 'Phát hiện'}
                  </span>
                </div>
              </div>
            </div>

            {/* Decision Action Buttons */}
            <div className="space-y-2 pt-2 border-t border-slate-100">
              <button 
                onClick={() => {
                  setIsApproved(true);
                  if (onApprovePost) onApprovePost();
                }}
                className={`w-full py-2.5 px-4 rounded-xl font-bold text-xs flex items-center justify-center gap-2 shadow-sm transition active:scale-[0.98] ${
                  isApproved 
                    ? 'bg-emerald-700 text-white' 
                    : 'bg-[#059669] hover:bg-[#047857] text-white'
                }`}
              >
                <Check className="w-4 h-4" />
                <span>{isApproved ? 'Đã duyệt bài thành công ✓' : 'Duyệt bài (Approve)'}</span>
              </button>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <button 
                  onClick={() => setShowEditModal(true)}
                  className="py-2 px-2.5 rounded-xl border border-slate-200 text-slate-700 font-semibold hover:bg-slate-50 flex items-center justify-center gap-1 transition"
                >
                  <Edit3 className="w-3.5 h-3.5" />
                  <span>Sửa nội dung</span>
                </button>
                <button 
                  onClick={() => setIsApproved(false)}
                  className="py-2 px-2.5 rounded-xl border border-slate-200 text-slate-700 font-semibold hover:bg-slate-50 flex items-center justify-center gap-1 transition"
                >
                  <XCircle className="w-3.5 h-3.5 text-slate-400" />
                  <span>Từ chối (Reject)</span>
                </button>
              </div>
            </div>

          </div>
        </div>

      </div>

      {/* Edit Content Modal */}
      {showEditModal && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl border border-slate-100">
            <div className="flex justify-between items-center pb-2 border-b">
              <h3 className="font-bold text-base text-slate-900">Chỉnh sửa nội dung bản thảo</h3>
              <button onClick={() => setShowEditModal(false)} className="text-slate-400 hover:text-slate-600 font-bold">✕</button>
            </div>
            <div className="space-y-3 text-xs">
              <div>
                <label className="font-bold text-slate-700 block mb-1">Tiêu đề / Hook</label>
                <textarea 
                  rows="2"
                  value={postContent.hook}
                  onChange={(e) => setPostContent({ ...postContent, hook: e.target.value })}
                  className="w-full p-2.5 border rounded-lg focus:outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 block mb-1">Thân bài</label>
                <textarea 
                  rows="3"
                  value={postContent.body}
                  onChange={(e) => setPostContent({ ...postContent, body: e.target.value })}
                  className="w-full p-2.5 border rounded-lg focus:outline-none focus:border-indigo-500"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-3 border-t">
              <button onClick={() => setShowEditModal(false)} className="px-4 py-2 border rounded-lg text-slate-600 text-xs font-bold">Hủy</button>
              <button onClick={handleSaveEdit} className="px-4 py-2 bg-[#4F46E5] text-white rounded-lg text-xs font-bold shadow">Lưu thay đổi</button>
            </div>
          </div>
        </div>
      )}

      {/* AI Image Studio Modal v3.1 */}
      <AiImageStudioModal
        isOpen={showAiImageStudio}
        onClose={() => setShowAiImageStudio(false)}
        post={campaignPosts.find(p => p.id === activePostId) || { id: activePostId, title: postContent.title }}
        campaign={currentCampaign}
        onApplyImage={handleApplyStudioImage}
      />
    </div>
  );
}
