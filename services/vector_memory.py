"""
Dịch vụ Quản lý Bộ nhớ Vector (Vector Memory Service) - AuraAI v3.0.
Hỗ trợ:
- Embedding đa phương thức qua Google Gemini Embedding API (chuẩn 768 chiều).
- Tìm kiếm tương đồng ngữ nghĩa (Cosine Distance / Similarity) trên pgvector hoặc Python fallback.
- Quản lý Bộ nhớ thương hiệu (Brand Memory: human_edit, top_performing, golden_example).
- Kho tri thức Luật Quảng cáo & Chính sách nền tảng (Legal RAG Chunks).
"""

import os
import json
import math
import hashlib
import logging
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
import numpy as np

from database.connection import get_connection, get_db_type

load_dotenv()
logger = logging.getLogger("VectorMemoryService")

try:
    import google.generativeai as genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

_API_KEY = os.getenv("GEMINI_API_KEY", "")
_EMBEDDING_MODELS = [
    os.getenv("GEMINI_EMBEDDING_MODEL", "models/gemini-embedding-001"),
    "models/gemini-embedding-001",
    "models/gemini-embedding-2-preview",
    "models/gemini-embedding-2",
    "models/text-embedding-004",
]

_GENAI_CONFIGURED = False


def _ensure_genai():
    global _GENAI_CONFIGURED
    if not _GENAI_CONFIGURED and HAS_GENAI and _API_KEY:
        try:
            genai.configure(api_key=_API_KEY)
            _GENAI_CONFIGURED = True
        except Exception as e:
            logger.warning(f"Không thể cấu hình genai: {e}")


def _fallback_deterministic_embedding(text: str, dim: int = 768) -> List[float]:
    """
    Tạo vector embedding 768 chiều giả lập có tính chất phân tán đồng đều
    khi không có kết nối internet hoặc API key bị giới hạn (dành cho Unit Test).
    """
    clean_text = (text or "").strip().lower()
    vec = [0.0] * dim
    
    # Băm từng từ và gán trọng số
    words = clean_text.split()
    if not words:
        words = ["empty"]
        
    for w in words:
        h = int(hashlib.sha256(w.encode("utf-8")).hexdigest(), 16)
        for i in range(16):
            idx = (h >> (i * 16)) % dim
            val = ((h >> (i * 8)) & 0xFF) / 255.0 - 0.5
            vec[idx] += val

    # Chuẩn hóa L2 norm
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def embed_text(text: str) -> List[float]:
    """
    Sinh vector embedding 768 chiều cho văn bản.
    Ưu tiên Google Gemini Embedding API, tự động fallback nếu lỗi.
    """
    if not text:
        return [0.0] * 768
        
    if os.getenv("TESTING") == "1":
        return _fallback_deterministic_embedding(text, 768)

    _ensure_genai()
    if HAS_GENAI and _API_KEY:
        for model in _EMBEDDING_MODELS:
            try:
                res = genai.embed_content(
                    model=model,
                    content=text[:2000],
                    output_dimensionality=768
                )
                emb = res.get("embedding", [])
                if emb and len(emb) == 768:
                    return emb
                elif emb:
                    # Nếu model trả kích thước khác, cắt hoặc pad về 768
                    if len(emb) > 768:
                        sub = emb[:768]
                        norm = math.sqrt(sum(x * x for x in sub)) or 1.0
                        return [x / norm for x in sub]
                    else:
                        return emb + [0.0] * (768 - len(emb))
            except Exception as e:
                logger.debug(f"Thử embed với {model} thất bại: {e}")
                continue

    return _fallback_deterministic_embedding(text, 768)


def _has_pgvector_column(conn, table_name: str, column_name: str = "embedding") -> bool:
    """Kiểm tra PostgreSQL có cài extension pgvector và cột embedding có kiểu vector hay không (Quyết định 3 Phase 0)."""
    if get_db_type(conn) != "postgres":
        return False
    cur = conn.cursor()
    try:
        cur.execute(
            """SELECT udt_name FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = %s AND column_name = %s""",
            (table_name, column_name),
        )
        row = cur.fetchone()
        if not row:
            return False
        udt = row["udt_name"] if isinstance(row, dict) else row[0]
        return str(udt or "").lower() == "vector"
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return False
    finally:
        cur.close()


def cosine_similarity(v1: List[float], v2: List[float]) -> float:
    """Tính độ tương đồng cosine nhanh bằng NumPy."""
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    a = np.asarray(v1, dtype=np.float32)
    b = np.asarray(v2, dtype=np.float32)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(max(-1.0, min(1.0, float(np.dot(a, b)) / denom)))


def save_brand_memory(
    brand_id: str,
    memory_type: str,
    improved_text: str,
    original_text: str = "",
    channel: str = "",
    feedback_note: str = "",
    performance_score: float = 0.0,
    embedding: Optional[List[float]] = None
) -> int:
    """
    Lưu một mẫu kinh nghiệm (human edit, bài hiệu quả cao, golden sample) vào brand_memory_embeddings.
    """
    if embedding is None:
        text_to_embed = f"{improved_text} {feedback_note}".strip()
        embedding = embed_text(text_to_embed)

    emb_json = json.dumps(embedding)
    conn = get_connection()
    is_pg = get_db_type(conn) == "postgres"
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO brand_memory_embeddings 
                   (brand_id, memory_type, channel, original_text, improved_text, feedback_note, performance_score, embedding)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   RETURNING id""",
                (brand_id, memory_type, channel, original_text, improved_text, feedback_note, performance_score, emb_json)
            )
            row = cursor.fetchone()
            inserted_id = list(row.values())[0] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO brand_memory_embeddings 
                   (brand_id, memory_type, channel, original_text, improved_text, feedback_note, performance_score, embedding)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (brand_id, memory_type, channel, original_text, improved_text, feedback_note, performance_score, emb_json)
            )
            inserted_id = cursor.lastrowid
        conn.commit()
        return inserted_id
    finally:
        conn.close()


def search_brand_memory(
    brand_id: str,
    query: str,
    channel: Optional[str] = None,
    memory_type: Optional[str] = None,
    top_k: int = 5
) -> List[Dict[str, Any]]:
    """
    Truy vấn các bài học kinh nghiệm gần nhất/tương đồng nhất từ brand_memory_embeddings.
    Trả về danh sách dict kèm điểm tương đồng.
    """
    query_emb = embed_text(query)
    conn = get_connection()
    cursor = conn.cursor()
    results = []

    try:
        # Nhánh 1: Native pgvector (<=>) nếu PostgreSQL có extension & cột kiểu vector
        if _has_pgvector_column(conn, "brand_memory_embeddings"):
            vec_literal = "[" + ",".join(f"{float(x):.6f}" for x in query_emb) + "]"
            sql_pgv = (
                "SELECT id, brand_id, memory_type, channel, original_text, improved_text, feedback_note, "
                "performance_score, 1.0 - (embedding <=> %s::vector) AS sim "
                "FROM brand_memory_embeddings WHERE (brand_id = %s OR brand_id = 'default')"
            )
            p_pgv: List[Any] = [vec_literal, brand_id]
            if channel:
                sql_pgv += " AND channel = %s"
                p_pgv.append(channel)
            if memory_type:
                sql_pgv += " AND memory_type = %s"
                p_pgv.append(memory_type)
            sql_pgv += " ORDER BY embedding <=> %s::vector LIMIT %s"
            p_pgv.extend([vec_literal, int(top_k)])
            cursor.execute(sql_pgv, tuple(p_pgv))
            for row in cursor.fetchall():
                if isinstance(row, dict):
                    results.append({
                        "id": row["id"], "brand_id": row["brand_id"], "memory_type": row["memory_type"],
                        "channel": row["channel"], "original_text": row["original_text"],
                        "improved_text": row["improved_text"], "feedback_note": row["feedback_note"],
                        "performance_score": row["performance_score"], "similarity": round(float(row["sim"] or 0.0), 4),
                        "vector_backend": "pgvector",
                    })
                else:
                    results.append({
                        "id": row[0], "brand_id": row[1], "memory_type": row[2],
                        "channel": row[3], "original_text": row[4], "improved_text": row[5],
                        "feedback_note": row[6], "performance_score": row[7], "similarity": round(float(row[8] or 0.0), 4),
                        "vector_backend": "pgvector",
                    })
            return results

        # Nhánh 2: NumPy Cosine Similarity (chạy mượt trên Windows < 5.000 bản ghi)
        query_sql = "SELECT id, brand_id, memory_type, channel, original_text, improved_text, feedback_note, performance_score, embedding FROM brand_memory_embeddings WHERE (brand_id = %s OR brand_id = 'default')" if get_db_type(conn) == "postgres" else "SELECT id, brand_id, memory_type, channel, original_text, improved_text, feedback_note, performance_score, embedding FROM brand_memory_embeddings WHERE (brand_id = ? OR brand_id = 'default')"
        params = [brand_id]

        if channel:
            query_sql += " AND channel = %s" if get_db_type(conn) == "postgres" else " AND channel = ?"
            params.append(channel)

        if memory_type:
            query_sql += " AND memory_type = %s" if get_db_type(conn) == "postgres" else " AND memory_type = ?"
            params.append(memory_type)

        cursor.execute(query_sql, tuple(params))
        rows = cursor.fetchall()

        for row in rows:
            if isinstance(row, dict):
                r_id = row["id"]
                r_brand = row["brand_id"]
                r_type = row["memory_type"]
                r_chan = row["channel"]
                r_orig = row["original_text"]
                r_imp = row["improved_text"]
                r_note = row["feedback_note"]
                r_score = row["performance_score"]
                r_emb_raw = row["embedding"]
            else:
                r_id, r_brand, r_type, r_chan, r_orig, r_imp, r_note, r_score, r_emb_raw = row

            emb_list = []
            if r_emb_raw:
                try:
                    emb_list = json.loads(r_emb_raw) if isinstance(r_emb_raw, str) else list(r_emb_raw)
                except Exception:
                    emb_list = []

            sim = cosine_similarity(query_emb, emb_list) if emb_list else 0.5
            results.append({
                "id": r_id,
                "brand_id": r_brand,
                "memory_type": r_type,
                "channel": r_chan,
                "original_text": r_orig,
                "improved_text": r_imp,
                "feedback_note": r_note,
                "performance_score": r_score,
                "similarity": sim
            })

        # Sắp xếp giảm dần theo similarity
        results.sort(key=lambda x: x["similarity"], reverse=True)
        return results[:top_k]
    finally:
        conn.close()


def save_legal_chunk(
    source_name: str,
    article_code: str,
    category: str,
    content: str,
    embedding: Optional[List[float]] = None
) -> int:
    """Lưu một điều khoản luật / chính sách vào legal_knowledge_chunks."""
    if embedding is None:
        embedding = embed_text(f"{article_code} {category} {content}")

    emb_json = json.dumps(embedding)
    conn = get_connection()
    is_pg = get_db_type(conn) == "postgres"
    cursor = conn.cursor()
    try:
        if is_pg:
            cursor.execute(
                """INSERT INTO legal_knowledge_chunks (source_name, article_code, category, content, embedding)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id""",
                (source_name, article_code, category, content, emb_json)
            )
            row = cursor.fetchone()
            inserted_id = list(row.values())[0] if isinstance(row, dict) else row[0]
        else:
            cursor.execute(
                """INSERT INTO legal_knowledge_chunks (source_name, article_code, category, content, embedding)
                   VALUES (?, ?, ?, ?, ?)""",
                (source_name, article_code, category, content, emb_json)
            )
            inserted_id = cursor.lastrowid
        conn.commit()
        return inserted_id
    finally:
        conn.close()


def search_legal_rules(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """
    Truy xuất các điều khoản Luật Quảng cáo hoặc Chính sách liên quan nhất với nội dung bài viết.
    """
    query_emb = embed_text(query)
    conn = get_connection()
    cursor = conn.cursor()
    results = []

    try:
        if _has_pgvector_column(conn, "legal_knowledge_chunks"):
            vec_literal = "[" + ",".join(f"{float(x):.6f}" for x in query_emb) + "]"
            cursor.execute(
                """SELECT id, source_name, article_code, category, content, 1.0 - (embedding <=> %s::vector) AS sim
                   FROM legal_knowledge_chunks ORDER BY embedding <=> %s::vector LIMIT %s""",
                (vec_literal, vec_literal, int(top_k)),
            )
            for row in cursor.fetchall():
                if isinstance(row, dict):
                    results.append({
                        "id": row["id"], "source_name": row["source_name"], "article_code": row["article_code"],
                        "category": row["category"], "content": row["content"],
                        "similarity": round(float(row["sim"] or 0.0), 4), "vector_backend": "pgvector",
                    })
                else:
                    results.append({
                        "id": row[0], "source_name": row[1], "article_code": row[2],
                        "category": row[3], "content": row[4],
                        "similarity": round(float(row[5] or 0.0), 4), "vector_backend": "pgvector",
                    })
            return results

        cursor.execute("SELECT id, source_name, article_code, category, content, embedding FROM legal_knowledge_chunks")
        rows = cursor.fetchall()

        for row in rows:
            if isinstance(row, dict):
                r_id = row["id"]
                r_src = row["source_name"]
                r_art = row["article_code"]
                r_cat = row["category"]
                r_cnt = row["content"]
                r_emb = row["embedding"]
            else:
                r_id, r_src, r_art, r_cat, r_cnt, r_emb = row

            emb_list = []
            if r_emb:
                try:
                    emb_list = json.loads(r_emb) if isinstance(r_emb, str) else list(r_emb)
                except Exception:
                    emb_list = []

            sim = cosine_similarity(query_emb, emb_list) if emb_list else 0.5
            results.append({
                "id": r_id,
                "source_name": r_src,
                "article_code": r_art,
                "category": r_cat,
                "content": r_cnt,
                "similarity": round(sim, 4)
            })

        results.sort(key=lambda x: x["similarity"], reverse=True)
        return results[:top_k]
    finally:
        conn.close()
