import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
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
  Users,
  Copy,
  Pin,
  ChevronLeft,
  ChevronRight,
  Type,
  Globe
} from 'lucide-react';

import {
  updatePostApi,
  runCampaignPipelineApi,
  rewritePostStyleApi,
  aiEditPostApi,
  fetchPosts,
  submitPostFeedback,
  publishPostNow,
  generatePostImage,
  fetchPublishedMetrics,
} from '../api';
import AiImageStudioModal from '../components/AiImageStudioModal';

const AD_STYLE_OPTIONS = [
  { id: 'auto_mix', label: 'Đa dạng (Branding + Review + Trend)', short: 'Đa dạng' },
  { id: 'branding', label: 'Branding tối giản (Katinat/Cocoon)', short: 'Branding' },
  { id: 'seeding_review', label: 'Review / Seeding người thật', short: 'Review thật' },
  { id: 'trend_pov', label: 'POV / Bắt trend hài hước', short: 'POV Trend' },
  { id: 'hard_sell', label: 'Ads chốt đơn trực diện', short: 'Chốt đơn' },
  { id: 'minigame', label: 'Minigame / Kéo tương tác', short: 'Tương tác' },
];

const CTA_BUTTON_CHOICES = ['Mua ngay', 'Gửi tin nhắn', 'Tìm hiểu thêm', 'Đặt ngay', 'Nhận ưu đãi', 'Xem thêm'];

const AI_EDIT_PRESETS = [
  'Rút gọn súc tích (3–5 dòng)',
  'Giọng tự nhiên hơn, bớt mùi quảng cáo',
  'Nhấn mạnh giá & điểm bán thực tế',
  'Thêm chi tiết cảm giác dùng thật',
  'Dí dỏm, bắt trend hơn',
  'Sửa an toàn 100% chuẩn Luật Quảng cáo',
];

const AI_EDIT_SCOPES = [
  { id: 'all', label: 'Toàn bộ bài & Ads Kit' },
  { id: 'caption', label: 'Chỉ sửa Caption & Hook' },
  { id: 'ad_kit', label: 'Chỉ sửa Headline, CTA & Comment ghim' },
  { id: 'video_script', label: 'Chỉ sửa Kịch bản quay video' },
];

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

  // CORE-003: missing disclosure label (nhận diện tự động #QuảngCáo / #QuangCao / #ad / được tài trợ trong bài)
  const hasInlineDisclosure = /(?:#quảngcáo|#quangcao|#ad\b|#sponsored\b|được tài trợ|nội dung tài trợ)/i.test(text);
  if ((postKind === 'paid_ad' || postKind === 'creator_partnership') && !disclosureLabel && !hasInlineDisclosure) {
    findings.push({
      rule_code: 'CORE-003', severity: 'critical', matched_text: '(thiếu nhãn)',
      message: 'Bài có quan hệ thương mại phải có nhãn quảng cáo.',
      suggestion: 'Thêm #QuảngCáo hoặc "Nội dung được tài trợ"'
    });
  }

  const nCritical = findings.filter(f => f.severity === 'critical').length;
  const nWarning = findings.filter(f => f.severity === 'warning').length;
  const score = Math.max(0, 100 - 40 * nCritical - 10 * nWarning);
  const riskLevel = nCritical > 0 ? 'critical' : nWarning > 0 ? 'warning' : 'low';

  return { score, riskLevel, findings, nCritical };
}

// ── Severity badge styling map ──
const FINDING_STYLES = {
  critical: { border: 'border-rose-200', bg: 'bg-rose-50/80', codeBg: 'bg-rose-100 text-rose-700', label: 'Nghiêm trọng' },
  warning: { border: 'border-amber-200', bg: 'bg-amber-50/80', codeBg: 'bg-amber-100 text-amber-700', label: 'Cảnh báo' },
  info: { border: 'border-indigo-200', bg: 'bg-indigo-50/80', codeBg: 'bg-indigo-100 text-indigo-700', label: 'Lưu ý' },
};

const SCORE_STYLES = {
  critical: 'bg-red-600 text-white',
  warning: 'bg-amber-500 text-white',
  low: 'bg-emerald-600 text-white',
};

export default function StudioCanvas({ currentCampaign, onApprovePost, onSyncPostStatus, isApproved, setIsApproved }) {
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
  const [isUpdatingStatus, setIsUpdatingStatus] = useState(false);
  const [publishTarget, setPublishTarget] = useState('auto');
  const [isGeneratingImg, setIsGeneratingImg] = useState(false);
  const [showAiImageStudio, setShowAiImageStudio] = useState(false);
  const [actionMsg, setActionMsg] = useState(null);                 // { type: 'ok'|'err', text, url? }
  const [selectedAdStyle, setSelectedAdStyle] = useState('auto_mix');
  const [rewritingStyle, setRewritingStyle] = useState(null);
  const [expandCaption, setExpandCaption] = useState(false);
  const [showVisualOverlay, setShowVisualOverlay] = useState(true);
  const [activeSlideIdx, setActiveSlideIdx] = useState(0);
  const [copiedKey, setCopiedKey] = useState('');

  // Modal "Sửa nội dung": hỗ trợ 2 chế độ "Tự gõ chỉnh sửa" & "Sửa bằng AI"
  const [editModalMode, setEditModalMode] = useState('manual'); // 'manual' | 'ai'
  const [editInitialSnapshot, setEditInitialSnapshot] = useState(null);
  const [aiEditInstruction, setAiEditInstruction] = useState('');
  const [aiEditScope, setAiEditScope] = useState('all');
  const [aiEditStyle, setAiEditStyle] = useState('keep');
  const [isAiEditing, setIsAiEditing] = useState(false);
  const [aiEditProposal, setAiEditProposal] = useState(null);
  const [aiEditError, setAiEditError] = useState('');

  const [postContent, setPostContent] = useState({
    title: '',
    hook: '',
    body: '',
    forbiddenPart: '',
    safePart: '',
    tail: '',
    hashtags: [],
    media_url: '',
    ad_meta: {
      ad_style: 'branding',
      ad_style_label: 'Branding tối giản',
      brand_display_name: '',
      headline: '',
      description: '',
      cta_button: 'Tìm hiểu thêm',
      visual_text: '',
      pinned_comment: '',
      carousel_slides: [],
      is_sponsored: false,
    }
  });

  const deriveBrandDisplayName = (meta = {}) => {
    if (meta?.brand_display_name) return meta.brand_display_name;
    const raw = String(currentCampaign?.name || '').trim();
    if (!raw) return 'AuraAI Brand';
    const stripped = raw
      .replace(/^(chiến dịch|ra mắt|launch|campaign)\s+/i, '')
      .split(/\s*[—–\-|:]\s*/)[0]
      .trim();
    return (stripped || raw).slice(0, 38);
  };

  const handleCopyText = (key, text) => {
    if (!text) return;
    navigator.clipboard?.writeText(String(text)).catch(() => {});
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(prev => (prev === key ? '' : prev)), 1500);
  };

  // Chuẩn hóa tiếng Việt không dấu thành hashtag sạch (tránh lỗi mất ký tự ắ/ư/ộ -> #Ramt...)
  const toCleanHashtag = (rawText, maxLen = 22) => {
    if (!rawText) return '';
    const ascii = String(rawText)
      .replace(/đ/g, 'd')
      .replace(/Đ/g, 'D')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '');
    const words = ascii.match(/[A-Za-z0-9]+/g) || [];
    if (!words.length) return '';
    const camel = words.map(w => w.charAt(0).toUpperCase() + w.slice(1)).join('').slice(0, maxLen);
    return camel ? `#${camel}` : '';
  };

  // Tách sạch kịch bản quay video ([0–3s], Cảnh 1:, Góc quay:, Thoại:) ra khỏi caption công khai
  const splitCaptionAndVideoScript = (rawText) => {
    const normalized = String(rawText || '').replace(/\r\n/g, '\n').trim();
    if (!normalized) return { caption: '', script: '' };
    const scriptStartRe = /^\s*(?:[-•*]\s*)?(?:\[\s*\d+\s*[-–—]\s*\d+\s*s[^\]]*\]|(?:cảnh|scene)\s*\d+\s*[:\-|]|(?:kịch bản(?:\s+quay|\s+video)?|phân cảnh|góc quay|shot)\s*:)/i;
    const paragraphs = normalized.split(/\n{2,}/);
    const capParts = [];
    const scriptParts = [];
    let inScript = false;
    for (const rawPara of paragraphs) {
      const p = rawPara.trim();
      if (!p) continue;
      const firstLn = p.split('\n')[0].trim();
      const looksLikeScene = scriptStartRe.test(firstLn) || (
        /\b(?:thoại|voiceover|text(?:\s+trên\s+màn\s+hình)?)\s*:/i.test(p) &&
        /(?:cận cảnh|góc quay|máy quay|quay\s+cảnh|\[\d+)/i.test(p)
      );
      if (looksLikeScene) {
        inScript = true;
        scriptParts.push(p);
      } else if (inScript) {
        scriptParts.push(p);
      } else {
        capParts.push(p);
      }
    }
    if (scriptParts.length === 0 && normalized.includes('\n')) {
      const lines = normalized.split('\n');
      const hitIdx = lines.findIndex(ln => scriptStartRe.test(ln.trim()));
      if (hitIdx >= 0) {
        return {
          caption: lines.slice(0, hitIdx).join('\n').replace(/^(?:#quảngcáo|#quangcao)\s*[:\-–—]?\s*\n*/i, '').trim(),
          script: lines.slice(hitIdx).join('\n').trim(),
        };
      }
    }
    return {
      caption: capParts.join('\n\n').replace(/^(?:#quảngcáo|#quangcao)\s*[:\-–—]?\s*\n*/i, '').trim(),
      script: scriptParts.join('\n\n').trim(),
    };
  };

  // Helper áp dữ liệu 1 bài viết từ DB vào khung preview (tách riêng caption & kịch bản video, giữ ngắt đoạn \n\n)
  const applyPostToCanvas = (post, options = {}) => {
    if (!post) return;
    setActivePostId(post.id);
    setActivePostMeta(post);
    if (setIsApproved) {
      setIsApproved(post.status === 'Approved' || post.status === 'Published');
    }

    const rawMeta = (post.ad_meta && typeof post.ad_meta === 'object') ? post.ad_meta : {};
    const { caption: cleanCaption, script: leakedScript } = splitCaptionAndVideoScript(post.content || '');
    const mergedVideoScript = String(rawMeta.video_script || leakedScript || '').trim();

    const firstBreakIdx = cleanCaption.indexOf('\n');
    const firstLine = (firstBreakIdx >= 0 ? cleanCaption.slice(0, firstBreakIdx) : cleanCaption).trim();
    const restBody = (firstBreakIdx >= 0 ? cleanCaption.slice(firstBreakIdx + 1) : '').replace(/^\n+/, '').trimEnd();

    let resolvedTags = [];
    if (Array.isArray(post.hashtags) && post.hashtags.length > 0) {
      resolvedTags = post.hashtags.filter(Boolean);
    } else if (typeof post.hashtags === 'string' && post.hashtags.trim()) {
      try {
        const parsed = JSON.parse(post.hashtags);
        if (Array.isArray(parsed)) resolvedTags = parsed.filter(Boolean);
      } catch {
        resolvedTags = post.hashtags.split(/[\s,]+/).filter(t => t.startsWith('#'));
      }
    }
    if (resolvedTags.length === 0) {
      const prodWords = String(currentCampaign?.product_name || currentCampaign?.name || '').split(/\s+/).filter(Boolean);
      const t1 = toCleanHashtag(prodWords.slice(0, 3).join(' '));
      const t2 = toCleanHashtag(String(currentCampaign?.name || '').split(/[—–-]/)[0].trim());
      resolvedTags = Array.from(new Set([t1, t2].filter(Boolean)));
    }

    if (!options.preservePreviewTab) {
      const chLower = String(post.channel || '').toLowerCase();
      if (chLower.includes('tiktok') || chLower.includes('youtube') || chLower.includes('reels') || chLower.includes('shorts')) {
        setActiveChannel('TikTok Script Card');
      } else if (chLower.includes('instagram')) {
        setActiveChannel('Instagram Carousel');
      } else {
        setActiveChannel('Facebook Feed');
      }
    }

    const isSponsored = typeof rawMeta.is_sponsored === 'boolean'
      ? rawMeta.is_sponsored
      : post.post_kind === 'paid_ad';

    setPostKind(isSponsored ? 'paid_ad' : 'organic');
    setDisclosureLabel(post.disclosure_label || (isSponsored ? 'Được tài trợ' : ''));
    setExpandCaption(false);
    setActiveSlideIdx(0);
    setPostContent({
      title: post.title || currentCampaign?.name || 'Bài viết chiến dịch',
      hook: firstLine || String(post.hook || post.title || '').replace(/^(?:#quảngcáo|#quangcao)\s*/i, '').trim(),
      body: restBody,
      forbiddenPart: '',
      safePart: '',
      tail: '',
      hashtags: resolvedTags,
      media_url: post.media_url || '',
      ad_meta: {
        ad_style: rawMeta.ad_style || 'branding',
        ad_style_label: rawMeta.ad_style_label || '',
        brand_display_name: rawMeta.brand_display_name || deriveBrandDisplayName(rawMeta),
        headline: rawMeta.headline || '',
        description: rawMeta.description || '',
        cta_button: rawMeta.cta_button || 'Tìm hiểu thêm',
        visual_text: rawMeta.visual_text || '',
        pinned_comment: rawMeta.pinned_comment || '',
        video_script: mergedVideoScript,
        carousel_slides: Array.isArray(rawMeta.carousel_slides) ? rawMeta.carousel_slides : [],
        is_sponsored: isSponsored,
      }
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
        if (setIsApproved) setIsApproved(false);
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
        if (setIsApproved) setIsApproved(false);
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

  const openEditModal = (initialMode = 'manual') => {
    try {
      setEditInitialSnapshot(JSON.parse(JSON.stringify(postContent)));
    } catch {
      setEditInitialSnapshot(postContent);
    }
    setEditModalMode(initialMode);
    setAiEditProposal(null);
    setAiEditError('');
    setShowEditModal(true);
  };

  const handleCancelEdit = () => {
    if (editInitialSnapshot) {
      setPostContent(editInitialSnapshot);
    }
    setAiEditProposal(null);
    setAiEditError('');
    setShowEditModal(false);
  };

  const applyDraftToEditorState = (proposed) => {
    if (!proposed) return postContent;
    const { caption: cleanCap, script: leakedScr } = splitCaptionAndVideoScript(proposed.content || '');
    const firstBreakIdx = cleanCap.indexOf('\n');
    const firstLn = (firstBreakIdx >= 0 ? cleanCap.slice(0, firstBreakIdx) : cleanCap).trim();
    const restB = (firstBreakIdx >= 0 ? cleanCap.slice(firstBreakIdx + 1) : '').replace(/^\n+/, '').trimEnd();
    const pMeta = proposed.ad_meta || {};
    const nextContent = {
      ...postContent,
      title: proposed.title || postContent.title,
      hook: proposed.hook || firstLn || postContent.hook,
      body: restB !== '' ? restB : (firstLn && proposed.hook && firstLn !== proposed.hook ? cleanCap : ''),
      hashtags: Array.isArray(proposed.hashtags) && proposed.hashtags.length > 0 ? proposed.hashtags : postContent.hashtags,
      ad_meta: {
        ...(postContent.ad_meta || {}),
        ...pMeta,
        video_script: pMeta.video_script || leakedScr || postContent.ad_meta?.video_script || '',
      },
    };
    setPostContent(nextContent);
    return nextContent;
  };

  const handleRunAiEdit = async () => {
    if (!activePostId) {
      setAiEditError('Chưa có bài viết trong CSDL — hãy chạy Pipeline trước.');
      return;
    }
    if (!aiEditInstruction.trim()) {
      setAiEditError('Vui lòng nhập yêu cầu hoặc chọn 1 gợi ý nhanh để AI biết cần sửa gì.');
      return;
    }
    setIsAiEditing(true);
    setAiEditError('');
    setAiEditProposal(null);

    const mergedDraftContent = [postContent.hook, postContent.body].filter(Boolean).join('\n\n').trim();
    const res = await aiEditPostApi(activePostId, {
      instruction: aiEditInstruction.trim(),
      scope: aiEditScope,
      ad_style: aiEditStyle,
      brand_rule_id: 1,
      current_draft: {
        title: postContent.title,
        hook: postContent.hook,
        content: mergedDraftContent,
        hashtags: postContent.hashtags,
        channel: activeChannel === 'TikTok Script Card' ? 'TikTok' : activeChannel === 'Instagram Carousel' ? 'Instagram' : 'Facebook',
        stage: activePostMeta?.stage || 'Launch',
        ad_meta: postContent.ad_meta,
      },
    });
    setIsAiEditing(false);

    if (res && res.success && res.proposed) {
      setAiEditProposal(res);
    } else {
      setAiEditError(res?.detail || 'Không thể kết nối AI chỉnh sửa lúc này.');
    }
  };

  const handleSaveEdit = async (overrideContent = null, overrideComplianceScore = null) => {
    const target = overrideContent || postContent;
    setShowEditModal(false);
    setEditInitialSnapshot(null);
    setAiEditProposal(null);
    try {
      const mergedContent = [target.hook, target.body].filter(Boolean).join('\n\n').trim();
      const nextIsSponsored = Boolean(target.ad_meta?.is_sponsored);
      const nextKind = nextIsSponsored ? 'paid_ad' : 'organic';
      const nextDisclosure = nextIsSponsored ? 'Được tài trợ' : '';
      const fullTxt = [target.hook, target.body, target.tail, (target.hashtags || []).join(' ')].filter(Boolean).join('\n');
      const liveScore = overrideComplianceScore != null
        ? overrideComplianceScore
        : runLocalComplianceCheck(fullTxt, nextKind, nextDisclosure).score;

      setPostKind(nextKind);
      setDisclosureLabel(nextDisclosure);

      if (activePostId) {
        await updatePostApi(activePostId, {
          title: target.title || target.hook?.slice(0, 75),
          hook: target.hook,
          content: mergedContent,
          hashtags: target.hashtags,
          ad_meta: target.ad_meta,
          post_kind: nextKind,
          disclosure_label: nextDisclosure,
          compliance_score: liveScore,
        });
        setActivePostMeta(prev => (prev ? { ...prev, post_kind: nextKind, disclosure_label: nextDisclosure, compliance_score: liveScore } : prev));
        setCampaignPosts(prev => prev.map(p => (
          p.id === activePostId
            ? {
                ...p,
                title: target.title || p.title,
                hook: target.hook,
                content: mergedContent,
                hashtags: target.hashtags,
                ad_meta: target.ad_meta,
                post_kind: nextKind,
                disclosure_label: nextDisclosure,
                compliance_score: liveScore,
              }
            : p
        )));
        setActionMsg({ type: 'ok', text: `Đã lưu chỉnh sửa đầy đủ (caption + Ads kit) cho bài #${activePostId}.` });
      }
    } catch (e) {
      console.warn('Sync post edit error:', e);
    }
  };

  // Viết lại nhanh 1 bài theo phong cách quảng cáo MXH cụ thể (1 click, bám đúng tab preview đang mở)
  const handleRewriteStyle = async (styleId) => {
    if (!activePostId || rewritingStyle) return;
    setRewritingStyle(styleId);
    setActionMsg(null);
    const targetChannel = activeChannel === 'TikTok Script Card'
      ? 'TikTok'
      : activeChannel === 'Instagram Carousel'
        ? 'Instagram'
        : 'Facebook';
    const res = await rewritePostStyleApi(activePostId, styleId, '', 1, targetChannel);
    setRewritingStyle(null);
    if (res && res.success && res.post) {
      setCampaignPosts(prev => prev.map(p => (p.id === activePostId ? res.post : p)));
      applyPostToCanvas(res.post, { preservePreviewTab: true });
      setActionMsg({
        type: 'ok',
        text: `${res.message}${res.audit?.quality_score != null ? ` (Chất lượng AI: ${res.audit.quality_score}/100 • Tuân thủ: ${res.audit.compliance_score}/100)` : ''}`
      });
    } else {
      setActionMsg({ type: 'err', text: res?.detail || 'Không thể viết lại bài viết lúc này.' });
    }
  };

  // Bật/tắt nhanh nhãn "Được tài trợ" (Facebook Paid Ad vs Organic)
  const handleToggleSponsored = async () => {
    const nextVal = !postContent.ad_meta?.is_sponsored;
    const nextMeta = { ...(postContent.ad_meta || {}), is_sponsored: nextVal };
    setPostContent(prev => ({ ...prev, ad_meta: nextMeta }));
    setPostKind(nextVal ? 'paid_ad' : 'organic');
    setDisclosureLabel(nextVal ? 'Được tài trợ' : '');
    if (activePostId) {
      await updatePostApi(activePostId, {
        ad_meta: nextMeta,
        post_kind: nextVal ? 'paid_ad' : 'organic',
        disclosure_label: nextVal ? 'Được tài trợ' : '',
      });
    }
  };

  // Run Agent Suite Real Pipeline via Backend API (v3.3.2: chọn phong cách MXH + Reflection Loop)
  const handleRunPipeline = async () => {
    setIsRunningPipeline(true);
    setPipelineStep(1);
    setActionMsg(null);
    try {
      setPipelineStep(2);
      const campId = currentCampaign?.id || 1;
      const res = await runCampaignPipelineApi(campId, 1, selectedAdStyle, 5);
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

  const updateLocalPostStatus = (postId, nextStatus) => {
    if (!postId || !nextStatus) return;
    setCampaignPosts(prev => prev.map(p => Number(p.id) === Number(postId) ? { ...p, status: nextStatus } : p));
    setActivePostMeta(prev => (prev && Number(prev.id) === Number(postId)) ? { ...prev, status: nextStatus } : prev);
    if (setIsApproved && Number(activePostId) === Number(postId)) {
      setIsApproved(nextStatus === 'Approved' || nextStatus === 'Published');
    }
    if (onSyncPostStatus) {
      onSyncPostStatus(postId, nextStatus);
    }
  };

  // Phê duyệt / Từ chối đúng bài viết đang mở và xác nhận đã lưu trong DB
  const handleChangePostStatus = async (nextStatus) => {
    if (!activePostId) {
      setActionMsg({ type: 'err', text: 'Chưa có bài viết thật trong DB — hãy chạy Pipeline trước.' });
      return;
    }
    setIsUpdatingStatus(true);
    const res = onApprovePost
      ? await onApprovePost(activePostId, nextStatus)
      : await updatePostApi(activePostId, { status: nextStatus });
    setIsUpdatingStatus(false);

    if (res && res.success !== false && !res.error) {
      updateLocalPostStatus(activePostId, nextStatus);
      setActionMsg({
        type: 'ok',
        text: nextStatus === 'Approved'
          ? `Đã phê duyệt bài #${activePostId} (Approved) trong DB. Bạn có thể bấm "Đăng ngay" lúc này.`
          : `Đã chuyển bài #${activePostId} sang trạng thái ${nextStatus} trong DB.`
      });
    } else {
      setActionMsg({
        type: 'err',
        text: res?.detail || res?.error || `Không thể cập nhật trạng thái bài #${activePostId}. Kiểm tra quyền hoặc kết nối backend.`
      });
    }
  };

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
    if (res?.success) {
      updateLocalPostStatus(activePostId, 'Approved');
      setActionMsg({ type: 'ok', text: `Đã lưu vào Brand Memory (memory #${res.memory_id}) và duyệt bài #${activePostId} (Approved).` });
    } else {
      setActionMsg({ type: 'err', text: res?.detail || 'Không lưu được phản hồi. Kiểm tra backend.' });
    }
  };

  // Đăng ngay lên Facebook / YouTube / Website (tùy chọn đích xuất bản)
  const handlePublishNow = async () => {
    if (!activePostId) {
      setActionMsg({ type: 'err', text: 'Chưa có bài viết thật trong DB — hãy chạy Pipeline trước.' });
      return;
    }
    setIsPublishingNow(true);
    const res = await publishPostNow(activePostId, publishTarget === 'auto' ? null : publishTarget);
    setIsPublishingNow(false);
    if (res && !res.error && res.success !== false) {
      updateLocalPostStatus(activePostId, 'Published');
      setActionMsg({
        type: 'ok',
        text: `Trạng thái: ${res.status || 'published'}${res.platform ? ` • ${res.platform}` : ''}${res.simulated ? ' (mô phỏng — chưa cấu hình token)' : ''}`,
        url: res.post_url
      });
    } else {
      setActionMsg({ type: 'err', text: res?.detail || res?.error || 'Đăng bài thất bại. Kiểm tra trạng thái Duyệt bài hoặc cấu hình kênh.' });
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
      {/* v3: CLOSED-LOOP ACTION BAR + REFLECTION LOOP TIMELINE */}
      <div className="swatch-header-banner">
        <div className="h-[4px] swatch-band-spectrum" aria-hidden="true" />
        <div className="px-5 py-3.5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 flex-wrap text-xs">
              <span className="swatch-code-forest font-mono text-[10.5px] font-bold px-2.5 py-1 rounded-[6px]">
                Closed-Loop v3
              </span>
              <span className="font-mono font-bold text-[#273C34] text-xs">
                {activePostId ? `Bài #${activePostId}` : 'Chưa có bài thật — chạy Pipeline để tạo'}
              </span>
              {activePostId && (() => {
                const st = activePostMeta?.status || 'Pending';
                const badgeCls = st === 'Published'
                  ? 'bg-[#ECF4F1] text-[#14332B] border-[#B0CFC3]'
                  : st === 'Approved'
                    ? 'bg-[#EAF5F0] text-[#095C47] border-[#B9DFD0]'
                    : st === 'Rejected'
                      ? 'bg-[#FDF0F3] text-[#9F1239] border-[#F5C2CE]'
                      : 'bg-[#FEF5E6] text-[#8A3F06] border-[#F2D09B]';
                return (
                  <span
                    className={`px-2 py-0.5 rounded-[5px] text-[10px] font-bold font-mono border ${badgeCls}`}
                    title="Trạng thái thực tế trong CSDL của bài viết đang chọn"
                  >
                    {st}
                  </span>
                );
              })()}
              {pipelineScores && (
                <>
                  <span className="swatch-code-emerald">
                    Tuân thủ {pipelineScores.compliance ?? '—'}
                  </span>
                  <span className="swatch-code">
                    Chất lượng {pipelineScores.quality ?? '—'}
                  </span>
                  {pipelineScores.posts != null && (
                    <span className="text-[#546A61] font-mono text-[11px]">{pipelineScores.posts} bài</span>
                  )}
                </>
              )}
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <button
                onClick={handleTeachAI}
                disabled={isSavingFeedback || !activePostId}
                className="swatch-btn-forest flex items-center gap-1.5 px-3 py-1.5 text-xs disabled:opacity-45 cursor-pointer"
                title="Lưu bản chỉnh sửa vào Brand Memory để Agent 2 học (Few-shot RAG)"
              >
                {isSavingFeedback ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 text-[#6EE7B7]" />}
                Lưu chỉnh sửa &amp; Dạy AI
              </button>
              <select
                value={publishTarget}
                onChange={(e) => setPublishTarget(e.target.value)}
                className="px-2.5 py-1.5 rounded-[7px] text-xs font-semibold border border-[#CFD9D3] bg-[#F5F8F6] text-[#192C25]"
                title="Chọn nơi đăng bài (Fanpage / YouTube / Website)"
              >
                <option value="auto">Đích: Tự động theo bài</option>
                <option value="facebook_page">Fanpage Facebook</option>
                <option value="facebook_reels">Facebook Reels</option>
                <option value="youtube_shorts">YouTube Shorts</option>
                <option value="aura_web">Website AuraAI (Live)</option>
                <option value="wordpress">WordPress Website</option>
                <option value="webhook">Custom Web / Webhook</option>
              </select>
              <button
                onClick={handlePublishNow}
                disabled={isPublishingNow || !activePostId}
                className="swatch-btn-coral flex items-center gap-1.5 px-3.5 py-1.5 text-xs disabled:opacity-45 cursor-pointer"
              >
                {isPublishingNow ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                Đăng ngay lên Facebook / YouTube
              </button>
            </div>
          </div>

          {/* Swatch Post Switcher Strip */}
          {campaignPosts.length > 1 && (
            <div className="pt-2.5 border-t border-dashed border-[#D3DCD7] flex items-center justify-between gap-3 flex-wrap">
              <div className="flex items-center gap-2 flex-wrap">
                {campaignPosts.slice(0, 6).map((p, idx) => {
                  const isSel = p.id === activePostId;
                  const topColor = isSel
                    ? '#D94826'
                    : p.status === 'Approved'
                      ? '#0D7A5F'
                      : p.status === 'Published'
                        ? '#14332B'
                        : p.status === 'Rejected'
                          ? '#BE123C'
                          : '#D99B26';
                  return (
                    <button
                      key={p.id}
                      onClick={() => {
                        setActionMsg(null);
                        applyPostToCanvas(p);
                      }}
                      className={`relative overflow-hidden px-3 pt-2 pb-1.5 rounded-[7px] text-[11px] font-mono border transition inline-flex items-center gap-1.5 cursor-pointer ${
                        isSel
                          ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white border-[#3B55E6] font-bold shadow-[0_4px_10px_-2px_rgba(67,97,238,0.38)]'
                          : 'bg-[#F0F5FF] text-[#1E3A8A] border-[#C7D7FE] hover:bg-[#E4EEFF] font-semibold'
                      }`}
                      title={`Bài #${p.id} • ${p.status || 'Pending'}`}
                    >
                      <span
                        className="absolute top-0 left-0 right-0 h-[3px]"
                        style={{ backgroundColor: topColor }}
                        aria-hidden="true"
                      />
                      <span>Bài {idx + 1}</span>
                      <span className={`text-[9.5px] ${isSel ? 'text-[#A8CFC1]' : 'text-[#4D645C]'}`}>
                        #{p.id}
                      </span>
                    </button>
                  );
                })}
              </div>
              <span className="font-mono text-[10.5px] text-[#546A61]">
                {campaignPosts.length} BÀI TRONG CHIẾN DỊCH
              </span>
            </div>
          )}

          {actionMsg && (
            <div className={`text-xs px-3.5 py-2.5 rounded-[8px] border flex items-center gap-2 font-medium ${actionMsg.type === 'ok'
                ? 'bg-[#EAF5F0] border-[#B9DFD0] text-[#095C47]'
                : 'bg-[#FDF0F3] border-[#F5C2CE] text-[#9F1239]'
              }`}>
              {actionMsg.type === 'ok' ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" /> : <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
              <span>{actionMsg.text}</span>
              {actionMsg.url && (
                <a href={actionMsg.url} target="_blank" rel="noreferrer" className="underline font-bold ml-1">Xem bài đăng →</a>
              )}
            </div>
          )}

          {reflectionTimeline.length > 0 && (
            <div className="pt-3 border-t border-[#E3EAE6] space-y-2.5">
              <div className="text-xs font-bold text-[#14332B] flex items-center gap-1.5">
                <RotateCcw className="w-3.5 h-3.5 text-[#D94826]" />
                Reflection Loop — Agent 2 ↔ Agent 3 (tối đa 3 vòng / bài)
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2.5">
                {reflectionTimeline.map((p) => (
                  <div key={p.post_index} className="rounded-[9px] border border-[#D3DCD7] bg-[#F5F8F6] p-3 space-y-2">
                    <div className="text-[11px] font-bold text-[#12241F] truncate" title={p.title}>
                      Bài {p.post_index}{p.channel ? ` • ${p.channel}` : ''} — {p.title || '(không tiêu đề)'}
                    </div>
                    <div className="space-y-1.5">
                      {(p.iterations || []).map((it) => {
                        const pass = it.compliance_score >= 90 && it.quality_score >= 80;
                        return (
                          <div key={it.round} className={`rounded-[6px] border px-2.5 py-1.5 text-[11px] ${pass ? 'bg-[#EAF5F0] border-[#B9DFD0]' : 'bg-[#FEF5E6] border-[#F2D09B]'}`}>
                            <div className="flex items-center justify-between font-mono">
                              <span className="font-bold text-[#12241F]">Vòng {it.round}</span>
                              <span className="font-bold">
                                <span className="text-[#095C47]">TT {Number(it.compliance_score).toFixed(0)}</span>
                                {' · '}
                                <span className="text-[#14332B]">CL {Number(it.quality_score).toFixed(0)}</span>
                                {pass ? ' ✓' : ''}
                              </span>
                            </div>
                            {(it.violations || []).slice(0, 3).map((v, vi) => (
                              <div key={vi} className="text-[#9F1239] mt-0.5 truncate" title={v.suggested_fix || ''}>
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
      </div>

      {/* 3-COLUMN SWATCH SPEC WORKBENCH */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">

        {/* COLUMN 1 (LEFT 3 COLS): PIPELINE AGENTS & BRIEF PARAMETERS */}
        <div className="lg:col-span-3 space-y-4">
          <div className="swatch-sheet">
            <div className="h-[4px] bg-gradient-to-r from-[#5B7CFA] via-[#A78BFA] to-[#34D399]" aria-hidden="true" />
            <div className="p-4 space-y-4">

            {/* Header: Campaign name */}
            <div className="flex items-start justify-between gap-2 pb-3 border-b border-[#E3EAE6]">
              <div className="min-w-0">
                <h2 className="text-[15px] font-extrabold text-[#12241F] leading-snug truncate">
                  {currentCampaign?.name ? currentCampaign.name.replace('Chiến dịch ', '').slice(0, 26) : 'Chưa chọn chiến dịch'}
                </h2>
                <p className="text-[11.5px] text-[#4D645C] mt-0.5">Điều phối 3 Agents &amp; ngữ cảnh</p>
              </div>
              <span
                className="swatch-code-emerald shrink-0"
                title="Trạng thái chiến dịch (mỗi bài viết có trạng thái duyệt riêng ở thanh phía trên)"
              >
                <span className="w-1.5 h-1.5 rounded-full bg-[#0D7A5F]" />
                {currentCampaign?.status || 'Ready'}
              </span>
            </div>

            {/* Pipeline Agents Section */}
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs font-bold text-[#192C25]">
                <span>Ma trận điều phối Agent</span>
                <span className="text-[10px] font-mono text-[#546A61]">3 Agents</span>
              </div>

              {/* Agent 1 Row */}
              <div className={`p-2.5 rounded-[9px] border transition ${pipelineStep === 1
                  ? 'bg-[#EAF5F0] border-[#0D7A5F] shadow-xs'
                  : 'bg-[#F5F8F6] border-[#DCE4DF]'
                } flex items-start gap-2.5`}>
                <div className="w-6 h-6 rounded-[7px] bg-gradient-to-b from-[#128F70] to-[#0D7A5F] text-white flex items-center justify-center shrink-0 mt-0.5 shadow-xs">
                  {pipelineStep === 1 ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5 stroke-[2.5]" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-[11.5px] font-bold text-[#12241F] leading-snug">Agent 1: Market Intel</div>
                  <div className="flex items-center justify-between gap-1.5 mt-1">
                    <span className="text-[10px] text-[#546A61] font-mono truncate">{currentCampaign?.product_name || 'Chưa có sản phẩm'}</span>
                    <span className="text-[9px] font-mono font-bold text-[#095C47] bg-[#EAF5F0] px-1.5 py-0.5 rounded border border-[#B9DFD0] shrink-0">
                      {pipelineStep === 1 ? 'Đang chạy' : (currentCampaign ? 'Sẵn sàng' : 'Chờ')}
                    </span>
                  </div>
                </div>
              </div>

              {/* Agent 2 Row */}
              <div className={`p-2.5 rounded-[9px] border transition ${pipelineStep === 2
                  ? 'bg-[#FEF3F0] border-[#D94826] shadow-xs'
                  : 'bg-[#F5F8F6] border-[#DCE4DF]'
                } flex items-start gap-2.5`}>
                <div className="w-6 h-6 rounded-[7px] bg-gradient-to-b from-[#EB5A36] to-[#C9401F] text-white flex items-center justify-center shrink-0 mt-0.5 shadow-xs">
                  {pipelineStep === 2 ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Layers className="w-3.5 h-3.5" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-[11.5px] font-bold text-[#12241F] leading-snug">Agent 2: Copywriter</div>
                  <div className="flex items-center justify-between gap-1.5 mt-1">
                    <span className="text-[10px] text-[#546A61] font-mono truncate">Omnichannel Copywriter</span>
                    <span className="text-[9px] font-bold text-[#14332B] bg-[#EBF0ED] px-1.5 py-0.5 rounded border border-[#CFD9D3] font-mono shrink-0">
                      {pipelineStep === 2 ? 'Đang sinh' : `${campaignPosts.length} Posts`}
                    </span>
                  </div>
                </div>
              </div>

              {/* Agent 3 Row */}
              <div className={`p-2.5 rounded-[9px] border transition ${pipelineStep === 3
                  ? 'bg-[#FEF5E6] border-[#B45309] shadow-xs'
                  : (activePostMeta?.compliance_score ?? 100) >= 90
                    ? 'bg-[#EAF5F0]/60 border-[#B9DFD0]'
                    : 'bg-[#FDF0F3] border-[#F5C2CE]'
                } flex items-start gap-2.5`}>
                <div className={`w-6 h-6 rounded-[7px] flex items-center justify-center shrink-0 mt-0.5 shadow-xs ${(activePostMeta?.compliance_score ?? 100) >= 90 ? 'bg-gradient-to-b from-[#128F70] to-[#0D7A5F] text-white' : 'bg-[#BE123C] text-white'
                  }`}>
                  {pipelineStep === 3 ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ShieldCheck className="w-3.5 h-3.5" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-[11.5px] font-bold text-[#12241F] leading-snug">Agent 3: Compliance</div>
                  <div className="flex items-center justify-between gap-1.5 mt-1">
                    <span className="text-[10px] text-[#546A61] font-mono truncate">Brand Auditor &amp; Legal KB</span>
                    <span className="text-[9px] font-mono font-bold px-1.5 py-0.5 rounded border text-[#095C47] bg-[#EAF5F0] border-[#B9DFD0] shrink-0">
                      {activePostMeta?.compliance_score != null ? `${activePostMeta.compliance_score}/100` : '3-Layer'}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            {/* Tham Số Brief Section */}
            <div className="space-y-2 pt-3 border-t border-dashed border-[#D3DCD7] text-xs">
              <span className="text-xs font-bold text-[#192C25] block">Tham số Brief chiến dịch</span>
              <div className="space-y-1">
                <span className="text-[#546A61] text-[10.5px] font-mono uppercase">Đối tượng mục tiêu</span>
                <div className="flex items-center justify-between gap-2 p-2.5 rounded-[8px] bg-[#F5F8F6] border border-[#D3DCD7] font-medium text-[#12241F]">
                  <span className="truncate">{currentCampaign?.target_audience || 'Chưa cấu hình'}</span>
                  <Users className="w-3.5 h-3.5 text-[#546A61] shrink-0" />
                </div>
              </div>
            </div>

            {/* Ad Style Picker + Run Button at Bottom */}
            <div className="pt-3 space-y-2.5 border-t border-dashed border-[#D3DCD7]">
              <div>
                <label className="block text-[10px] font-mono font-bold uppercase tracking-[0.04em] text-[#4D645C] mb-1">
                  Phong cách viết bài MXH
                </label>
                <select
                  value={selectedAdStyle}
                  onChange={e => setSelectedAdStyle(e.target.value)}
                  disabled={isRunningPipeline}
                  className="w-full px-2.5 py-2 rounded-[8px] border border-[#CFD9D3] bg-[#F5F8F6] text-[11.5px] font-semibold text-[#12241F]"
                >
                  {AD_STYLE_OPTIONS.map(opt => (
                    <option key={opt.id} value={opt.id}>{opt.label}</option>
                  ))}
                </select>
              </div>
              <button
                onClick={handleRunPipeline}
                disabled={isRunningPipeline}
                className="swatch-btn-coral w-full py-2.5 px-4 text-xs flex items-center justify-center gap-2 disabled:opacity-70 cursor-pointer"
              >
                {isRunningPipeline ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Đang điều phối 3 Agent...</span>
                  </>
                ) : (
                  <>
                    <Sparkles className="w-3.5 h-3.5 fill-white/25" />
                    <span>Chạy lại Agent Suite</span>
                  </>
                )}
              </button>
              <div className="text-center font-mono text-[10px] text-[#546A61]">
                5 phong cách Ads VN • Gemini Live
              </div>
            </div>

            </div>
          </div>
        </div>

        {/* COLUMN 2 (CENTER 6 COLS): SOCIAL PREVIEW & MOCKUP CANVAS */}
        <div className="lg:col-span-6 space-y-3">

          {/* Top Channel Bar */}
          <div className="swatch-sheet">
            <div className="h-[4px] bg-[#D94826]" aria-hidden="true" />
            <div className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-2">
              <div className="flex items-center gap-1 flex-wrap">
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
                      className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-[7px] text-[11px] font-bold whitespace-nowrap transition cursor-pointer ${
                        isSelected
                          ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-[0_4px_10px_-2px_rgba(67,97,238,0.34)]'
                          : 'bg-[#F0F5FF] text-[#334155] hover:text-[#1E293B] hover:bg-[#E2ECFF]'
                      }`}
                    >
                      <IconComponent className="w-3 h-3 shrink-0" />
                      <span>{ch.label}</span>
                    </button>
                  );
                })}
              </div>

              {/* Zoom Controls */}
              <div className="flex items-center gap-1 text-[#4D645C] text-xs shrink-0">
                <div className="flex items-center bg-[#F5F8F6] px-1.5 py-1 rounded-[6px] border border-[#D3DCD7] font-mono text-[10.5px]">
                  <button onClick={() => setZoomLevel(z => Math.max(70, z - 10))} className="px-1 hover:text-[#12241F] cursor-pointer">-</button>
                  <span className="px-1 font-bold text-[#14332B]">{zoomLevel}%</span>
                  <button onClick={() => setZoomLevel(z => Math.min(130, z + 10))} className="px-1 hover:text-[#12241F] cursor-pointer">+</button>
                </div>
                <span className="hidden xl:inline-flex items-center gap-1 px-1.5 py-1 rounded-[6px] text-[10px] font-mono font-semibold text-[#3B5048] bg-[#EEF2EF]">
                  <Eye className="w-3 h-3 text-[#0D7A5F]" />
                  <span>Trực quan</span>
                </span>
              </div>
            </div>
          </div>

          {/* 1-Click Rewrite Style Strip (chuyển phong cách ngay cho bài đang xem) */}
          {activePostId && (
            <div className="flex flex-wrap items-center justify-between gap-2 bg-white px-3 py-2 rounded-xl border border-slate-200/80 shadow-2xs text-[11px]">
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-slate-500 font-semibold mr-1 inline-flex items-center gap-1">
                  <Wand2 className="w-3 h-3 text-indigo-600" /> Đổi style bài này:
                </span>
                {AD_STYLE_OPTIONS.filter(o => o.id !== 'auto_mix').map(opt => {
                  const isActiveStyle = postContent.ad_meta?.ad_style === opt.id;
                  const isBusy = rewritingStyle === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      disabled={Boolean(rewritingStyle)}
                      onClick={() => handleRewriteStyle(opt.id)}
                      className={`px-2.5 py-1 rounded-full font-semibold border transition cursor-pointer inline-flex items-center gap-1 disabled:opacity-50 ${
                        isActiveStyle
                          ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white border-[#4361EE] shadow-2xs'
                          : 'bg-[#F4F7FF] text-[#334155] border-[#D4E0F5] hover:border-[#5B7CFA] hover:bg-[#E8F0FF]'
                      }`}
                      title={`Viết lại bài #${activePostId} theo phong cách ${opt.label}`}
                    >
                      {isBusy && <Loader2 className="w-2.5 h-2.5 animate-spin" />}
                      {opt.short}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setShowVisualOverlay(v => !v)}
                  className={`px-2 py-1 rounded-lg border text-[10px] font-semibold inline-flex items-center gap-1 cursor-pointer transition ${
                    showVisualOverlay
                      ? 'bg-amber-50 border-amber-200 text-amber-800'
                      : 'bg-white border-slate-200 text-slate-500'
                  }`}
                  title="Hiện/ẩn chữ gợi ý đặt trên ảnh (Visual Text Overlay)"
                >
                  <Type className="w-3 h-3" /> Text trên ảnh
                </button>
                <button
                  type="button"
                  onClick={handleToggleSponsored}
                  className={`px-2 py-1 rounded-lg border text-[10px] font-semibold cursor-pointer transition ${
                    postContent.ad_meta?.is_sponsored
                      ? 'bg-blue-50 border-blue-200 text-blue-700'
                      : 'bg-white border-slate-200 text-slate-500'
                  }`}
                  title="Chuyển nhanh chế độ xem bài quảng cáo (Được tài trợ) / bài đăng tự nhiên (Organic)"
                >
                  {postContent.ad_meta?.is_sponsored ? 'Được tài trợ' : 'Organic'}
                </button>
              </div>
            </div>
          )}

          {/* DYNAMIC CHANNEL PREVIEW */}
          {activeChannel === 'Facebook Feed' && (() => {
            const meta = postContent.ad_meta || {};
            const pageName = deriveBrandDisplayName(meta);
            const initials = pageName
              .replace(/đ/gi, 'd')
              .normalize('NFD')
              .replace(/[\u0300-\u036f]/g, '')
              .split(/\s+/)
              .filter(Boolean)
              .map(w => w[0])
              .join('')
              .slice(0, 2)
              .toUpperCase() || 'AA';
            const fullBody = postContent.body || '';
            const needsSeeMore = !expandCaption && (fullBody.length > 260 || fullBody.split('\n').length > 5);
            const shownBody = needsSeeMore
              ? fullBody.split('\n').slice(0, 4).join('\n').slice(0, 230).trimEnd()
              : fullBody;
            const hasAdBar = Boolean(meta.headline || meta.is_sponsored);
            const fullCopyBundle = [
              postContent.hook,
              postContent.body,
              postContent.hashtags.join(' ')
            ].filter(Boolean).join('\n\n');

            return (
            <div className="bg-white rounded-2xl border border-slate-200/90 shadow-sm overflow-hidden">
              {/* Header row (giống Fanpage / Facebook Ads thật) */}
              <div className="p-4 pb-3 flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="w-10 h-10 rounded-full bg-gradient-to-tr from-[#14332B] to-indigo-500 text-white flex items-center justify-center font-bold text-xs tracking-wider shadow-xs">
                    {initials}
                  </div>
                  <div>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="font-bold text-[14px] text-slate-900 leading-none">
                        {pageName}
                      </span>
                      <span className="w-3.5 h-3.5 rounded-full bg-[#1877F2] text-white flex items-center justify-center text-[9px] font-bold">✓</span>
                      {meta.ad_style_label && (
                        <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-100">
                          {meta.ad_style_label}
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-[#4D645C] flex items-center gap-1 mt-0.5">
                      <span>{meta.is_sponsored ? 'Được tài trợ' : 'Vừa xong'}</span>
                      <span>•</span>
                      <Globe className="w-3 h-3 text-[#4D645C]" aria-hidden="true" />
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => handleCopyText('fb_cap', fullCopyBundle)}
                    className="text-[11px] text-slate-500 hover:text-indigo-700 hover:bg-slate-100 px-2 py-1 rounded-lg inline-flex items-center gap-1 transition cursor-pointer"
                    title="Sao chép nhanh toàn bộ caption + hashtag"
                  >
                    {copiedKey === 'fb_cap' ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
                    <span>{copiedKey === 'fb_cap' ? 'Đã chép' : 'Chép'}</span>
                  </button>
                  <span className="text-slate-400 font-bold px-1.5">•••</span>
                </div>
              </div>

              {/* Primary Text (Caption có nút Xem thêm / Thu gọn giống Facebook thật) */}
              <div className="px-4 pb-3.5 text-[13.5px] leading-[1.58] text-slate-800 space-y-2">
                {postContent.hook && (
                  <p className="text-slate-900 font-medium">
                    {postContent.hook}
                  </p>
                )}
                {shownBody && (
                  <p className="whitespace-pre-line text-slate-800">
                    {shownBody}
                    {needsSeeMore && (
                      <>
                        {'... '}
                        <button
                          type="button"
                          onClick={() => setExpandCaption(true)}
                          className="text-slate-500 hover:underline font-semibold cursor-pointer"
                        >
                          Xem thêm
                        </button>
                      </>
                    )}
                    {expandCaption && (fullBody.length > 260 || fullBody.split('\n').length > 5) && (
                      <>
                        {' '}
                        <button
                          type="button"
                          onClick={() => setExpandCaption(false)}
                          className="text-slate-400 hover:underline text-xs font-medium cursor-pointer ml-1"
                        >
                          Thu gọn
                        </button>
                      </>
                    )}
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
                )}
                {!needsSeeMore && postContent.hashtags.length > 0 && (
                  <div className="text-[#1877F2] font-normal flex flex-wrap gap-x-2 gap-y-0.5 text-[12.5px] pt-0.5">
                    {postContent.hashtags.map(h => <span key={h}>{h}</span>)}
                  </div>
                )}
              </div>

              {/* Product Media Preview + Optional Visual Text Hook Overlay */}
              <div className="relative bg-gradient-to-br from-[#E2ECFF] via-[#F2E9FF] to-[#FFEBE6] border-y border-[#D8E2F3] overflow-hidden flex items-center justify-center min-h-[260px]">
                {postContent.media_url ? (
                  /\.(mp4|mov|webm)(\?|$)/i.test(postContent.media_url) ? (
                    <video
                      key={postContent.media_url}
                      controls
                      playsInline
                      className="w-full max-h-[460px] object-contain bg-[#EEF4FF]"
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
                  <div className="p-8 text-center text-[#334155] space-y-3">
                    <div className="w-12 h-12 rounded-2xl bg-white/85 border border-[#D4DFF7] shadow-[0_6px_16px_-4px_rgba(59,130,246,0.2)] flex items-center justify-center mx-auto">
                      <Camera className="w-6 h-6 text-[#4F6BFF]" />
                    </div>
                    <p className="text-xs font-semibold text-[#334155]">Bài viết chưa có hình ảnh minh họa</p>
                    <button
                      onClick={() => setShowAiImageStudio(true)}
                      className="swatch-btn-coral inline-flex items-center gap-1.5 px-3.5 py-2 text-xs cursor-pointer"
                    >
                      <Sparkles className="w-3.5 h-3.5 text-[#FEF08A]" />
                      Mở AI Image Studio Tạo Ảnh
                    </button>
                  </div>
                )}

                {/* Lớp chữ gợi ý đặt trên ảnh (Visual Text Overlay) */}
                {showVisualOverlay && meta.visual_text && (
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/75 via-black/30 to-transparent px-5 pt-10 pb-4">
                    <div className="inline-block text-[9px] font-mono uppercase tracking-widest text-white/75 mb-1">
                      Gợi ý text trên ảnh
                    </div>
                    <div className="text-white font-black text-lg sm:text-xl leading-tight tracking-tight whitespace-pre-line drop-shadow">
                      {meta.visual_text}
                    </div>
                  </div>
                )}

                <div className="absolute top-3 right-3 flex items-center gap-2">
                  <button
                    onClick={() => setShowAiImageStudio(true)}
                    className="bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] hover:from-[#4C6EF5] hover:to-[#3B5BDB] text-white text-[11px] font-bold px-3 py-1.5 rounded-lg border border-white/40 backdrop-blur-sm flex items-center gap-1.5 shadow-md transition cursor-pointer"
                    title="Mở AI Image Studio (Tải ảnh sản phẩm, bối cảnh studio, đa tỷ lệ & biến thể)"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                    AI Image Studio
                  </button>
                  {activePostId && (
                    <button
                      onClick={handleGenerateImage}
                      disabled={isGeneratingImg}
                      className="bg-white/90 hover:bg-white text-[#1E293B] text-[11px] font-bold px-3 py-1.5 rounded-lg border border-[#CBD5E1] backdrop-blur-sm flex items-center gap-1.5 shadow-md transition disabled:opacity-60 cursor-pointer"
                      title="Tạo nhanh poster bằng GraphicPosterAdapter"
                    >
                      {isGeneratingImg ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wand2 className="w-3.5 h-3.5" />}
                      {isGeneratingImg ? 'Đang tạo...' : 'Poster nhanh'}
                    </button>
                  )}
                </div>
              </div>

              {/* Thanh Link Preview + Headline + CTA Button chuẩn Facebook Ads thật */}
              {hasAdBar && (
                <div className="bg-[#F0F2F5] px-4 py-2.5 border-b border-slate-200/80 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-[10px] uppercase tracking-wide text-slate-500 font-medium truncate">
                      {pageName.toLowerCase().replace(/[^a-z0-9]/g, '') || 'brand'}.vn
                    </div>
                    <div className="text-[13.5px] font-bold text-slate-900 truncate leading-snug">
                      {meta.headline || postContent.title}
                    </div>
                    {meta.description && (
                      <div className="text-[11.5px] text-slate-600 truncate">
                        {meta.description}
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => openEditModal('manual')}
                    className="shrink-0 px-3.5 py-2 rounded-md bg-[#E4E6EB] hover:bg-[#D8DADF] text-slate-900 font-bold text-xs transition cursor-pointer"
                    title="Bấm để chỉnh sửa nút CTA & Headline"
                  >
                    {meta.cta_button || 'Tìm hiểu thêm'}
                  </button>
                </div>
              )}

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

              {/* Bình luận ghim (Pinned Comment — chuẩn cách chạy Fanpage / Ads VN thật) */}
              {meta.pinned_comment && (
                <div className="px-4 py-3 bg-slate-50/70 flex items-start gap-2.5 text-xs">
                  <div className="w-7 h-7 rounded-full bg-indigo-600 text-white flex items-center justify-center font-bold text-[10px] shrink-0 mt-0.5">
                    {initials}
                  </div>
                  <div className="flex-1 min-w-0 bg-[#F0F2F5] rounded-2xl px-3 py-2 space-y-0.5">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span className="font-bold text-slate-900 text-[12px]">{pageName}</span>
                        <span className="inline-flex items-center gap-0.5 text-[10px] text-indigo-700 bg-indigo-100/80 px-1.5 py-0.2 rounded font-semibold">
                          <Pin className="w-2.5 h-2.5" /> Đã ghim
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleCopyText('pin_cmt', meta.pinned_comment)}
                        className="text-[10px] text-slate-500 hover:text-indigo-700 inline-flex items-center gap-0.5 cursor-pointer"
                      >
                        {copiedKey === 'pin_cmt' ? <Check className="w-2.5 h-2.5 text-emerald-600" /> : <Copy className="w-2.5 h-2.5" />}
                        {copiedKey === 'pin_cmt' ? 'Đã chép' : 'Chép'}
                      </button>
                    </div>
                    <p className="text-slate-700 leading-relaxed whitespace-pre-line">{meta.pinned_comment}</p>
                  </div>
                </div>
              )}
            </div>
            );
          })()}

          {/* TIKTOK SCRIPT PREVIEW (Dynamic from Active DB Post) */}
          {activeChannel === 'TikTok Script Card' && (
            <div className="bg-gradient-to-br from-[#FFF1F5] via-[#F7F2FF] to-[#EFF6FF] text-[#1E293B] rounded-2xl p-5 border border-[#E5D7FA] shadow-[0_8px_22px_-6px_rgba(139,92,246,0.16)] space-y-3.5">
              <div className="flex items-center justify-between border-b border-[#E5D7FA] pb-3 gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <Video className="w-4 h-4 text-[#E11D48] shrink-0" />
                  <span className="font-bold text-sm truncate text-[#0F172A]">Kịch bản Video Ngắn — {activePostId ? `Bài #${activePostId}` : 'Chưa chọn bài'}</span>
                  {postContent.ad_meta?.ad_style_label && (
                    <span className="text-[10px] font-semibold bg-[#FFE4E6] text-[#BE123C] border border-[#FECDD3] px-2 py-0.5 rounded-full shrink-0">
                      {postContent.ad_meta.ad_style_label}
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => handleCopyText('tt_cap', [postContent.hook, postContent.body, postContent.ad_meta?.video_script ? `\n--- KỊCH BẢN QUAY ---\n${postContent.ad_meta.video_script}` : '', postContent.hashtags.join(' ')].filter(Boolean).join('\n\n'))}
                  className="text-[11px] bg-white hover:bg-[#FAF5FF] text-[#334155] border border-[#DDD6FE] px-2.5 py-1 rounded-lg inline-flex items-center gap-1 cursor-pointer shrink-0 shadow-2xs"
                >
                  {copiedKey === 'tt_cap' ? <Check className="w-3 h-3 text-[#059669]" /> : <Copy className="w-3 h-3" />}
                  {copiedKey === 'tt_cap' ? 'Đã chép' : 'Chép kịch bản'}
                </button>
              </div>

              <div className="space-y-3 text-xs leading-relaxed">
                <div className="bg-white/85 p-3 rounded-xl border border-[#E2E8F0] space-y-1.5">
                  <span className="text-[10px] font-mono text-[#0284C7] font-bold">CAPTION ĐĂNG CÔNG KHAI (hiển thị dưới video):</span>
                  <p className="text-[#0F172A] font-semibold text-[13px]">{postContent.hook || postContent.title || 'Chưa có nội dung bài viết.'}</p>
                  {postContent.body && (
                    <p className="text-[#334155] whitespace-pre-line text-[12px]">{postContent.body}</p>
                  )}
                </div>

                {postContent.ad_meta?.visual_text && (
                  <div className="bg-[#FFE4E6]/75 p-2.5 rounded-xl border border-[#FECDD3] flex items-center justify-between gap-2">
                    <div>
                      <span className="text-[10px] font-mono text-[#BE123C] font-bold block">TEXT NỔI BẬT TRÊN THUMBNAIL (3s ĐẦU):</span>
                      <span className="font-black text-sm text-[#881337] whitespace-pre-line">{postContent.ad_meta.visual_text}</span>
                    </div>
                  </div>
                )}

                <div className="bg-white/85 p-3.5 rounded-xl border border-[#DDD6FE] space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[10px] font-mono text-[#6D28D9] font-bold">KỊCH BẢN QUAY &amp; THOẠI (NỘI BỘ ĐỘI QUAY):</span>
                    <span className="text-[10px] text-[#64748B]">Không hiện trên Facebook/Web</span>
                  </div>
                  {postContent.ad_meta?.video_script ? (
                    <p className="text-[#1E293B] whitespace-pre-line leading-relaxed text-[12.5px]">{postContent.ad_meta.video_script}</p>
                  ) : (
                    <p className="text-[#475569] italic text-[11.5px]">
                      Bài viết này chưa có kịch bản quay video riêng. Bấm chọn 1 style trên thanh &quot;Đổi style bài này&quot; ngay tại tab TikTok này (hoặc vào mục Video Studio) để AI viết kịch bản 4 cảnh riêng!
                    </p>
                  )}
                </div>

                {postContent.hashtags.length > 0 && (
                  <div className="text-[#2563EB] font-semibold flex flex-wrap gap-x-2 gap-y-1 text-[11.5px]">
                    {postContent.hashtags.map(h => <span key={h}>{h}</span>)}
                  </div>
                )}

                {postContent.ad_meta?.pinned_comment && (
                  <div className="bg-[#FFFBEB] p-2.5 rounded-xl border border-[#FDE68A] text-[11.5px] text-[#78350F] flex items-start gap-2">
                    <Pin className="w-3.5 h-3.5 text-[#D97706] shrink-0 mt-0.5" />
                    <div>
                      <span className="font-bold text-[#92400E] mr-1">Comment ghim:</span>
                      {postContent.ad_meta.pinned_comment}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* INSTAGRAM CAROUSEL PREVIEW (lướt Slide thật!) */}
          {activeChannel === 'Instagram Carousel' && (() => {
            const meta = postContent.ad_meta || {};
            const slides = Array.isArray(meta.carousel_slides) && meta.carousel_slides.length > 0
              ? meta.carousel_slides
              : [meta.visual_text || postContent.hook || postContent.title || 'Slide 1'];
            const safeIdx = Math.min(activeSlideIdx, slides.length - 1);
            const pageName = deriveBrandDisplayName(meta);

            return (
            <div className="bg-white rounded-2xl border border-slate-200/90 shadow-sm overflow-hidden p-4 space-y-3">
              <div className="flex items-center justify-between pb-2 border-b border-slate-100">
                <div className="flex items-center gap-2">
                  <Camera className="w-4 h-4 text-purple-600" />
                  <span className="font-bold text-xs text-slate-900">{pageName}</span>
                  <span className="text-[11px] font-mono text-slate-400">
                    ({safeIdx + 1}/{slides.length})
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setShowAiImageStudio(true)}
                    className="bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold px-2.5 py-1 rounded-lg flex items-center gap-1 transition cursor-pointer"
                  >
                    <Sparkles className="w-3 h-3 text-amber-300" />
                    AI Image Studio
                  </button>
                </div>
              </div>

              <div className="aspect-square bg-gradient-to-br from-[#E2ECFF] via-[#F2E9FF] to-[#FFEBE6] border border-[#D8E2F3] rounded-xl overflow-hidden relative flex items-center justify-center">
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
                      className={`w-full h-full object-cover transition duration-300 ${safeIdx > 0 ? 'scale-105 brightness-75' : ''}`}
                    />
                  )
                ) : (
                  <Camera className="w-8 h-8 text-slate-500" />
                )}

                {showVisualOverlay && (
                  <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-black/15 to-transparent flex flex-col justify-end p-6 text-white">
                    <span className="text-[10px] font-mono uppercase tracking-widest text-emerald-300 mb-1">
                      {pageName.toUpperCase()} • SLIDE {safeIdx + 1}/{slides.length}
                    </span>
                    <h3 className="text-lg font-extrabold leading-snug whitespace-pre-line drop-shadow">
                      {slides[safeIdx]}
                    </h3>
                  </div>
                )}

                {slides.length > 1 && (
                  <>
                    <button
                      type="button"
                      onClick={() => setActiveSlideIdx(i => (i > 0 ? i - 1 : slides.length - 1))}
                      className="absolute left-2.5 top-1/2 -translate-y-1/2 w-8 h-8 rounded-full bg-white/85 hover:bg-white text-slate-900 flex items-center justify-center shadow cursor-pointer"
                      aria-label="Slide trước"
                    >
                      <ChevronLeft className="w-4 h-4" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setActiveSlideIdx(i => (i + 1) % slides.length)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 w-8 h-8 rounded-full bg-white/85 hover:bg-white text-slate-900 flex items-center justify-center shadow cursor-pointer"
                      aria-label="Slide tiếp theo"
                    >
                      <ChevronRight className="w-4 h-4" />
                    </button>
                  </>
                )}
              </div>

              <div className="flex items-center justify-between pt-1 text-slate-700">
                <div className="flex items-center gap-4">
                  <Heart className="w-5 h-5 text-red-500 fill-red-500" />
                  <MessageCircle className="w-5 h-5" />
                  <Send className="w-5 h-5" />
                </div>
                <div className="flex gap-1">
                  {slides.map((_, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => setActiveSlideIdx(idx)}
                      className={`w-2 h-2 rounded-full transition cursor-pointer ${idx === safeIdx ? 'bg-indigo-600 scale-110' : 'bg-slate-200'}`}
                    />
                  ))}
                </div>
                <Bookmark className="w-5 h-5" />
              </div>

              {(postContent.hook || postContent.body) && (
                <div className="text-[12.5px] text-slate-800 leading-relaxed space-y-1.5 pt-2 border-t border-slate-100">
                  <p>
                    <span className="font-bold text-slate-900 mr-1.5">{pageName}</span>
                    {postContent.hook}
                  </p>
                  {postContent.body && <p className="whitespace-pre-line text-slate-700">{postContent.body}</p>}
                  {postContent.hashtags.length > 0 && (
                    <div className="text-indigo-600 font-medium flex flex-wrap gap-x-1.5 gap-y-0.5 text-[11.5px]">
                      {postContent.hashtags.map(h => <span key={h}>{h}</span>)}
                    </div>
                  )}
                </div>
              )}
            </div>
            );
          })()}

          {/* Bottom Real Post Status Bar */}
          {activePostId && (
            <div className="flex flex-wrap items-center justify-center gap-x-2.5 gap-y-1 text-[11px] font-mono text-[#4D645C] py-1">
              <span className="inline-flex items-center gap-1 whitespace-nowrap">
                <span className="w-1.5 h-1.5 rounded-full bg-[#0D7A5F]" />
                DB Live
              </span>
              <span aria-hidden="true">•</span>
              <span className="whitespace-nowrap">{activePostMeta?.status || 'Draft'} #{activePostId} — {currentCampaign?.name || 'Chiến dịch'}</span>
              {activePostMeta?.scheduled_date && (
                <>
                  <span aria-hidden="true">•</span>
                  <span className="whitespace-nowrap">Lịch: {activePostMeta.scheduled_date}</span>
                </>
              )}
            </div>
          )}

        </div>

        {/* COLUMN 3 (RIGHT 3 COLS): COMPLIANCE GUARD INSPECTOR */}
        <div className="lg:col-span-3 space-y-4">
          <div className="swatch-sheet">
            <div className="h-[4px] bg-[#0D7A5F]" aria-hidden="true" />
            <div className="p-4 space-y-4">

            {/* Header: Compliance Guard */}
            <div className="flex items-start justify-between pb-3 border-b border-[#E3EAE6]">
              <div>
                <h3 className="text-[15px] font-extrabold text-[#12241F] leading-snug">
                  Kiểm định Tuân thủ
                </h3>
                <p className="text-[11.5px] text-[#4D645C] mt-0.5">Sàng lọc từ cấm &amp; an toàn thương hiệu</p>
              </div>
              <span className="w-7 h-7 rounded-[7px] bg-[#EAF5F0] border border-[#B9DFD0] text-[#0D7A5F] flex items-center justify-center shrink-0">
                <ShieldCheck className="w-4 h-4" />
              </span>
            </div>

            {/* High-Contrast Tabular Compliance Spec Block */}
            {(() => {
              const liveCheck = runLocalComplianceCheck(currentPostText(), postKind, disclosureLabel);
              const displayScore = hasAppliedFix ? liveCheck.score : (activePostMeta?.compliance_score ?? liveCheck.score);
              const isSafe = displayScore >= 90;
              const pct = Math.max(0, Math.min(100, Number(displayScore) || 0));
              return (
                <div className="p-3.5 rounded-[9px] bg-[#F5F8F6] border border-[#D3DCD7] space-y-2.5">
                  <div className="flex items-end justify-between gap-2">
                    <div>
                      <span className="text-[10px] font-mono font-bold uppercase tracking-[0.05em] text-[#546A61] block">
                        Chỉ số tuân thủ
                      </span>
                      <div className={`swatch-kpi-value text-[42px] mt-1 ${activePostId || currentPostText() ? (isSafe ? 'text-[#0D7A5F]' : 'text-[#B45309]') : 'text-[#677E76] text-base'}`}>
                        {activePostId || currentPostText() ? (
                          <>{displayScore}<span className="text-[14px] font-bold text-[#546A61] ml-0.5">/100</span></>
                        ) : (
                          <span>Chưa có dữ liệu</span>
                        )}
                      </div>
                    </div>
                    <span className={`font-mono text-[10px] font-bold px-2 py-0.5 rounded-[5px] border ${
                      isSafe
                        ? 'bg-[#EAF5F0] text-[#095C47] border-[#B9DFD0]'
                        : 'bg-[#FEF5E6] text-[#8A3F06] border-[#F2D09B]'
                    }`}>
                      {isSafe ? 'NGƯỠNG ≥ 90' : 'CẦN RÀ SOÁT'}
                    </span>
                  </div>

                  {/* Linear Spec Meter with 90% threshold tick */}
                  <div className="relative h-2 w-full bg-[#DCE4DF] rounded-[3px] overflow-hidden">
                    <div
                      className={`h-full transition-all duration-300 ${isSafe ? 'bg-[#0D7A5F]' : 'bg-[#D99B26]'}`}
                      style={{ width: `${pct}%` }}
                    />
                    <span
                      className="absolute top-0 bottom-0 w-[1.5px] bg-[#4361EE]/60"
                      style={{ left: '90%' }}
                      title="Ngưỡng đạt chuẩn: 90/100"
                      aria-hidden="true"
                    />
                  </div>

                  <div className={`text-[11.5px] font-semibold flex items-center gap-1.5 ${isSafe ? 'text-[#095C47]' : 'text-[#8A3F06]'}`}>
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

            {/* Checklist: Hạng mục kiểm tra (derived strictly from live compliance check) */}
            {(() => {
              const liveCheck = runLocalComplianceCheck(currentPostText(), postKind, disclosureLabel);
              const hasMedical = liveCheck.findings.some(f => f.rule_code === 'COS-001');
              const hasAbsClaim = liveCheck.findings.some(f => f.rule_code === 'CORE-001' || f.rule_code === 'CORE-002');
              const hasDisclosureGap = liveCheck.findings.some(f => f.rule_code === 'CORE-003');
              const qualityNum = activePostMeta?.quality_score ?? pipelineScores?.quality;
              return (
                <div className="space-y-2 pt-2 border-t border-dashed border-[#D3DCD7] text-xs">
                  <div className="text-xs font-bold text-[#192C25]">
                    Hạng mục kiểm định tuân thủ
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="flex items-center gap-1.5 text-[#273C34]">
                        {hasMedical
                          ? <AlertTriangle className="w-3.5 h-3.5 text-[#BE123C] shrink-0" />
                          : <Check className="w-3.5 h-3.5 text-[#0D7A5F] shrink-0 stroke-[2.5]" />}
                        Không chứa từ ngữ y tế cấm
                      </span>
                      <span className={`font-bold font-mono ${hasMedical ? 'text-[#BE123C]' : 'text-[#095C47]'}`}>
                        {hasMedical ? 'Phát hiện' : 'Đạt'}
                      </span>
                    </div>

                    <div className="flex items-center justify-between text-[11px]">
                      <span className="flex items-center gap-1.5 text-[#273C34]">
                        {hasDisclosureGap
                          ? <AlertTriangle className="w-3.5 h-3.5 text-[#B45309] shrink-0" />
                          : <Check className="w-3.5 h-3.5 text-[#0D7A5F] shrink-0 stroke-[2.5]" />}
                        Nhận diện thương hiệu &amp; Nhãn QC
                      </span>
                      <span className={`font-bold font-mono ${hasDisclosureGap ? 'text-[#8A3F06]' : 'text-[#095C47]'}`}>
                        {hasDisclosureGap ? 'Thiếu nhãn' : 'Đạt'}
                      </span>
                    </div>

                    <div className="flex items-center justify-between text-[11px]">
                      <span className="flex items-center gap-1.5 text-[#273C34]">
                        <Check className="w-3.5 h-3.5 text-[#0D7A5F] shrink-0 stroke-[2.5]" />
                        Đúng Tone &apos;Chuyên gia&apos;
                      </span>
                      <span className="text-[#095C47] font-bold font-mono">
                        {qualityNum != null ? `${Number(qualityNum).toFixed(0)}/100` : 'Đạt'}
                      </span>
                    </div>

                    <div className="flex items-center justify-between text-[11px]">
                      <span className="flex items-center gap-1.5 text-[#273C34]">
                        {hasAbsClaim
                          ? <AlertTriangle className="w-3.5 h-3.5 text-[#BE123C] shrink-0" />
                          : <Check className="w-3.5 h-3.5 text-[#0D7A5F] shrink-0 stroke-[2.5]" />}
                        Cam kết thái quá
                      </span>
                      <span className={`font-bold font-mono ${hasAbsClaim ? 'text-[#BE123C]' : 'text-[#095C47]'}`}>
                        {hasAbsClaim ? 'Phát hiện' : 'Đạt'}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })()}

            {/* Decision Action Buttons */}
            {(() => {
              const postStatus = activePostId ? (activePostMeta?.status || 'Pending') : (isApproved ? 'Approved' : 'Pending');
              const isPostPublished = postStatus === 'Published';
              const isPostApproved = postStatus === 'Approved' || isPostPublished;
              const isPostRejected = postStatus === 'Rejected';
              return (
                <div className="space-y-2 pt-2 border-t border-slate-100">
                  <button
                    onClick={() => handleChangePostStatus('Approved')}
                    disabled={isUpdatingStatus || !activePostId || isPostPublished}
                    className={`w-full py-2.5 px-4 rounded-xl font-bold text-xs flex items-center justify-center gap-2 shadow-sm transition active:scale-[0.98] disabled:opacity-60 disabled:cursor-not-allowed ${isPostPublished
                        ? 'bg-indigo-600 text-white'
                        : isPostApproved
                          ? 'bg-emerald-700 text-white'
                          : 'bg-[#059669] hover:bg-[#047857] text-white cursor-pointer'
                      }`}
                  >
                    {isUpdatingStatus ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
                    <span>
                      {isUpdatingStatus
                        ? 'Đang lưu trạng thái...'
                        : isPostPublished
                          ? 'Đã xuất bản (Published) ✓'
                          : isPostApproved
                            ? 'Đã duyệt bài (Approved) ✓'
                            : 'Duyệt bài (Approve)'}
                    </span>
                  </button>

                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <button
                      onClick={() => openEditModal('manual')}
                      className="py-2 px-2.5 rounded-xl border border-slate-200 text-slate-700 font-semibold hover:bg-slate-50 flex items-center justify-center gap-1 transition cursor-pointer"
                    >
                      <Edit3 className="w-3.5 h-3.5" />
                      <span>Sửa nội dung</span>
                    </button>
                    <button
                      onClick={() => handleChangePostStatus('Rejected')}
                      disabled={isUpdatingStatus || !activePostId || isPostPublished}
                      className={`py-2 px-2.5 rounded-xl border font-semibold flex items-center justify-center gap-1 transition disabled:opacity-60 disabled:cursor-not-allowed ${isPostRejected
                          ? 'border-red-300 bg-red-50 text-red-700'
                          : 'border-slate-200 text-slate-700 hover:bg-slate-50 cursor-pointer'
                        }`}
                    >
                      <XCircle className={`w-3.5 h-3.5 ${isPostRejected ? 'text-red-500' : 'text-slate-400'}`} />
                      <span>{isPostRejected ? 'Đã từ chối' : 'Từ chối (Reject)'}</span>
                    </button>
                  </div>
                </div>
              );
            })()}

            </div>
          </div>
        </div>

      </div>

      {/* Edit Content & Ad Kit Modal (2 chế độ: Tự gõ chỉnh sửa | Sửa bằng AI) */}
      {showEditModal && createPortal(
        <div className="aura-modal-backdrop fixed inset-0 z-[100] bg-[#081814]/65 flex items-center justify-center p-4 overflow-y-auto">
          <div className="aura-modal-card bg-white rounded-[14px] max-w-2xl w-full max-h-[90vh] flex flex-col shadow-2xl border border-[#C5D1CB] overflow-hidden">
            <div className="h-[4px] swatch-band-spectrum shrink-0" aria-hidden="true" />
            {/* Modal Header + Mode Switcher */}
            <div className="px-6 pt-4 pb-3.5 border-b border-[#D5E1F7] bg-gradient-to-r from-[#DBEAFE] via-[#EDE9FE] to-[#D1FAE5] text-[#0F172A] space-y-3 shrink-0">
              <div className="flex justify-between items-start gap-3">
                <div>
                  <h3 className="font-extrabold text-[15px] text-[#0F172A]">Sửa nội dung bài viết (Ads Kit)</h3>
                  <p className="text-[11px] text-[#475569]">Chọn tự gõ chỉnh sửa trực tiếp hoặc ra lệnh để AI viết lại theo ý bạn</p>
                </div>
                <button onClick={handleCancelEdit} className="text-[#475569] hover:text-[#0F172A] font-bold px-2 py-1 cursor-pointer rounded-[6px] hover:bg-white/60">✕</button>
              </div>

              {/* 2 Tabs: Tự gõ vs Sửa bằng AI */}
              <div className="grid grid-cols-2 gap-1.5 bg-white/75 p-1 rounded-[10px] border border-[#C7D6F2] text-xs">
                <button
                  type="button"
                  onClick={() => setEditModalMode('manual')}
                  className={`py-2 px-3 rounded-[7px] font-bold inline-flex items-center justify-center gap-1.5 transition cursor-pointer ${
                    editModalMode === 'manual'
                      ? 'bg-gradient-to-b from-[#5B7CFA] to-[#4361EE] text-white shadow-xs'
                      : 'text-[#334155] hover:text-[#0F172A] hover:bg-white/80'
                  }`}
                >
                  <Edit3 className="w-3.5 h-3.5" />
                  <span>Tự gõ chỉnh sửa</span>
                </button>
                <button
                  type="button"
                  onClick={() => setEditModalMode('ai')}
                  className={`py-2 px-3 rounded-[7px] font-bold inline-flex items-center justify-center gap-1.5 transition cursor-pointer ${
                    editModalMode === 'ai'
                      ? 'bg-gradient-to-b from-[#FF758C] to-[#F95A3A] text-white shadow-xs'
                      : 'text-[#334155] hover:text-[#0F172A] hover:bg-white/80'
                  }`}
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Sửa nội dung bằng AI</span>
                </button>
              </div>
            </div>

            {/* Body */}
            <div className="p-6 overflow-y-auto space-y-3.5 text-xs flex-1">
              {editModalMode === 'ai' ? (
                <div className="space-y-4">
                  {/* Tóm tắt bản hiện tại */}
                  <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-1">
                    <div className="flex items-center justify-between text-[11px] font-bold text-slate-600">
                      <span>Bản thảo hiện tại đang chỉnh ({activePostMeta?.channel || 'Facebook'})</span>
                      <span className="font-mono text-slate-400">
                        {[postContent.hook, postContent.body].filter(Boolean).join('\n').length} ký tự
                      </span>
                    </div>
                    <p className="text-[11.5px] text-slate-700 line-clamp-3 whitespace-pre-line">
                      {[postContent.hook, postContent.body].filter(Boolean).join('\n')}
                    </p>
                  </div>

                  {/* Ô nhập lệnh sửa bằng AI */}
                  <div className="space-y-2">
                    <label className="font-bold text-slate-800 block">
                      Bạn muốn AI sửa nội dung như thế nào?
                    </label>
                    <textarea
                      rows="3"
                      value={aiEditInstruction}
                      onChange={(e) => setAiEditInstruction(e.target.value)}
                      placeholder="VD: Viết ngắn lại còn 4 dòng cho gọn, bỏ đoạn mua online, nhấn mạnh mua lạnh tại GS25 & Circle K, giọng tự nhiên hơn..."
                      className="w-full p-3 border border-indigo-200 bg-white rounded-xl focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15 leading-relaxed"
                    />
                    <div className="flex flex-wrap gap-1.5">
                      {AI_EDIT_PRESETS.map(preset => (
                        <button
                          key={preset}
                          type="button"
                          onClick={() => setAiEditInstruction(prev => {
                            const cur = (prev || '').trim();
                            if (!cur) return preset;
                            if (cur.toLowerCase().includes(preset.toLowerCase())) return cur;
                            return `${cur}; ${preset}`;
                          })}
                          className="px-2.5 py-1 rounded-full bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200/80 text-[11px] font-semibold transition cursor-pointer"
                        >
                          + {preset}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Phạm vi & Phong cách */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="font-bold text-slate-700 block mb-1">Phạm vi AI chỉnh sửa</label>
                      <select
                        value={aiEditScope}
                        onChange={(e) => setAiEditScope(e.target.value)}
                        className="w-full p-2 border border-slate-200 rounded-lg bg-white focus:outline-none focus:border-indigo-500 font-medium"
                      >
                        {AI_EDIT_SCOPES.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="font-bold text-slate-700 block mb-1">Phong cách đích</label>
                      <select
                        value={aiEditStyle}
                        onChange={(e) => setAiEditStyle(e.target.value)}
                        className="w-full p-2 border border-slate-200 rounded-lg bg-white focus:outline-none focus:border-indigo-500 font-medium"
                      >
                        <option value="keep">Giữ nguyên phong cách hiện tại</option>
                        {AD_STYLE_OPTIONS.filter(o => o.id !== 'auto_mix').map(o => (
                          <option key={o.id} value={o.id}>{o.label}</option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {aiEditError && (
                    <div className="px-3 py-2 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 font-semibold flex items-center gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0" />
                      <span>{aiEditError}</span>
                    </div>
                  )}

                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setAiEditInstruction('')}
                      disabled={!aiEditInstruction || isAiEditing}
                      className="text-[11px] text-slate-500 hover:text-slate-700 disabled:opacity-40 cursor-pointer"
                    >
                      Xóa yêu cầu
                    </button>
                    <button
                      type="button"
                      onClick={handleRunAiEdit}
                      disabled={isAiEditing || !activePostId}
                      className="px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-bold inline-flex items-center gap-2 shadow-sm disabled:opacity-50 cursor-pointer"
                    >
                      {isAiEditing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                      <span>{isAiEditing ? 'AI đang chỉnh sửa bản thảo...' : 'AI sửa nội dung ngay'}</span>
                    </button>
                  </div>

                  {/* Kết quả đề xuất từ AI */}
                  {aiEditProposal?.proposed && (
                    <div className="p-4 rounded-xl border border-emerald-200 bg-emerald-50/50 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-emerald-200/80">
                        <div className="flex items-center gap-1.5 font-bold text-emerald-900">
                          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                          <span>Bản AI vừa chỉnh sửa</span>
                        </div>
                        <div className="flex items-center gap-1.5 text-[10px] font-mono font-bold">
                          {aiEditProposal.audit?.compliance_score != null && (
                            <span className="px-2 py-0.5 rounded-full bg-white border border-emerald-200 text-emerald-700">
                              Tuân thủ: {aiEditProposal.audit.compliance_score}/100
                            </span>
                          )}
                          {aiEditProposal.audit?.quality_score != null && (
                            <span className="px-2 py-0.5 rounded-full bg-white border border-indigo-200 text-indigo-700">
                              Chất lượng: {aiEditProposal.audit.quality_score}/100
                            </span>
                          )}
                        </div>
                      </div>

                      {aiEditProposal.change_summary && (
                        <div className="text-[11.5px] font-semibold text-emerald-800 bg-white/90 px-3 py-1.5 rounded-lg border border-emerald-200/70">
                          Tóm tắt thay đổi: {aiEditProposal.change_summary}
                        </div>
                      )}

                      <div className="bg-white rounded-xl border border-slate-200 p-3 space-y-2">
                        {aiEditProposal.proposed.hook && (
                          <p className="font-semibold text-slate-900">{aiEditProposal.proposed.hook}</p>
                        )}
                        <p className="whitespace-pre-line text-slate-700 leading-relaxed">
                          {aiEditProposal.proposed.content}
                        </p>
                        {(aiEditProposal.proposed.hashtags || []).length > 0 && (
                          <div className="text-indigo-600 text-[11px] flex flex-wrap gap-1.5">
                            {aiEditProposal.proposed.hashtags.map(h => <span key={h}>{h}</span>)}
                          </div>
                        )}
                        {aiEditProposal.proposed.ad_meta?.headline && (
                          <div className="pt-2 border-t border-slate-100 text-[11px] text-slate-600 flex flex-wrap gap-x-3 gap-y-1">
                            <span><strong>Headline:</strong> {aiEditProposal.proposed.ad_meta.headline}</span>
                            <span><strong>CTA:</strong> {aiEditProposal.proposed.ad_meta.cta_button}</span>
                          </div>
                        )}
                        {aiEditProposal.proposed.ad_meta?.pinned_comment && (
                          <div className="text-[11px] text-slate-600">
                            <strong>Bình luận ghim:</strong> {aiEditProposal.proposed.ad_meta.pinned_comment}
                          </div>
                        )}
                        {aiEditProposal.proposed.ad_meta?.video_script && (
                          <div className="pt-2 border-t border-slate-100 text-[11px] text-slate-600 whitespace-pre-line font-mono">
                            <strong>Kịch bản video:</strong>{'\n'}{aiEditProposal.proposed.ad_meta.video_script}
                          </div>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() => setAiEditProposal(null)}
                          className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 font-semibold cursor-pointer"
                        >
                          Bỏ qua
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            applyDraftToEditorState(aiEditProposal.proposed);
                            setEditModalMode('manual');
                            setActionMsg({ type: 'ok', text: 'Đã đưa bản AI sang khung Tự gõ để bạn tinh chỉnh thêm.' });
                          }}
                          className="px-3.5 py-1.5 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 font-bold cursor-pointer"
                        >
                          Áp dụng &amp; Tự gõ chỉnh thêm
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            const updatedDraft = applyDraftToEditorState(aiEditProposal.proposed);
                            handleSaveEdit(updatedDraft, aiEditProposal.audit?.compliance_score ?? null);
                          }}
                          className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-bold shadow-xs cursor-pointer"
                        >
                          Lưu bản AI này vào CSDL
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <>
                  <div className="flex items-center justify-between gap-2 bg-indigo-50/60 border border-indigo-100 rounded-xl px-3 py-2 text-[11px]">
                    <span className="text-slate-600">Đang ở chế độ <strong>Tự gõ trực tiếp</strong>. Muốn AI viết/rút gọn giúp trước?</span>
                    <button
                      type="button"
                      onClick={() => setEditModalMode('ai')}
                      className="text-indigo-700 hover:underline font-bold inline-flex items-center gap-1 shrink-0 cursor-pointer"
                    >
                      <Sparkles className="w-3 h-3" /> Mở Sửa bằng AI →
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="font-bold text-slate-700 block mb-1">Tên Fanpage / Thương hiệu hiển thị</label>
                      <input
                        type="text"
                        value={postContent.ad_meta?.brand_display_name || ''}
                        onChange={(e) => setPostContent({ ...postContent, ad_meta: { ...postContent.ad_meta, brand_display_name: e.target.value } })}
                        className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500"
                      />
                    </div>
                    <div className="flex items-end">
                      <label className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 border border-slate-200 w-full cursor-pointer">
                        <input
                          type="checkbox"
                          checked={Boolean(postContent.ad_meta?.is_sponsored)}
                          onChange={(e) => setPostContent({ ...postContent, ad_meta: { ...postContent.ad_meta, is_sponsored: e.target.checked } })}
                          className="accent-indigo-600"
                        />
                        <span className="font-semibold text-slate-700">Hiển thị nhãn "Được tài trợ" (Paid Ad)</span>
                      </label>
                    </div>
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="font-bold text-slate-700">Hook (dòng mở đầu)</label>
                      <span className="text-[10px] font-mono text-slate-400">{(postContent.hook || '').length} ký tự</span>
                    </div>
                    <textarea
                      rows="2"
                      value={postContent.hook}
                      onChange={(e) => setPostContent({ ...postContent, hook: e.target.value })}
                      className="w-full p-2.5 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="font-bold text-slate-700">Primary Text / Thân bài</label>
                      <span className="text-[10px] font-mono text-slate-400">
                        {(postContent.body || '').length} ký tự • {postContent.body ? postContent.body.split('\n').filter(Boolean).length : 0} đoạn
                      </span>
                    </div>
                    <textarea
                      rows="5"
                      value={postContent.body}
                      onChange={(e) => setPostContent({ ...postContent, body: e.target.value })}
                      className="w-full p-2.5 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500 leading-relaxed"
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div className="sm:col-span-2">
                      <label className="font-bold text-slate-700 block mb-1">Headline (dòng đậm dưới ảnh Facebook Ads)</label>
                      <input
                        type="text"
                        value={postContent.ad_meta?.headline || ''}
                        onChange={(e) => setPostContent({ ...postContent, ad_meta: { ...postContent.ad_meta, headline: e.target.value } })}
                        placeholder="VD: LumiLeaf Matcha Yuzu — 0g đường, 15 kcal"
                        className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500"
                      />
                    </div>
                    <div>
                      <label className="font-bold text-slate-700 block mb-1">Nút CTA</label>
                      <select
                        value={postContent.ad_meta?.cta_button || 'Tìm hiểu thêm'}
                        onChange={(e) => setPostContent({ ...postContent, ad_meta: { ...postContent.ad_meta, cta_button: e.target.value } })}
                        className="w-full p-2 border border-slate-200 rounded-lg bg-white focus:outline-none focus:border-indigo-500"
                      >
                        {CTA_BUTTON_CHOICES.map(btn => <option key={btn} value={btn}>{btn}</option>)}
                      </select>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="font-bold text-slate-700 block mb-1">Mô tả phụ (Description dưới Headline)</label>
                      <input
                        type="text"
                        value={postContent.ad_meta?.description || ''}
                        onChange={(e) => setPostContent({ ...postContent, ad_meta: { ...postContent.ad_meta, description: e.target.value } })}
                        placeholder="VD: 32.000đ/chai • GS25, Circle K, FamilyMart"
                        className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500"
                      />
                    </div>
                    <div>
                      <label className="font-bold text-slate-700 block mb-1">Hashtags (cách nhau bằng dấu cách)</label>
                      <input
                        type="text"
                        value={(postContent.hashtags || []).join(' ')}
                        onChange={(e) => setPostContent({ ...postContent, hashtags: e.target.value.split(/[\s,]+/).filter(Boolean).map(t => t.startsWith('#') ? t : `#${t}`) })}
                        className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500 font-mono"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Gợi ý Text nổi bật trên ảnh (Visual Text Overlay)</label>
                    <textarea
                      rows="2"
                      value={postContent.ad_meta?.visual_text || ''}
                      onChange={(e) => setPostContent({ ...postContent, ad_meta: { ...postContent.ad_meta, visual_text: e.target.value } })}
                      placeholder="VD: 15H NHẸ BỤNG&#10;0G ĐƯỜNG • 15 KCAL"
                      className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500 font-bold"
                    />
                  </div>

                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Bình luận ghim (Pinned Comment — giá / link / điểm bán)</label>
                    <textarea
                      rows="2"
                      value={postContent.ad_meta?.pinned_comment || ''}
                      onChange={(e) => setPostContent({ ...postContent, ad_meta: { ...postContent.ad_meta, pinned_comment: e.target.value } })}
                      placeholder="Ghim nhanh giá, chỗ mua, link đặt hàng..."
                      className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500"
                    />
                  </div>

                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Kịch bản quay video tách riêng <span className="text-slate-400 font-normal">(chỉ hiện ở tab TikTok Script Card — không hiện trên Facebook/Web)</span></label>
                    <textarea
                      rows="4"
                      value={postContent.ad_meta?.video_script || ''}
                      onChange={(e) => setPostContent({ ...postContent, ad_meta: { ...postContent.ad_meta, video_script: e.target.value } })}
                      placeholder="[0–3s] Góc quay + Thoại... (để trống nếu là bài ảnh/Facebook thuần)"
                      className="w-full p-2 border border-slate-200 rounded-lg focus:outline-none focus:border-indigo-500 font-mono text-[11px]"
                    />
                  </div>
                </>
              )}
            </div>

            <div className="flex justify-end gap-2 px-6 py-3.5 border-t border-slate-200 bg-slate-50 shrink-0">
              <button onClick={handleCancelEdit} className="px-4 py-2 border border-slate-200 bg-white rounded-lg text-slate-600 text-xs font-bold cursor-pointer">Hủy</button>
              {editModalMode === 'manual' && (
                <button onClick={() => handleSaveEdit()} className="px-4 py-2 bg-[#C43E1F] hover:bg-[#A63318] text-white rounded-lg text-xs font-bold shadow cursor-pointer">Lưu vào CSDL</button>
              )}
            </div>
          </div>
        </div>,
        document.body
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
