"""
Dịch vụ Kiểm duyệt Video KOC theo Mốc giây (KOC Video Auditor) — AuraAI v3.1 (Phase 2A.7).

Đã loại bỏ hoàn toàn 5 đoạn văn bản gán cứng ở v3.0:
1. Tách audio WAV 16kHz mono bằng FFmpeg.
2. Bóc băng giọng nói THẬT qua `stt_manager` (Google Gemini Multimodal `gemini-3.6-flash` / `gemini-3.5-transcribe`).
   Nếu thiếu provider hoặc video im lặng -> trả trạng thái trung thực `stt_status: "unavailable" | "no_audio" | "no_speech"`,
   KHÔNG trả về bản bóc băng mẫu giả!
3. Đưa từng phân đoạn lời thoại qua Agent 03 (3 lớp: Regex + Legal KB + LLM Judge) để phát hiện vi phạm pháp lý.
4. Trả về cả trường v3 (`start_sec`, `spoken_text`, `article_code`, `suggested_re_record`) và trường UI
   (`timestamp_sec`, `text_segment`, `legal_article`) để bấm tua video chính xác từng giây.
"""

import os
import json
import subprocess
import logging
from typing import Dict, Any, List, Optional
import imageio_ffmpeg

from database.connection import get_connection, get_db_type
from agents.brand_auditor import BrandComplianceAuditorAgent
from utils.llm_client import LLMClient
from services.video.stt_provider import stt_manager, format_seconds_to_timestamp

logger = logging.getLogger("KOCVideoAuditor")

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

_DEFAULT_MEDIA_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "media")
MEDIA_ROOT = os.path.abspath(os.getenv("MEDIA_DIR") or _DEFAULT_MEDIA_ROOT)
UPLOAD_KOC_DIR = os.path.join(MEDIA_ROOT, "uploaded_koc")
TEMP_DIR = os.path.join(MEDIA_ROOT, "temp")

os.makedirs(UPLOAD_KOC_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)


def get_ffmpeg_binary() -> str:
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def extract_audio_from_video(video_path: str, output_audio_path: str) -> str:
    """Tách audio từ file video KOC bằng FFmpeg."""
    ffmpeg_exe = get_ffmpeg_binary()
    codec = "pcm_s16le" if output_audio_path.lower().endswith(".wav") else "libmp3lame"
    cmd = [
        ffmpeg_exe, "-y",
        "-i", video_path,
        "-vn",
        "-acodec", codec,
        "-ar", "16000",
        "-ac", "1",
        output_audio_path,
    ]
    ff_timeout = int(os.getenv("FFMPEG_TIMEOUT_SEC", "120"))
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=ff_timeout, creationflags=_NO_WINDOW)
    return output_audio_path


def transcribe_video_speech(audio_or_video_path: str, video_filename: str = "") -> Dict[str, Any]:
    """
    Bóc băng giọng nói THẬT từ file video/audio qua `stt_manager`.
    Trả về dict gồm `status` ("ok" | "no_audio" | "no_speech" | "unavailable"), `segments`, `provider`, `reason`.
    KHÔNG BAO GIỜ trả 5 đoạn văn bản gán cứng!
    """
    base_name = os.path.basename(video_filename or audio_or_video_path or "koc")
    wav_tmp = os.path.join(TEMP_DIR, f"koc_stt_{abs(hash((base_name, audio_or_video_path))) % 1000000}.wav")
    return stt_manager.transcribe_media(audio_or_video_path, wav_tmp)


def _load_campaign_brand_rules_from_db(campaign_id: int) -> Dict[str, Any]:
    """Tải bộ brand_rules thật của chiến dịch từ DB (fallback sang bộ quy chuẩn chung nếu DB trống)."""
    default_rules = {
        "rule_name": "Tiêu chuẩn Quảng cáo & KOL/KOC AuraAI",
        "forbidden_words": "số 1, số một, tốt nhất, duy nhất, trị dứt điểm, đặc trị, thần dược, cam kết 100%, đảm bảo 100%, chữa khỏi, vĩnh viễn",
        "mandatory_keywords": "",
        "tone_of_voice": "Khách quan, trung thực, trải nghiệm người dùng thực tế",
    }
    try:
        import database.crud as crud
        conn = get_connection()
        try:
            strat = crud.get_campaign_strategy_by_campaign(conn, campaign_id) if campaign_id else None
            rule_id = None
            if strat and isinstance(strat.get("builder_payload"), dict):
                rule_id = (strat["builder_payload"].get("creative") or {}).get("brand_rule_id")
            if rule_id:
                r = crud.get_brand_rule_by_id(conn, int(rule_id))
                if r:
                    return r
            all_rules = crud.get_all_brand_rules(conn)
            if all_rules:
                return all_rules[0]
        finally:
            conn.close()
    except Exception as exc:
        logger.debug(f"Dùng bộ quy tắc mặc định do chưa đọc được DB: {exc}")
    return default_rules


def _compute_violation_penalty(violation: Dict[str, Any]) -> float:
    """Tính điểm trừ theo mức độ nghiêm trọng của vi phạm (thay cho trừ cứng -18 điểm)."""
    vtype = str(violation.get("violation_type", "")).lower()
    offending = str(violation.get("offending_text", "")).lower()
    combined = f"{vtype} {offending}"
    if any(k in combined for k in ("chữa khỏi", "trị dứt điểm", "đặc trị", "thần dược", "cam kết 100%", "đảm bảo 100%", "tức thì", "xóa nhăn hoàn toàn")):
        return 25.0  # Vi phạm pháp lý y tế/quảng cáo nghiêm trọng
    if any(k in combined for k in ("số 1", "tốt nhất", "duy nhất", "gấp", "tốt hơn", "vĩnh viễn", "phóng đại")):
        return 18.0  # Vi phạm so sánh tuyệt đối / phóng đại
    return 10.0  # Vi phạm nhẹ / nhãn tài trợ / văn phong


def _extract_onscreen_ocr_segments(video_path: str, max_frames: int = 3) -> List[Dict[str, Any]]:
    """Trích xuất tối đa 3 khung hình đại diện và dùng Gemini Vision đọc chữ in trên màn hình video KOC."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key.startswith("your_") or os.getenv("TESTING") == "1":
        return []
    if not video_path or not str(video_path).lower().endswith((".mp4", ".mov", ".webm", ".mkv")):
        return []

    ff = get_ffmpeg_binary()
    ff_timeout = int(os.getenv("FFMPEG_TIMEOUT_SEC", "120"))
    frame_paths: List[tuple] = []
    ocr_segments: List[Dict[str, Any]] = []
    try:
        from services.video.short_video_producer import probe_video_metadata
        meta = probe_video_metadata(video_path)
        dur = float(meta.get("duration_sec") or 0.0)
        if dur < 1.0:
            return []
        stamps = [round(dur * frac, 2) for frac in (0.2, 0.5, 0.8)][:max_frames]
        base_id = abs(hash((video_path, dur))) % 100000
        for idx, ts in enumerate(stamps):
            fp = os.path.join(TEMP_DIR, f"koc_kf_{base_id}_{idx}.png")
            subprocess.run(
                [ff, "-y", "-ss", f"{ts:.2f}", "-i", video_path, "-vframes", "1", fp],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=min(30, ff_timeout), creationflags=_NO_WINDOW,
            )
            if os.path.isfile(fp):
                frame_paths.append((ts, fp))

        if not frame_paths:
            return []

        import google.generativeai as genai
        from PIL import Image
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(os.getenv("LLM_MODEL", "gemini-3.6-flash"))
        for ts, fp in frame_paths:
            try:
                with Image.open(fp) as im:
                    resp = model.generate_content(
                        [
                            "Đọc chính xác chữ chèn trên màn hình video (caption/banner/sticker). Nếu không có chữ quảng cáo rõ ràng, trả đúng chuỗi 'NONE'.",
                            im,
                        ],
                        request_options={"timeout": 15},
                    )
                    txt = (getattr(resp, "text", "") or "").strip()
                    if txt and txt.upper() != "NONE" and len(txt) >= 4:
                        ocr_segments.append({
                            "start_sec": ts,
                            "end_sec": min(dur, round(ts + 2.0, 2)),
                            "timestamp_str": format_seconds_to_timestamp(ts),
                            "text": f"[Chữ trên khung hình] {txt[:300]}",
                            "source": "onscreen_ocr",
                        })
            except Exception:
                continue
    except Exception as exc:
        logger.debug(f"Bỏ qua OCR khung hình KOC: {exc}")
    finally:
        for _, fp in frame_paths:
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except OSError:
                    pass
    return ocr_segments


def audit_koc_video(
    video_path: str,
    campaign_id: int = 1,
    brand_rules: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Toàn trình kiểm duyệt Video KOC bằng STT thật + OCR khung hình (nếu có Gemini Vision):
    Tách audio -> Bóc băng thật theo mốc giây -> Nạp Brand Rules thật từ DB -> Chấm điểm tuân thủ có trọng số -> Lưu DB.
    """
    filename = os.path.basename(video_path)

    # 1. Bóc băng âm thanh THẬT
    stt_res = transcribe_video_speech(video_path, filename)
    stt_status = stt_res.get("status", "unavailable")
    segments: List[Dict[str, Any]] = list(stt_res.get("segments", []))
    stt_reason = stt_res.get("reason")
    stt_provider = stt_res.get("provider")

    # Bổ sung quét chữ trên khung hình (on-screen text OCR) nếu có Gemini API key
    ocr_segments = _extract_onscreen_ocr_segments(video_path)
    if ocr_segments:
        segments.extend(ocr_segments)

    # Nếu chưa thể bóc băng (thiếu GEMINI_API_KEY / lỗi STT) và cũng không có OCR -> báo trung thực
    if stt_status == "unavailable" and not ocr_segments:
        return {
            "success": True,
            "report_id": None,
            "campaign_id": campaign_id,
            "video_filename": filename,
            "stt_status": "unavailable",
            "stt_provider": stt_provider,
            "stt_message": stt_reason or "Chưa thể bóc băng giọng nói (chưa cấu hình STT provider).",
            "compliance_score": 0.0,
            "status": "STT_UNAVAILABLE",
            "total_violations": 0,
            "transcript_segments": [],
            "timestamp_violations": [],
            "summary": stt_reason or "Chưa thể bóc băng giọng nói do thiếu cấu hình GEMINI_API_KEY.",
        }

    # 2. Nếu video có lời thoại / chữ màn hình, nạp Brand Rules thật từ DB và quét qua Agent 03
    llm_client = LLMClient()
    auditor = BrandComplianceAuditorAgent(llm_client)

    if brand_rules is None:
        brand_rules = _load_campaign_brand_rules_from_db(campaign_id)

    timestamp_violations: List[Dict[str, Any]] = []
    total_deductions = 0.0

    for seg in segments:
        post_chunk = {
            "title": f"KOC Segment {seg.get('timestamp_str', '00:00')}",
            "content": seg.get("text", ""),
            "channel": "TikTok/Reels",
        }
        res = auditor.audit_single_post(post_chunk, brand_rules)
        violations = res.get("violations", [])

        for v in violations:
            offending = v.get("offending_text") or v.get("violation_type", "Từ ngữ vi phạm")
            art_code = v.get("article_code", "Luật Quảng cáo 2012")
            fix = v.get("suggested_fix", "Điều chỉnh phát ngôn cho khách quan hơn")
            start_sec = float(seg.get("start_sec", 0.0))
            end_sec = float(seg.get("end_sec", start_sec + 3.0))
            penalty = _compute_violation_penalty(v)
            severity = "critical" if penalty >= 25.0 else ("high" if penalty >= 18.0 else "medium")

            timestamp_violations.append({
                "timestamp": seg.get("timestamp_str") or f"{format_seconds_to_timestamp(start_sec)} - {format_seconds_to_timestamp(end_sec)}",
                "start_sec": start_sec,
                "end_sec": end_sec,
                "spoken_text": seg.get("text", ""),
                "source": seg.get("source", "audio_stt"),
                "severity": severity,
                "penalty": penalty,
                "article_code": art_code,
                "violation_type": v.get("violation_type", "Tuyên bố quá mức"),
                "offending_phrase": offending,
                "suggested_re_record": fix,
                "timestamp_sec": start_sec,
                "text_segment": seg.get("text", ""),
                "legal_article": art_code,
            })
            total_deductions += penalty

    if not segments:
        final_compliance_score = 100.0
        status_label = "NO_SPEECH_DETECTED"
        summary_txt = stt_reason or "Video không phát hiện lời thoại tiếng nói để kiểm duyệt."
    else:
        final_compliance_score = max(10.0, round(100.0 - total_deductions, 1))
        status_label = "APPROVED" if final_compliance_score >= 85.0 else "REVISION_REQUIRED"
        summary_txt = (
            f"Đã bóc băng thật ({len(segments)} phân đoạn qua {stt_provider}). "
            f"Phát hiện {len(timestamp_violations)} lỗi vi phạm theo mốc giây. Điểm tuân thủ: {final_compliance_score}/100."
        )

    # 3. Lưu kết quả vào video_audit_reports trong DB
    conn = get_connection()
    is_pg = get_db_type(conn) == "postgres"
    cursor = conn.cursor()
    report_id = None
    try:
        trans_json = json.dumps(segments, ensure_ascii=False)
        viol_json = json.dumps(timestamp_violations, ensure_ascii=False)

        if is_pg:
            try:
                from psycopg.types.json import Json
                t_val = Json(segments) if Json else trans_json
                v_val = Json(timestamp_violations) if Json else viol_json
            except ImportError:
                t_val = trans_json
                v_val = viol_json

            cursor.execute(
                """INSERT INTO video_audit_reports
                   (campaign_id, video_filename, transcript_json, violations_json, compliance_score)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id""",
                (campaign_id, filename, t_val, v_val, final_compliance_score),
            )
            row = cursor.fetchone()
            report_id = row["id"] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO video_audit_reports
                   (campaign_id, video_filename, transcript_json, violations_json, compliance_score)
                   VALUES (?, ?, ?, ?, ?)""",
                (campaign_id, filename, trans_json, viol_json, final_compliance_score),
            )
            report_id = cursor.lastrowid
        conn.commit()
    except Exception as e_db:
        logger.warning(f"Lỗi lưu video audit report vào DB: {e_db}")
    finally:
        conn.close()

    return {
        "success": True,
        "report_id": report_id,
        "campaign_id": campaign_id,
        "video_filename": filename,
        "stt_status": stt_status,
        "stt_provider": stt_provider,
        "stt_message": stt_reason,
        "compliance_score": final_compliance_score,
        "status": status_label,
        "total_violations": len(timestamp_violations),
        "transcript_segments": segments,
        "timestamp_violations": timestamp_violations,
        "summary": summary_txt,
    }
