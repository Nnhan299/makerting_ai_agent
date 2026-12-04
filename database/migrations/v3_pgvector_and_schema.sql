-- ============================================================
-- AURAAI v3.0 MIGRATION: PGVECTOR & SCHEMA EXPANSION
-- ============================================================

-- 1. Kích hoạt Extension pgvector
DO $$
BEGIN
    CREATE EXTENSION IF NOT EXISTS vector;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'pgvector extension not installed in environment, falling back to JSONB/TEXT vectors.';
END $$;

-- 2. Cập nhật các bảng hiện có
ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS version INT DEFAULT 1;
ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE;
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS product_id BIGINT;

-- 3. Tạo bảng brand_memory_embeddings (Lưu kinh nghiệm sửa bài & bài top performing)
CREATE TABLE IF NOT EXISTS brand_memory_embeddings (
    id BIGSERIAL PRIMARY KEY,
    brand_id VARCHAR(100) DEFAULT 'default',
    memory_type VARCHAR(50) NOT NULL CHECK (memory_type IN ('human_edit', 'top_performing', 'golden_example')),
    channel VARCHAR(50),
    original_text TEXT,
    improved_text TEXT NOT NULL,
    feedback_note TEXT,
    performance_score DOUBLE PRECISION DEFAULT 0.0,
    embedding TEXT, -- Hỗ trợ fallback TEXT/JSONB hoặc VECTOR(768)
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- Thử nâng cấp cột embedding sang VECTOR(768) nếu extension vector đã bật
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
        ALTER TABLE brand_memory_embeddings ALTER COLUMN embedding TYPE VECTOR(768) USING embedding::VECTOR(768);
    END IF;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'Keeping embedding as TEXT';
END $$;

-- 4. Tạo bảng legal_knowledge_chunks (Kho tri thức Luật Quảng cáo VN & Policy Meta/TikTok)
CREATE TABLE IF NOT EXISTS legal_knowledge_chunks (
    id BIGSERIAL PRIMARY KEY,
    source_name VARCHAR(255) NOT NULL,
    article_code VARCHAR(100) NOT NULL,
    category VARCHAR(100) NOT NULL,
    content TEXT NOT NULL,
    embedding TEXT
);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
        ALTER TABLE legal_knowledge_chunks ALTER COLUMN embedding TYPE VECTOR(768) USING embedding::VECTOR(768);
    END IF;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'Keeping embedding as TEXT';
END $$;

-- 5. Tạo bảng published_posts_metrics (Theo dõi bài đăng và chỉ số tương tác thật)
CREATE TABLE IF NOT EXISTS published_posts_metrics (
    id BIGSERIAL PRIMARY KEY,
    post_id BIGINT REFERENCES campaign_posts(id) ON DELETE CASCADE,
    platform VARCHAR(50) NOT NULL CHECK (platform IN ('facebook_page', 'facebook_reels', 'youtube_shorts', 'wordpress', 'webhook', 'aura_web', 'instagram', 'tiktok', 'website')),
    external_post_id VARCHAR(255),
    post_url TEXT,
    status VARCHAR(50) DEFAULT 'Published',
    likes INT DEFAULT 0,
    comments INT DEFAULT 0,
    shares INT DEFAULT 0,
    views INT DEFAULT 0,
    performance_tier VARCHAR(20) DEFAULT 'medium' CHECK (performance_tier IN ('high', 'medium', 'low')),
    published_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    last_synced_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 6. Tạo bảng video_audit_reports (Báo cáo bóc băng và kiểm duyệt video KOC theo mốc giây)
CREATE TABLE IF NOT EXISTS video_audit_reports (
    id BIGSERIAL PRIMARY KEY,
    campaign_id BIGINT REFERENCES campaigns(id) ON DELETE CASCADE,
    video_filename VARCHAR(255) NOT NULL,
    transcript_json JSONB NOT NULL,
    violations_json JSONB NOT NULL,
    compliance_score DOUBLE PRECISION CHECK (compliance_score >= 0 AND compliance_score <= 100),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 7. Tạo bảng campaign_partners (Quan hệ N-N đối tác / KOL / KOC với chiến dịch)
CREATE TABLE IF NOT EXISTS campaign_partners (
    id BIGSERIAL PRIMARY KEY,
    campaign_id BIGINT REFERENCES campaigns(id) ON DELETE CASCADE,
    partner_id BIGINT,
    deliverable_type VARCHAR(100) DEFAULT 'Video Review',
    fee DOUBLE PRECISION DEFAULT 0.0,
    status VARCHAR(50) DEFAULT 'Invited'
);
