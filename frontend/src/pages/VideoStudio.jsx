import React, { useState, useRef, useEffect, useMemo } from 'react';
import {
  Film, Video, Upload, Loader2, CheckCircle2, AlertTriangle,
  Clock, Zap, ExternalLink, Sparkles, Image as ImageIcon,
  Music, Download, ArrowUp, ArrowDown, RefreshCw, Plus, Trash2,
  Volume2, ShieldCheck, Layers, FileText, Cpu
} from 'lucide-react';
import {
  generateVideoScriptV31,
  generateVideoSceneVisuals,
  uploadVideoStudioMedia,
  assembleVideoV31,
  generateVideoAiClip2B,
  getVideoTemplatesAndStatus,
  getMediaAssets,
  auditKocVideo,
  publishPostNow,
  fetchPosts
} from '../api';

const API_BASE = import.meta.env.VITE_API_URL || '/api';
const MEDIA_BASE = API_BASE.replace('/api', '');

const INDUSTRIES = [
  { id: 'cosmetics', name: 'Mỹ phẩm & Chăm sóc da' },
  { id: 'fashion', name: 'Thời trang & Dệt may' },
  { id: 'electronics', name: 'Điện tử & Công nghệ' },
  { id: 'fnb', name: 'Ẩm thực & Đồ uống (F&B)' },
  { id: 'general', name: 'Đa ngành / Tổng hợp' },
];

export default function VideoStudio({ currentCampaign, posts = [] }) {
  const [activeTab, setActiveTab] = useState('produce'); // produce | audit
  const [step, setStep] = useState(1); // 1: Thiết lập -> 2: Kịch bản AI -> 3: Hình/Clip từng cảnh -> 4: Dựng & Tinh chỉnh -> 5: Preview & Export

  // Catalog & Provider status
  const [catalog, setCatalog] = useState(null);
  const [mediaLibrary, setMediaLibrary] = useState([]);
  const [pickerSceneIdx, setPickerSceneIdx] = useState(null);

  // Step 1: Thiết lập video
  const [livePosts, setLivePosts] = useState(posts);
  const [selectedPostId, setSelectedPostId] = useState('');
  const [industry, setIndustry] = useState('cosmetics');
  const [templateId, setTemplateId] = useState('product_ad');
  const [targetDuration, setTargetDuration] = useState(30);
  const [aspectRatio, setAspectRatio] = useState('9:16');
  const [voiceId, setVoiceId] = useState('female_warm');
  const [voiceSpeed, setVoiceSpeed] = useState(1.0);
  const [enableTts, setEnableTts] = useState(true);
  const [productName, setProductName] = useState((currentCampaign && currentCampaign.product_name) || '');
  const [productImgUrl, setProductImgUrl] = useState('');

  // Step 2 & 3: Kịch bản 3-10 cảnh + hình/clip từng cảnh
  const [scenes, setScenes] = useState([]);
  const [isScripting, setIsScripting] = useState(false);
  const [generatingSceneIdx, setGeneratingSceneIdx] = useState(null); // null | 'all' | number
  const [uploadingSceneIdx, setUploadingSceneIdx] = useState(null);
  const [aiClipProvider, setAiClipProvider] = useState('runway');

  // Step 4: Tinh chỉnh dựng (nhạc nền, phụ đề an toàn, logo, CTA)
  const [bgmUrl, setBgmUrl] = useState('');
  const [bgmVolume, setBgmVolume] = useState(0.18);
  const [bgmRightsConfirmed, setBgmRightsConfirmed] = useState(true);
  const [burnSubtitles, setBurnSubtitles] = useState(true);
  const [brandLogoUrl, setBrandLogoUrl] = useState('');
  const [ctaEndText, setCtaEndText] = useState('');

  // Step 5: Preview, Render lại 1 cảnh & Export
  const [projectKey, setProjectKey] = useState('');
  const [isAssembling, setIsAssembling] = useState(false);
  const [rerenderingIdx, setRerenderingIdx] = useState(null);
  const [videoResult, setVideoResult] = useState(null);
  const [videoBust, setVideoBust] = useState(0);
  const [videoError, setVideoError] = useState('');
  const [videoNotice, setVideoNotice] = useState('');
  const [isPublishing, setIsPublishing] = useState(false);
  const [publishResult, setPublishResult] = useState(null);

  // Tải catalog Video Studio + danh sách bài viết thật + Media Library
  useEffect(() => {
    let cancelled = false;
    getVideoTemplatesAndStatus().then(res => {
      if (!cancelled && res) setCatalog(res);
    });
    getMediaAssets({ campaign_id: currentCampaign?.id, limit: 40 }).then(list => {
      if (!cancelled && Array.isArray(list)) setMediaLibrary(list);
    });
    async function syncLivePosts() {
      const list = await fetchPosts(currentCampaign?.id);
      if (cancelled) return;
      const resolved = (Array.isArray(list) && list.length > 0) ? list : (await fetchPosts());
      if (!cancelled && Array.isArray(resolved) && resolved.length > 0) {
        setLivePosts(resolved);
        setSelectedPostId(prev => (prev && resolved.some(p => String(p.id) === String(prev)) ? prev : String(resolved[0].id)));
      }
    }
    syncLivePosts();
    if (currentCampaign?.product_name) setProductName(currentCampaign.product_name);
    return () => { cancelled = true; };
  }, [currentCampaign?.id]);

  const templates = useMemo(() => {
    const list = catalog?.templates || [];
    return list.filter(t => (t.industries || ['all']).includes('all') || (t.industries || []).includes(industry));
  }, [catalog, industry]);

  const missingMediaCount = useMemo(
    () => scenes.filter(sc => !sc.media_url).length,
    [scenes]
  );

  const totalSceneDuration = useMemo(
    () => scenes.reduce((acc, sc) => acc + Number(sc.duration_sec || 0), 0),
    [scenes]
  );

  // Bước 2: Sinh kịch bản AI (3-10 cảnh)
  const handleGenerateScript = async () => {
    setIsScripting(true);
    setVideoError('');
    setVideoNotice('');
    const res = await generateVideoScriptV31({
      post_id: selectedPostId ? Number(selectedPostId) : null,
      campaign_id: currentCampaign?.id || null,
      product_name: productName,
      industry,
      template_id: templateId,
      target_duration_sec: targetDuration,
      channel: aspectRatio === '9:16' ? 'TikTok' : 'Facebook',
    });
    setIsScripting(false);
    if (res && Array.isArray(res.script_scenes) && res.script_scenes.length > 0) {
      setScenes(res.script_scenes);
      setProjectKey(`proj_${selectedPostId || 'custom'}_${Date.now() % 100000}`);
      setStep(2);
      setVideoNotice(`Đã tạo kịch bản ${res.script_scenes.length} cảnh (${targetDuration}s). Bạn có thể chỉnh sửa chi tiết trước khi gắn hình ảnh.`);
    } else {
      setVideoError(res?.detail || 'Không thể sinh kịch bản video.');
    }
  };

  const updateScene = (idx, field, value) => {
    setScenes(prev => prev.map((sc, i) => (i === idx ? { ...sc, [field]: value } : sc)));
  };

  const moveScene = (idx, dir) => {
    setScenes(prev => {
      const target = idx + dir;
      if (target < 0 || target >= prev.length) return prev;
      const copy = [...prev];
      const [item] = copy.splice(idx, 1);
      copy.splice(target, 0, item);
      return copy.map((sc, i) => ({ ...sc, scene_index: i + 1 }));
    });
  };

  const addScene = () => {
    if (scenes.length >= 10) return;
    setScenes(prev => [
      ...prev,
      {
        scene_id: `sc_${Date.now() % 10000}`,
        scene_index: prev.length + 1,
        stage_label: `Cảnh ${prev.length + 1}`,
        visual_text: '',
        subtitle_text: '',
        voiceover_text: '',
        visual_prompt: `Commercial shot for ${productName || 'product'}, clean studio lighting, no text`,
        camera_angle: 'close_up',
        camera_motion: 'zoom_in',
        duration_sec: 4.0,
        transition: 'fade',
        sound_note: 'Nhạc nền nhẹ',
        media_url: null,
        media_type: 'image',
      }
    ]);
  };

  const removeScene = (idx) => {
    if (scenes.length <= 1) return;
    setScenes(prev => prev.filter((_, i) => i !== idx).map((sc, i) => ({ ...sc, scene_index: i + 1 })));
  };

  // Bước 3: Tạo ảnh AI (Phase 1 Cloudflare FLUX) cho 1 cảnh hoặc tất cả cảnh thiếu
  const handleGenerateSceneVisuals = async (sceneIndex = null) => {
    setGeneratingSceneIdx(sceneIndex === null ? 'all' : sceneIndex);
    setVideoError('');
    setVideoNotice('');
    const res = await generateVideoSceneVisuals({
      campaign_id: currentCampaign?.id || null,
      post_id: selectedPostId ? Number(selectedPostId) : null,
      product_name: productName || 'Sản phẩm thương mại',
      product_image_url: productImgUrl || null,
      industry,
      aspect_ratio: aspectRatio,
      style_preset: industry === 'cosmetics' ? 'skincare_glow' : 'studio_minimal',
      scenes,
      scene_index: sceneIndex,
      provider: 'auto',
      allow_local_fallback: true,
    });
    setGeneratingSceneIdx(null);
    if (res && Array.isArray(res.scenes)) {
      setScenes(res.scenes);
      if (res.errors && res.errors.length > 0) {
        setVideoError(res.errors.join(' | '));
      } else {
        setVideoNotice(`Đã tạo thành công ảnh AI thật cho ${res.generated_count} phân cảnh!`);
      }
      getMediaAssets({ campaign_id: currentCampaign?.id, limit: 40 }).then(list => {
        if (Array.isArray(list)) setMediaLibrary(list);
      });
    } else {
      setVideoError(res?.detail || 'Lỗi khi tạo ảnh cho cảnh.');
    }
  };

  // Upload ảnh hoặc clip video thật cho 1 cảnh
  const handleUploadSceneMedia = async (e, idx) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingSceneIdx(idx);
    setVideoError('');
    const res = await uploadVideoStudioMedia(file, 'scene_media', currentCampaign?.id || null, true);
    setUploadingSceneIdx(null);
    if (res && res.success) {
      setScenes(prev => prev.map((sc, i) => (
        i === idx ? { ...sc, media_url: res.file_url, media_type: res.media_type, ai_generated: false, visual_provider: 'user_upload' } : sc
      )));
      setVideoNotice(`Đã gắn ${res.media_type === 'video' ? 'video clip' : 'ảnh'} "${res.filename}" cho Cảnh ${idx + 1}.`);
    } else {
      setVideoError(res?.detail || 'Không thể tải tệp media lên.');
    }
  };

  // Phase 2B: Tạo clip bằng Video AI Provider (Runway / Veo / Kling) cho 1 cảnh
  const handleGenerateAiClip2B = async (idx) => {
    const sc = scenes[idx];
    setGeneratingSceneIdx(idx);
    setVideoError('');
    const res = await generateVideoAiClip2B({
      campaign_id: currentCampaign?.id || null,
      post_id: selectedPostId ? Number(selectedPostId) : null,
      provider: aiClipProvider,
      prompt: sc.visual_prompt || sc.visual_text || productName,
      duration_sec: sc.duration_sec || 5,
      aspect_ratio: aspectRatio,
      image_url: sc.media_type === 'image' ? sc.media_url : null,
    });
    setGeneratingSceneIdx(null);
    if (res && res.success && res.clip_url) {
      setScenes(prev => prev.map((s, i) => (
        i === idx ? { ...s, media_url: res.clip_url, media_type: 'video', ai_generated: true, visual_provider: res.provider } : s
      )));
      setVideoNotice(`Đã tạo clip AI (${res.provider}) cho Cảnh ${idx + 1}!`);
    } else {
      setVideoError(res?.detail || 'Video AI Provider 2B chưa cấu hình key — hãy dùng chế độ dựng Phase 2A bằng ảnh thật.');
    }
  };

  const handleUploadBgm = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const res = await uploadVideoStudioMedia(file, 'bgm', currentCampaign?.id || null, bgmRightsConfirmed);
    if (res && res.success) {
      setBgmUrl(res.file_url);
      setVideoNotice(`Đã tải nhạc nền có bản quyền: ${res.filename}`);
    } else {
      setVideoError(res?.detail || 'Không tải được nhạc nền.');
    }
  };

  const handleUploadLogo = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const res = await uploadVideoStudioMedia(file, 'logo', currentCampaign?.id || null, true);
    if (res && res.success) {
      setBrandLogoUrl(res.file_url);
      setVideoNotice(`Đã tải logo thương hiệu: ${res.filename}`);
    } else {
      setVideoError(res?.detail || 'Không tải được logo.');
    }
  };

  // Bước 4 -> 5: Dựng toàn bộ video hoặc Render lại riêng 1 cảnh
  const handleAssembleVideo = async (rerenderOnlyIndex = null) => {
    if (scenes.length === 0) {
      setVideoError('Chưa có kịch bản phân cảnh.');
      return;
    }
    if (missingMediaCount > 0) {
      setVideoError(`Còn ${missingMediaCount} cảnh chưa có hình ảnh/clip thật. Vui lòng gắn hình ở Bước 3 (không dựng video chữ trên nền màu).`);
      setStep(3);
      return;
    }

    if (rerenderOnlyIndex !== null) setRerenderingIdx(rerenderOnlyIndex);
    else setIsAssembling(true);
    setVideoError('');
    setVideoNotice('');
    setPublishResult(null);

    const key = projectKey || `proj_${selectedPostId || 'vid'}_${Date.now() % 100000}`;
    setProjectKey(key);

    const res = await assembleVideoV31({
      project_key: key,
      campaign_id: currentCampaign?.id || null,
      post_id: selectedPostId ? Number(selectedPostId) : null,
      aspect_ratio: aspectRatio,
      voice_id: voiceId,
      voice_speed: voiceSpeed,
      enable_tts: enableTts,
      bgm_url: bgmUrl || null,
      bgm_volume: bgmVolume,
      burn_subtitles: burnSubtitles,
      brand_logo_url: brandLogoUrl || null,
      cta_end_text: ctaEndText,
      require_real_media: true,
      rerender_only_scene_index: rerenderOnlyIndex,
      scenes,
    });

    setIsAssembling(false);
    setRerenderingIdx(null);

    if (res && res.success && res.video_url) {
      setVideoResult(res);
      setVideoBust(Date.now());
      setStep(5);
      setVideoNotice(
        rerenderOnlyIndex !== null
          ? `Đã render lại riêng Cảnh #${rerenderOnlyIndex + 1} (giữ nguyên các cảnh còn lại) trong ${((res.duration_ms || 0) / 1000).toFixed(1)}s!`
          : `Đã dựng hoàn chỉnh video ${res.resolution} (${res.duration_sec}s) trong ${((res.duration_ms || 0) / 1000).toFixed(1)}s!`
      );
    } else {
      setVideoError(res?.detail || 'Lỗi khi dựng video bằng FFmpeg.');
    }
  };

  const handlePublishVideo = async () => {
    if (!selectedPostId) return;
    setIsPublishing(true);
    const res = await publishPostNow(Number(selectedPostId));
    setIsPublishing(false);
    if (res) setPublishResult(res);
  };

  // ── Tab 2: KOC Video Auditor (STT thật) ─────────────────────────
  const [kocFile, setKocFile] = useState(null);
  const [kocObjectUrl, setKocObjectUrl] = useState('');
  const [isAuditing, setIsAuditing] = useState(false);
  const [auditResult, setAuditResult] = useState(null);
  const [auditError, setAuditError] = useState('');
  const videoRef = useRef(null);

  const handleAuditUpload = (e) => {
    const file = e.target.files?.[0];
    if (file) {
      if (kocObjectUrl) URL.revokeObjectURL(kocObjectUrl);
      setKocFile(file);
      setKocObjectUrl(URL.createObjectURL(file));
      setAuditResult(null);
      setAuditError('');
    }
  };

  const handleRunAudit = async () => {
    if (!kocFile) { setAuditError('Vui lòng tải lên file video hoặc audio KOC.'); return; }
    setIsAuditing(true);
    setAuditError('');
    const formData = new FormData();
    formData.append('video', kocFile);
    if (currentCampaign?.id) formData.append('campaign_id', String(currentCampaign.id));
    const res = await auditKocVideo(formData);
    setIsAuditing(false);
    if (res && !res.error && res.compliance_score !== undefined) {
      setAuditResult(res);
    } else {
      setAuditError(res?.detail || 'Lỗi kiểm duyệt video KOC.');
    }
  };

  const seekTo = (seconds) => {
    if (videoRef.current && Number.isFinite(Number(seconds))) {
      videoRef.current.currentTime = Number(seconds);
      videoRef.current.play();
    }
  };

  const fmt = (secs) => {
    const n = Math.max(0, Number(secs || 0));
    const m = Math.floor(n / 60).toString().padStart(2, '0');
    const s = Math.floor(n % 60).toString().padStart(2, '0');
    return `${m}:${s}`;
  };

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* ── Header ── */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-purple-600 to-indigo-600 flex items-center justify-center shadow-sm">
              <Film className="w-5 h-5 text-white" />
            </div>
            <div>
              <h1 className="font-black text-lg text-slate-900 leading-tight flex items-center gap-2">
                Video Studio <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-purple-100 text-purple-700">v3.1</span>
              </h1>
              <p className="text-xs text-slate-500">
                Sản xuất video ngắn nhiều cảnh (Ken Burns + Phụ đề vùng an toàn TikTok/Reels + Gemini TTS) & Kiểm duyệt KOC bằng STT thật
              </p>
            </div>
          </div>

          <div className="flex gap-1 bg-slate-100 p-1 rounded-xl">
            {[
              { id: 'produce', label: '🎬 Dựng Video 5 Bước' },
              { id: 'audit', label: '🔍 Kiểm duyệt KOC (STT thật)' }
            ].map(t => (
              <button
                key={t.id}
                onClick={() => setActiveTab(t.id)}
                className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition ${
                  activeTab === t.id ? 'bg-white shadow text-purple-700' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>

        {/* Trạng thái Provider (Phase 2A + 2B trung thực) */}
        {catalog && activeTab === 'produce' && (
          <div className="flex flex-wrap items-center gap-2 text-[11px] pt-2 border-t border-slate-100">
            <Cpu className="w-3.5 h-3.5 text-indigo-600" />
            <span className="px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-700 font-semibold">
              Phase 2A (FFmpeg Ken Burns + Cloudflare FLUX): Sẵn sàng ($0)
            </span>
            {catalog.tts?.providers?.map(tp => (
              <span key={tp.provider} className={`px-2 py-0.5 rounded border font-mono ${tp.configured ? 'bg-indigo-50 border-indigo-200 text-indigo-700' : 'bg-slate-50 border-slate-200 text-slate-500'}`}>
                TTS {tp.provider}: {tp.configured ? 'OK' : 'Thiếu key'}
              </span>
            ))}
            {catalog.video_ai?.providers?.map(vp => (
              <span key={vp.provider} title={vp.note} className={`px-2 py-0.5 rounded border font-mono ${vp.configured ? 'bg-purple-50 border-purple-200 text-purple-700' : 'bg-amber-50 border-amber-200 text-amber-700'}`}>
                2B {vp.provider}: {vp.configured ? `$${vp.cost_per_sec_usd}/s` : `Thiếu ${vp.env_var}`}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* ═══════════════════════════════════════════════════════════
          TAB 1 — DỰNG VIDEO NGẮN 5 BƯỚC (PHASE 2A + 2B)
      ═══════════════════════════════════════════════════════════ */}
      {activeTab === 'produce' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-5">
          {/* 5-Step Progress Stepper */}
          <div className="flex flex-wrap items-center gap-1.5 pb-3 border-b border-slate-100 text-xs">
            {[
              { n: 1, label: '1. Thiết lập' },
              { n: 2, label: `2. Kịch bản AI (${scenes.length})` },
              { n: 3, label: `3. Hình/Clip từng cảnh${missingMediaCount > 0 ? ` (${missingMediaCount} thiếu)` : ''}` },
              { n: 4, label: '4. Dựng & Âm thanh' },
              { n: 5, label: '5. Preview & Export' }
            ].map(s => (
              <button
                key={s.n}
                onClick={() => setStep(s.n)}
                disabled={(s.n >= 2 && scenes.length === 0) || (s.n === 5 && !videoResult)}
                className={`px-3 py-1.5 rounded-lg font-semibold transition ${
                  step === s.n
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'bg-slate-50 text-slate-600 hover:bg-slate-100 disabled:opacity-40'
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>

          {/* Alerts */}
          {videoError && (
            <div className="flex items-start gap-2 text-rose-700 text-xs bg-rose-50 border border-rose-200 rounded-xl px-3.5 py-2.5">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{videoError}</span>
            </div>
          )}
          {videoNotice && (
            <div className="flex items-start gap-2 text-emerald-700 text-xs bg-emerald-50 border border-emerald-200 rounded-xl px-3.5 py-2.5">
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{videoNotice}</span>
            </div>
          )}

          {/* ══ BƯỚC 1: THIẾT LẬP VIDEO ══ */}
          {step === 1 && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
                <div>
                  <label className="font-bold text-slate-700 block mb-1">Bài viết chiến dịch nguồn</label>
                  <select
                    value={selectedPostId}
                    onChange={e => setSelectedPostId(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 bg-white"
                  >
                    <option value="">-- Tự do (theo tên sản phẩm) --</option>
                    {livePosts.map(p => (
                      <option key={p.id} value={p.id}>
                        #{p.id} — {(p.title || `Bài viết ${p.id}`).slice(0, 55)}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="font-bold text-slate-700 block mb-1">Ngành hàng (Preset đa ngành)</label>
                  <select
                    value={industry}
                    onChange={e => setIndustry(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 bg-white"
                  >
                    {INDUSTRIES.map(ind => <option key={ind.id} value={ind.id}>{ind.name}</option>)}
                  </select>
                </div>

                <div>
                  <label className="font-bold text-slate-700 block mb-1">Tên sản phẩm / Chủ đề</label>
                  <input
                    type="text"
                    value={productName}
                    onChange={e => setProductName(e.target.value)}
                    placeholder="VD: Serum PureGlow Niacinamide 10%"
                    className="w-full border border-slate-200 rounded-lg px-3 py-2"
                  />
                </div>
              </div>

              {/* Template theo nhóm */}
              <div className="space-y-1.5">
                <label className="text-xs font-bold text-slate-700 block">Template kịch bản & nhịp dựng</label>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {(templates.length ? templates : [
                    { id: 'tiktok_viral', name: 'TikTok Viral (Hook 1–3s)', group: 'TikTok / Reels', default_duration: 30 },
                    { id: 'product_ad', name: 'Product Ad Thương Mại', group: 'Quảng cáo sản phẩm', default_duration: 30 },
                    { id: 'ugc_review', name: 'UGC Review / Unboxing', group: 'UGC & Trải nghiệm', default_duration: 30 },
                    { id: 'cinematic_commercial', name: 'Cinematic Commercial', group: 'Điện ảnh', default_duration: 30 },
                  ]).map(t => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => { setTemplateId(t.id); if (t.default_duration) setTargetDuration(t.default_duration); }}
                      className={`p-3 rounded-xl border text-left transition ${
                        templateId === t.id ? 'bg-purple-50 border-purple-500 ring-1 ring-purple-300' : 'bg-slate-50/70 border-slate-200 hover:bg-slate-100'
                      }`}
                    >
                      <div className="text-[10px] font-bold uppercase text-purple-600">{t.group}</div>
                      <div className="text-xs font-bold text-slate-900 mt-0.5">{t.name}</div>
                    </button>
                  ))}
                </div>
              </div>

              {/* Thời lượng + Tỷ lệ + Giọng đọc */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
                <div>
                  <label className="font-bold text-slate-700 block mb-1.5">Thời lượng mục tiêu (giây)</label>
                  <div className="flex gap-1.5">
                    {[15, 30, 45, 60, 90].map(sec => (
                      <button
                        key={sec}
                        type="button"
                        onClick={() => setTargetDuration(sec)}
                        className={`flex-1 py-2 rounded-lg border font-bold transition ${
                          targetDuration === sec ? 'bg-purple-600 text-white border-purple-600' : 'bg-white border-slate-200 text-slate-600'
                        }`}
                      >
                        {sec}s
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="font-bold text-slate-700 block mb-1.5">Tỷ lệ khung hình</label>
                  <div className="flex gap-1.5">
                    {[
                      { r: '9:16', label: '9:16 (Reels/TikTok)' },
                      { r: '1:1', label: '1:1 (Feed)' },
                      { r: '4:5', label: '4:5 (IG)' }
                    ].map(ar => (
                      <button
                        key={ar.r}
                        type="button"
                        onClick={() => setAspectRatio(ar.r)}
                        className={`flex-1 py-2 px-2 rounded-lg border font-bold text-[11px] transition ${
                          aspectRatio === ar.r ? 'bg-purple-600 text-white border-purple-600' : 'bg-white border-slate-200 text-slate-600'
                        }`}
                      >
                        {ar.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="font-bold text-slate-700 block mb-1.5">Giọng đọc AI (Gemini TTS / Edge)</label>
                  <select
                    value={voiceId}
                    onChange={e => setVoiceId(e.target.value)}
                    className="w-full border border-slate-200 rounded-lg px-3 py-2 bg-white"
                  >
                    {(catalog?.tts?.voices || [
                      { id: 'female_warm', name: 'Nữ truyền cảm (Aoede)' },
                      { id: 'female_bright', name: 'Nữ năng động (Kore)' },
                      { id: 'male_confident', name: 'Nam chuyên gia (Puck)' },
                      { id: 'male_deep', name: 'Nam trầm (Charon)' },
                    ]).map(v => <option key={v.id} value={v.id}>{v.name}</option>)}
                  </select>
                </div>
              </div>

              <div className="flex justify-end pt-2">
                <button
                  onClick={handleGenerateScript}
                  disabled={isScripting}
                  className="flex items-center gap-2 px-5 py-2.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-xl text-xs font-bold shadow transition disabled:opacity-50"
                >
                  {isScripting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                  {isScripting ? 'AI đang biên soạn kịch bản...' : `Bước 2: Tạo kịch bản AI (${targetDuration}s)`}
                </button>
              </div>
            </div>
          )}

          {/* ══ BƯỚC 2: KỊCH BẢN AI (3–10 CẢNH CHỈNH SỬA ĐƯỢC) ══ */}
          {step === 2 && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-bold text-slate-800">
                  📝 Kịch bản {scenes.length} phân cảnh • Tổng thời lượng: <span className="text-purple-700 font-mono">{totalSceneDuration.toFixed(1)}s</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={addScene}
                    disabled={scenes.length >= 10}
                    className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg text-xs font-bold flex items-center gap-1 disabled:opacity-40"
                  >
                    <Plus className="w-3.5 h-3.5" /> Thêm cảnh (tối đa 10)
                  </button>
                  <button
                    onClick={() => setStep(3)}
                    className="px-4 py-1.5 bg-purple-600 hover:bg-purple-700 text-white rounded-lg text-xs font-bold"
                  >
                    Tiếp tục Bước 3: Chọn hình từng cảnh →
                  </button>
                </div>
              </div>

              <div className="space-y-3">
                {scenes.map((sc, idx) => (
                  <div key={sc.scene_id || idx} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 space-y-2.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 flex-1 min-w-[200px]">
                        <span className="font-mono text-[11px] font-bold px-2 py-0.5 rounded bg-indigo-600 text-white">Cảnh {idx + 1}</span>
                        <input
                          type="text"
                          value={sc.stage_label || ''}
                          onChange={e => updateScene(idx, 'stage_label', e.target.value)}
                          className="border border-slate-200 bg-white rounded px-2 py-1 font-semibold flex-1"
                        />
                      </div>
                      <div className="flex items-center gap-2">
                        <label className="text-slate-500">Giây:</label>
                        <input
                          type="number"
                          step="0.5"
                          min="1.5"
                          max="15"
                          value={sc.duration_sec}
                          onChange={e => updateScene(idx, 'duration_sec', Number(e.target.value))}
                          className="w-16 border border-slate-200 bg-white rounded px-2 py-1 font-mono"
                        />
                        <select
                          value={sc.camera_motion || 'zoom_in'}
                          onChange={e => updateScene(idx, 'camera_motion', e.target.value)}
                          className="border border-slate-200 bg-white rounded px-2 py-1 text-[11px]"
                        >
                          <option value="zoom_in">Zoom In</option>
                          <option value="zoom_out">Zoom Out</option>
                          <option value="pan_left">Pan Left</option>
                          <option value="pan_right">Pan Right</option>
                          <option value="zoom_pan">Zoom + Pan</option>
                        </select>
                        <select
                          value={sc.transition || 'fade'}
                          onChange={e => updateScene(idx, 'transition', e.target.value)}
                          className="border border-slate-200 bg-white rounded px-2 py-1 text-[11px]"
                        >
                          <option value="fade">Fade</option>
                          <option value="dissolve">Dissolve</option>
                          <option value="wipeleft">Wipe Left</option>
                          <option value="slideleft">Slide Left</option>
                          <option value="none">Hard Cut</option>
                        </select>
                        {scenes.length > 1 && (
                          <button onClick={() => removeScene(idx)} className="text-rose-500 hover:text-rose-700 p-1">
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                      <div>
                        <label className="text-[11px] font-semibold text-slate-600 block mb-0.5">Lời thoại Voice-over (qua Brand Auditor)</label>
                        <textarea
                          rows={2}
                          value={sc.voiceover_text || ''}
                          onChange={e => updateScene(idx, 'voiceover_text', e.target.value)}
                          className="w-full border border-slate-200 bg-white rounded-lg px-2.5 py-1.5"
                        />
                      </div>
                      <div>
                        <label className="text-[11px] font-semibold text-slate-600 block mb-0.5">Phụ đề hiển thị vùng an toàn TikTok/Reels</label>
                        <textarea
                          rows={2}
                          value={sc.subtitle_text || sc.visual_text || ''}
                          onChange={e => updateScene(idx, 'subtitle_text', e.target.value)}
                          className="w-full border border-slate-200 bg-white rounded-lg px-2.5 py-1.5"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="text-[11px] font-semibold text-indigo-700 block mb-0.5">
                        Mô tả hình ảnh độc lập cho AI (Visual Prompt — dùng ở Bước 3)
                      </label>
                      <input
                        type="text"
                        value={sc.visual_prompt || ''}
                        onChange={e => updateScene(idx, 'visual_prompt', e.target.value)}
                        className="w-full border border-indigo-200 bg-white rounded-lg px-2.5 py-1.5 font-mono text-[11px]"
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* ══ BƯỚC 3: HÌNH ẢNH / CLIP THẬT CHO TỪNG CẢNH ══ */}
          {step === 3 && (
            <div className="space-y-4">
              <div className="p-3.5 rounded-xl bg-indigo-50/70 border border-indigo-200 flex flex-wrap items-center justify-between gap-3 text-xs">
                <div>
                  <div className="font-bold text-indigo-900">
                    Nguồn hình thật cho từng phân cảnh ({scenes.length - missingMediaCount}/{scenes.length} cảnh đã có hình/clip)
                  </div>
                  <p className="text-[11px] text-indigo-700 mt-0.5">
                    Hệ thống không dựng video chỉ có chữ trên nền màu. Bấm tạo ảnh AI (Cloudflare FLUX miễn phí), tải ảnh/clip thật hoặc chọn từ Media Library.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    onClick={() => handleGenerateSceneVisuals(null)}
                    disabled={generatingSceneIdx !== null}
                    className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold flex items-center gap-1.5 shadow-sm disabled:opacity-50"
                  >
                    {generatingSceneIdx === 'all' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 text-amber-300" />}
                    {generatingSceneIdx === 'all' ? 'Đang sinh ảnh AI...' : 'Tạo ảnh AI cho tất cả cảnh thiếu'}
                  </button>
                  <button
                    onClick={() => setStep(4)}
                    disabled={missingMediaCount > 0}
                    className="px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white rounded-lg font-bold disabled:opacity-40"
                  >
                    Bước 4: Dựng & Tinh chỉnh →
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
                {scenes.map((sc, idx) => (
                  <div key={sc.scene_id || idx} className={`rounded-xl border p-3 space-y-2.5 text-xs ${sc.media_url ? 'border-emerald-200 bg-white' : 'border-amber-300 bg-amber-50/40'}`}>
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-800">Cảnh {idx + 1} • {sc.stage_label}</span>
                      <span className="font-mono text-[10px] text-slate-500">{sc.duration_sec}s</span>
                    </div>

                    {/* Preview Media */}
                    <div className="aspect-[9/12] rounded-lg bg-slate-900 overflow-hidden relative flex items-center justify-center">
                      {sc.media_url ? (
                        sc.media_type === 'video' ? (
                          <video src={`${MEDIA_BASE}${sc.media_url}`} controls className="w-full h-full object-cover" />
                        ) : (
                          <img src={`${MEDIA_BASE}${sc.media_url}`} alt={`Cảnh ${idx + 1}`} className="w-full h-full object-cover" />
                        )
                      ) : (
                        <div className="text-center p-4 text-amber-300 space-y-1">
                          <AlertTriangle className="w-6 h-6 mx-auto" />
                          <div className="text-[11px] font-bold">Chưa có hình/clip thật</div>
                        </div>
                      )}
                      {sc.visual_provider && (
                        <span className="absolute top-2 left-2 text-[10px] px-1.5 py-0.5 rounded bg-black/70 text-white font-mono">
                          {sc.visual_provider}
                        </span>
                      )}
                    </div>

                    <p className="text-[11px] text-slate-600 line-clamp-2" title={sc.visual_prompt}>{sc.visual_prompt}</p>

                    {/* 4 nút nguồn hình cho cảnh */}
                    <div className="grid grid-cols-2 gap-1.5">
                      <button
                        onClick={() => handleGenerateSceneVisuals(idx)}
                        disabled={generatingSceneIdx !== null}
                        className="py-1.5 px-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-semibold text-[11px] flex items-center justify-center gap-1 disabled:opacity-50"
                      >
                        {generatingSceneIdx === idx ? <Loader2 className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
                        Tạo ảnh AI
                      </button>

                      <label className="cursor-pointer py-1.5 px-2 bg-slate-800 hover:bg-slate-700 text-white rounded-lg font-semibold text-[11px] flex items-center justify-center gap-1">
                        <Upload className="w-3 h-3" />
                        {uploadingSceneIdx === idx ? 'Đang tải...' : 'Upload ảnh/clip'}
                        <input type="file" accept="image/png,image/jpeg,image/webp,video/mp4,video/quicktime,video/webm" onChange={e => handleUploadSceneMedia(e, idx)} className="hidden" />
                      </label>

                      <button
                        onClick={() => setPickerSceneIdx(idx)}
                        className="py-1.5 px-2 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-semibold text-[11px] flex items-center justify-center gap-1"
                      >
                        <ImageIcon className="w-3 h-3" /> Media Library
                      </button>

                      <button
                        onClick={() => handleGenerateAiClip2B(idx)}
                        disabled={generatingSceneIdx !== null}
                        title="Phase 2B: Dùng Video AI Provider (Runway/Veo/Kling) nếu đã cấu hình API key"
                        className="py-1.5 px-2 bg-purple-50 hover:bg-purple-100 text-purple-700 border border-purple-200 rounded-lg font-semibold text-[11px] flex items-center justify-center gap-1 disabled:opacity-50"
                      >
                        <Video className="w-3 h-3" /> Video AI ({aiClipProvider})
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              {/* Media Library Picker Drawer */}
              {pickerSceneIdx !== null && (
                <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4">
                  <div className="bg-white rounded-2xl max-w-3xl w-full max-h-[80vh] flex flex-col overflow-hidden shadow-2xl">
                    <div className="px-5 py-3 border-b flex items-center justify-between">
                      <h3 className="font-bold text-sm">Chọn ảnh từ Media Library cho Cảnh #{pickerSceneIdx + 1}</h3>
                      <button onClick={() => setPickerSceneIdx(null)} className="text-slate-500 hover:text-slate-800 font-bold">✕</button>
                    </div>
                    <div className="p-4 overflow-y-auto grid grid-cols-3 sm:grid-cols-4 gap-3">
                      {mediaLibrary.filter(m => m.file_url && !m.file_url.endsWith('.mp4')).map(m => (
                        <button
                          key={m.id}
                          onClick={() => {
                            setScenes(prev => prev.map((s, i) => (
                              i === pickerSceneIdx ? { ...s, media_url: m.file_url, media_type: 'image', ai_generated: Boolean(m.ai_generated), visual_provider: m.provider } : s
                            )));
                            setPickerSceneIdx(null);
                          }}
                          className="rounded-lg border border-slate-200 hover:border-indigo-500 overflow-hidden bg-slate-50 text-left"
                        >
                          <img src={`${MEDIA_BASE}${m.file_url}`} alt="" className="aspect-square w-full object-cover" />
                          <div className="p-1.5 text-[10px] font-mono truncate text-slate-600">{m.provider} • {m.aspect_ratio}</div>
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* ══ BƯỚC 4: DỰNG TIMELINE, PHỤ ĐỀ AN TOÀN & ÂM THANH ══ */}
          {step === 4 && (
            <div className="space-y-4 text-xs">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {/* Âm thanh & Giọng đọc */}
                <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-3">
                  <div className="font-bold text-slate-800 flex items-center gap-1.5">
                    <Volume2 className="w-4 h-4 text-purple-600" /> Giọng đọc AI & Nhạc nền (BGM)
                  </div>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input type="checkbox" checked={enableTts} onChange={e => setEnableTts(e.target.checked)} />
                    <span>Bật giọng đọc AI tiếng Việt (Gemini TTS → Edge TTS fallback)</span>
                  </label>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="text-[11px] text-slate-500 block mb-1">Tốc độ đọc: {voiceSpeed}x</label>
                      <input type="range" min="0.8" max="1.4" step="0.05" value={voiceSpeed} onChange={e => setVoiceSpeed(Number(e.target.value))} className="w-full" />
                    </div>
                    <div>
                      <label className="text-[11px] text-slate-500 block mb-1">Âm lượng nhạc nền: {Math.round(bgmVolume * 100)}%</label>
                      <input type="range" min="0" max="0.6" step="0.02" value={bgmVolume} onChange={e => setBgmVolume(Number(e.target.value))} className="w-full" />
                    </div>
                  </div>
                  <div className="pt-2 border-t border-slate-200 space-y-2">
                    <label className="flex items-center gap-2 text-[11px] text-slate-600">
                      <input type="checkbox" checked={bgmRightsConfirmed} onChange={e => setBgmRightsConfirmed(e.target.checked)} />
                      Xác nhận nhạc nền tải lên có quyền sử dụng hợp pháp
                    </label>
                    <div className="flex items-center gap-2">
                      <label className="cursor-pointer px-3 py-1.5 bg-white border border-slate-300 hover:bg-slate-100 rounded-lg font-semibold flex items-center gap-1.5">
                        <Music className="w-3.5 h-3.5 text-purple-600" /> Tải nhạc nền (.mp3/.wav)
                        <input type="file" accept="audio/mpeg,audio/wav,audio/mp4,audio/ogg" onChange={handleUploadBgm} className="hidden" />
                      </label>
                      {bgmUrl && <span className="text-emerald-700 font-mono truncate">{bgmUrl.split('/').pop()}</span>}
                    </div>
                  </div>
                </div>

                {/* Phụ đề an toàn, Logo & CTA */}
                <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-3">
                  <div className="font-bold text-slate-800 flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-emerald-600" /> Phụ đề Vùng an toàn TikTok/Reels, Logo & CTA
                  </div>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input type="checkbox" checked={burnSubtitles} onChange={e => setBurnSubtitles(e.target.checked)} />
                    <span>Burn phụ đề tiếng Việt vào video (chừa lề dưới ≥18%, lề phải ≥15% tránh icon che)</span>
                  </label>
                  <div>
                    <label className="text-[11px] text-slate-500 block mb-1">Nút CTA hiển thị ở cảnh cuối (tùy chọn — qua Brand Auditor)</label>
                    <input
                      type="text"
                      value={ctaEndText}
                      onChange={e => setCtaEndText(e.target.value)}
                      placeholder="VD: Khám phá ngay hôm nay!"
                      className="w-full border border-slate-200 bg-white rounded-lg px-3 py-1.5"
                    />
                  </div>
                  <div className="flex items-center gap-2">
                    <label className="cursor-pointer px-3 py-1.5 bg-white border border-slate-300 hover:bg-slate-100 rounded-lg font-semibold flex items-center gap-1.5">
                      <Upload className="w-3.5 h-3.5 text-indigo-600" /> Tải Logo góc trên (PNG)
                      <input type="file" accept="image/png,image/webp" onChange={handleUploadLogo} className="hidden" />
                    </label>
                    {brandLogoUrl && <span className="text-emerald-700 font-mono truncate">{brandLogoUrl.split('/').pop()}</span>}
                  </div>
                </div>
              </div>

              {/* Sắp xếp thứ tự cảnh */}
              <div className="space-y-2">
                <div className="font-bold text-slate-800">Thứ tự phân cảnh trên Timeline ({scenes.length} cảnh · {totalSceneDuration.toFixed(1)}s)</div>
                {scenes.map((sc, idx) => (
                  <div key={sc.scene_id || idx} className="flex items-center gap-3 p-2.5 rounded-xl border border-slate-200 bg-white">
                    <div className="flex flex-col gap-0.5">
                      <button onClick={() => moveScene(idx, -1)} disabled={idx === 0} className="p-0.5 hover:bg-slate-100 rounded disabled:opacity-30"><ArrowUp className="w-3.5 h-3.5" /></button>
                      <button onClick={() => moveScene(idx, 1)} disabled={idx === scenes.length - 1} className="p-0.5 hover:bg-slate-100 rounded disabled:opacity-30"><ArrowDown className="w-3.5 h-3.5" /></button>
                    </div>
                    {sc.media_url && (
                      <img src={`${MEDIA_BASE}${sc.media_url}`} alt="" className="w-10 h-14 object-cover rounded border bg-slate-900 shrink-0" />
                    )}
                    <div className="flex-1 min-w-0">
                      <div className="font-bold text-slate-800">Cảnh {idx + 1}: {sc.stage_label} ({sc.duration_sec}s • {sc.camera_motion} • {sc.transition})</div>
                      <input
                        type="text"
                        value={sc.subtitle_text || sc.visual_text || ''}
                        onChange={e => updateScene(idx, 'subtitle_text', e.target.value)}
                        className="w-full mt-1 border border-slate-200 rounded px-2 py-1 text-[11px]"
                        placeholder="Chỉnh dòng phụ đề cảnh này..."
                      />
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex justify-between pt-2">
                <button onClick={() => setStep(3)} className="px-4 py-2 bg-slate-100 hover:bg-slate-200 rounded-xl font-bold text-slate-700">
                  ← Quay lại Bước 3
                </button>
                <button
                  onClick={() => handleAssembleVideo(null)}
                  disabled={isAssembling}
                  className="px-6 py-2.5 bg-purple-600 hover:bg-purple-700 text-white rounded-xl font-bold flex items-center gap-2 shadow-md transition disabled:opacity-50"
                >
                  {isAssembling ? <Loader2 className="w-4 h-4 animate-spin" /> : <Zap className="w-4 h-4" />}
                  {isAssembling ? 'FFmpeg đang dựng video + Ken Burns + TTS...' : `Dựng Video Hoàn Chỉnh (${aspectRatio})`}
                </button>
              </div>
            </div>
          )}

          {/* ══ BƯỚC 5: PREVIEW, RENDER LẠI RIÊNG 1 CẢNH & EXPORT ══ */}
          {step === 5 && videoResult && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              {/* Video Player */}
              <div className="lg:col-span-5 flex flex-col items-center space-y-3">
                <video
                  key={`${videoResult.video_url}-${videoBust}`}
                  controls
                  playsInline
                  className="w-full max-w-[300px] rounded-2xl border border-slate-300 shadow-lg bg-black"
                  src={`${MEDIA_BASE}${videoResult.video_url}?t=${videoBust}`}
                />
                <div className="flex flex-wrap justify-center gap-2">
                  <a
                    href={`${MEDIA_BASE}${videoResult.video_url}`}
                    download={`${videoResult.project_key || 'aura_video'}.mp4`}
                    className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold flex items-center gap-1.5"
                  >
                    <Download className="w-3.5 h-3.5" /> Tải MP4
                  </a>
                  {videoResult.srt_url && (
                    <a
                      href={`${MEDIA_BASE}${videoResult.srt_url}`}
                      download={`${videoResult.project_key || 'aura_video'}.srt`}
                      className="px-4 py-2 bg-slate-800 hover:bg-slate-900 text-white rounded-lg text-xs font-bold flex items-center gap-1.5"
                    >
                      <FileText className="w-3.5 h-3.5" /> Tải Phụ đề (.SRT)
                    </a>
                  )}
                  {selectedPostId && (
                    <button
                      onClick={handlePublishVideo}
                      disabled={isPublishing}
                      className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
                    >
                      {isPublishing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ExternalLink className="w-3.5 h-3.5" />}
                      Đăng lên Reels / Shorts
                    </button>
                  )}
                </div>
              </div>

              {/* Technical Specs + Single-Scene Re-render */}
              <div className="lg:col-span-7 space-y-4 text-xs">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  {[
                    { k: 'Độ phân giải', v: `${videoResult.resolution} (${videoResult.aspect_ratio})` },
                    { k: 'Thời lượng thực', v: `${videoResult.duration_sec}s` },
                    { k: 'Codec', v: `${videoResult.probe?.video_codec || 'h264'} / ${videoResult.probe?.audio_codec || 'aac'}` },
                    { k: 'Dung lượng', v: `${((videoResult.file_size_bytes || 0) / 1024 / 1024).toFixed(2)} MB` },
                  ].map(item => (
                    <div key={item.k} className="p-2.5 rounded-xl bg-slate-50 border border-slate-200">
                      <div className="text-[10px] text-slate-500">{item.k}</div>
                      <div className="font-bold text-slate-900 mt-0.5">{item.v}</div>
                    </div>
                  ))}
                </div>

                {/* Trạng thái giọng đọc minh bạch (Phase 2A.5) */}
                {videoResult.audio_warning ? (
                  <div className="p-3 rounded-xl bg-amber-50 border border-amber-300 text-amber-800 flex items-start gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-bold">Cảnh báo âm thanh</div>
                      <div>{videoResult.audio_warning}</div>
                    </div>
                  </div>
                ) : (
                  <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                    <span>Âm thanh hoàn chỉnh: <strong>{videoResult.audio_status}</strong></span>
                  </div>
                )}

                {/* Render lại riêng từng cảnh không làm hỏng các cảnh khác */}
                <div className="p-4 rounded-xl border border-slate-200 space-y-2.5">
                  <div className="font-bold text-slate-800 flex items-center gap-1.5">
                    <RefreshCw className="w-3.5 h-3.5 text-purple-600" /> Render lại riêng từng cảnh (giữ nguyên các cảnh còn lại)
                  </div>
                  <div className="space-y-2">
                    {scenes.map((sc, idx) => (
                      <div key={sc.scene_id || idx} className="flex items-center justify-between gap-2 p-2 rounded-lg bg-slate-50 border border-slate-100">
                        <div className="truncate">
                          <span className="font-bold text-indigo-700">Cảnh {idx + 1}:</span> {sc.subtitle_text || sc.stage_label}
                        </div>
                        <button
                          onClick={() => handleAssembleVideo(idx)}
                          disabled={rerenderingIdx !== null || isAssembling}
                          className="shrink-0 px-3 py-1 bg-white hover:bg-purple-50 border border-purple-200 text-purple-700 rounded-md font-bold text-[11px] flex items-center gap-1 disabled:opacity-50"
                        >
                          {rerenderingIdx === idx ? <Loader2 className="w-3 h-3 animate-spin" /> : <RefreshCw className="w-3 h-3" />}
                          Render lại cảnh {idx + 1}
                        </button>
                      </div>
                    ))}
                  </div>
                </div>

                {publishResult && (
                  <div className="p-3 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-800 text-xs font-semibold">
                    Trạng thái đăng: {publishResult.status || (publishResult.success ? 'Đã xử lý' : 'Lỗi')}
                    {publishResult.simulated ? ' (chế độ mô phỏng — chưa cấu hình token mạng xã hội)' : ''}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* ═══════════════════════════════════════════════════════════
          TAB 2 — KIỂM DUYỆT KOC (STT THẬT — KHÔNG CÒN 5 ĐOẠN GÁN CỨNG)
      ═══════════════════════════════════════════════════════════ */}
      {activeTab === 'audit' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-slate-800 flex items-center gap-2 text-sm">
              <Upload className="w-4 h-4 text-orange-600" />
              Kiểm duyệt Tuân thủ Video KOC (Speech-to-Text thật qua Gemini Multimodal)
            </h2>
          </div>

          <div className="border-2 border-dashed border-slate-200 rounded-xl p-6 text-center space-y-2 hover:border-orange-300 transition">
            <Upload className="w-8 h-8 text-slate-400 mx-auto" />
            <p className="text-sm text-slate-600 font-medium">Upload video hoặc audio KOC (.mp4, .mov, .mp3, .wav — tối đa 100MB)</p>
            <p className="text-xs text-slate-400">FFmpeg tách audio → Gemini bóc băng lời thoại thật theo mốc giây → Agent 03 quét vi phạm Luật Quảng cáo</p>
            <input
              type="file"
              accept="video/mp4,video/quicktime,video/webm,audio/mpeg,audio/wav,video/*,audio/*"
              onChange={handleAuditUpload}
              className="hidden"
              id="koc-upload"
            />
            <label
              htmlFor="koc-upload"
              className="inline-block cursor-pointer px-4 py-2 bg-slate-800 text-white rounded-lg text-xs font-bold hover:bg-slate-700 transition"
            >
              Chọn tệp KOC
            </label>
            {kocFile && (
              <p className="text-xs text-emerald-600 font-semibold mt-1">
                ✓ {kocFile.name} ({(kocFile.size / 1024 / 1024).toFixed(2)} MB)
              </p>
            )}
          </div>

          {kocObjectUrl && (
            <video ref={videoRef} controls className="w-full rounded-xl border border-slate-200 max-h-72 object-contain bg-black" src={kocObjectUrl} />
          )}

          <button
            onClick={handleRunAudit}
            disabled={isAuditing || !kocFile}
            className="flex items-center gap-2 px-4 py-2 bg-orange-600 hover:bg-orange-700 text-white rounded-lg text-sm font-bold transition disabled:opacity-50"
          >
            {isAuditing ? <><Loader2 className="w-4 h-4 animate-spin" /> Đang bóc băng & kiểm duyệt...</> : '🔍 Chạy kiểm duyệt tuân thủ'}
          </button>

          {auditError && (
            <div className="flex items-center gap-2 text-rose-700 text-xs bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">
              <AlertTriangle className="w-4 h-4 shrink-0" /> {auditError}
            </div>
          )}

          {auditResult && (
            <div className="space-y-4">
              {auditResult.stt_status === 'unavailable' ? (
                <div className="p-4 rounded-xl bg-amber-50 border border-amber-300 text-amber-900 text-xs space-y-1">
                  <div className="font-bold text-sm flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4 text-amber-600" /> Chưa thể bóc băng giọng nói
                  </div>
                  <p>{auditResult.stt_message || auditResult.summary}</p>
                </div>
              ) : (
                <>
                  <div className={`flex items-center justify-between p-4 rounded-xl border ${
                    auditResult.compliance_score >= 85 ? 'bg-emerald-50 border-emerald-200' :
                    auditResult.compliance_score >= 65 ? 'bg-amber-50 border-amber-200' : 'bg-rose-50 border-rose-200'
                  }`}>
                    <div>
                      <div className="font-black text-3xl text-slate-900">{auditResult.compliance_score}/100</div>
                      <div className="text-xs text-slate-600 mt-0.5">{auditResult.summary}</div>
                    </div>
                    <span className="text-[11px] font-mono px-2.5 py-1 rounded bg-white border border-slate-200 text-slate-700">
                      STT: {auditResult.stt_provider || auditResult.stt_status}
                    </span>
                  </div>

                  {auditResult.timestamp_violations?.length > 0 && (
                    <div className="space-y-2">
                      <h3 className="font-bold text-sm text-slate-800 flex items-center gap-1.5">
                        <Clock className="w-4 h-4 text-orange-600" />
                        Danh sách vi phạm — bấm để tua video tới đúng mốc giây
                      </h3>
                      {auditResult.timestamp_violations.map((v, i) => {
                        const sec = v.start_sec ?? v.timestamp_sec ?? 0;
                        return (
                          <button
                            key={i}
                            onClick={() => seekTo(sec)}
                            className="w-full text-left flex items-start gap-3 px-3 py-2.5 rounded-lg border border-orange-200 bg-orange-50 hover:bg-orange-100 transition"
                          >
                            <span className="shrink-0 font-mono text-xs bg-orange-600 text-white px-2 py-0.5 rounded font-bold mt-0.5">
                              {fmt(sec)}
                            </span>
                            <div className="min-w-0 space-y-0.5">
                              <div className="text-xs font-bold text-orange-900">{v.violation_type}</div>
                              <div className="text-xs text-slate-700">"{v.spoken_text || v.text_segment}"</div>
                              <div className="text-[11px] text-rose-700 font-mono">{v.article_code || v.legal_article}</div>
                              {v.suggested_re_record && (
                                <div className="text-[11px] text-emerald-700">Gợi ý thu lại: {v.suggested_re_record}</div>
                              )}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {auditResult.transcript_segments?.length > 0 && (
                    <details open className="text-xs border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                      <summary className="cursor-pointer font-bold text-slate-700 select-none">
                        📝 Bản bóc băng thật ({auditResult.transcript_segments.length} đoạn)
                      </summary>
                      <div className="mt-2 space-y-1.5 max-h-56 overflow-y-auto">
                        {auditResult.transcript_segments.map((seg, i) => (
                          <div key={i} className="flex gap-2 items-start">
                            <button
                              onClick={() => seekTo(seg.start_sec || 0)}
                              className="shrink-0 font-mono text-indigo-600 hover:underline w-12 text-right font-semibold"
                            >
                              {fmt(seg.start_sec || 0)}
                            </button>
                            <span className="text-slate-700">{seg.text}</span>
                          </div>
                        ))}
                      </div>
                    </details>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
