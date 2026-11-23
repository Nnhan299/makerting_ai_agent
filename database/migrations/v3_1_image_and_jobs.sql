-- ===================================================================
-- MIGRATION v3.1 (Phase 1): image_generation_jobs & media_assets
-- Tuong thich PostgreSQL 16 va SQLite (xem huong dan ben duoi)
-- Bao toan 100% du lieu cu, co huong dan ROLLBACK
-- ===================================================================

-- -------------------------------------------------------------------
-- PHAN 1: POSTGRESQL 16 UPGRADE (idempotent)
-- -------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS image_generation_jobs (
    id                  BIGSERIAL PRIMARY KEY,
    post_id             BIGINT REFERENCES campaign_posts(id) ON DELETE SET NULL,
    campaign_id         BIGINT REFERENCES campaigns(id) ON DELETE SET NULL,
    owner_id            VARCHAR(100),
    job_type            VARCHAR(50) DEFAULT 'product_composite',
    status              VARCHAR(50) DEFAULT 'queued',
    provider            VARCHAR(100) NOT NULL,
    model               VARCHAR(100),
    prompt_sent         TEXT,
    aspect_ratio        VARCHAR(20) DEFAULT '1:1',
    variants_count      INT DEFAULT 1,
    options_json        TEXT,
    output_urls_json    TEXT,
    cost_estimate       DOUBLE PRECISION DEFAULT 0.0,
    duration_ms         INT DEFAULT 0,
    error_message       TEXT,
    created_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    completed_at        TIMESTAMPTZ,
    cancelled_at        TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS media_assets (
    id                  BIGSERIAL PRIMARY KEY,
    asset_type          VARCHAR(50) NOT NULL,
    file_path           TEXT NOT NULL,
    file_url            TEXT NOT NULL,
    file_size_bytes     BIGINT DEFAULT 0,
    mime_type           VARCHAR(50) DEFAULT 'image/png',
    aspect_ratio        VARCHAR(20) DEFAULT '1:1',
    width               INT DEFAULT 1080,
    height              INT DEFAULT 1080,
    ai_generated        BOOLEAN DEFAULT FALSE,
    ai_disclosure_label BOOLEAN DEFAULT FALSE,
    provider            VARCHAR(100),
    model               VARCHAR(100),
    prompt              TEXT,
    owner_id            VARCHAR(100),
    metadata_json       TEXT,
    campaign_id         BIGINT REFERENCES campaigns(id) ON DELETE SET NULL,
    post_id             BIGINT REFERENCES campaign_posts(id) ON DELETE SET NULL,
    job_id              BIGINT REFERENCES image_generation_jobs(id) ON DELETE SET NULL,
    compliance_status   VARCHAR(50) DEFAULT 'approved',
    created_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- Bo sung cot moi neu bang da ton tai tu phien ban truoc (an toan du lieu)
ALTER TABLE image_generation_jobs ADD COLUMN IF NOT EXISTS owner_id VARCHAR(100);
ALTER TABLE image_generation_jobs ADD COLUMN IF NOT EXISTS duration_ms INT DEFAULT 0;
ALTER TABLE image_generation_jobs ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMPTZ;

ALTER TABLE media_assets ADD COLUMN IF NOT EXISTS owner_id VARCHAR(100);
ALTER TABLE media_assets ADD COLUMN IF NOT EXISTS metadata_json TEXT;
ALTER TABLE media_assets ADD COLUMN IF NOT EXISTS ai_disclosure_label BOOLEAN DEFAULT FALSE;

-- Index phuc vu truy van lich su & han muc ngay
CREATE INDEX IF NOT EXISTS idx_img_jobs_campaign ON image_generation_jobs(campaign_id);
CREATE INDEX IF NOT EXISTS idx_img_jobs_created ON image_generation_jobs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_media_assets_campaign ON media_assets(campaign_id);
CREATE INDEX IF NOT EXISTS idx_media_assets_type ON media_assets(asset_type);

-- -------------------------------------------------------------------
-- PHAN 2: SQLITE EQUIVALENT (chay tu dong qua database/models.py)
-- -------------------------------------------------------------------
-- CREATE TABLE IF NOT EXISTS image_generation_jobs (
--     id INTEGER PRIMARY KEY AUTOINCREMENT,
--     post_id INTEGER REFERENCES campaign_posts(id) ON DELETE SET NULL,
--     campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
--     owner_id TEXT,
--     job_type TEXT DEFAULT 'product_composite',
--     status TEXT DEFAULT 'queued',
--     provider TEXT NOT NULL,
--     model TEXT,
--     prompt_sent TEXT,
--     aspect_ratio TEXT DEFAULT '1:1',
--     variants_count INTEGER DEFAULT 1,
--     options_json TEXT,
--     output_urls_json TEXT,
--     cost_estimate REAL DEFAULT 0.0,
--     duration_ms INTEGER DEFAULT 0,
--     error_message TEXT,
--     created_at TEXT DEFAULT CURRENT_TIMESTAMP,
--     completed_at TEXT,
--     cancelled_at TEXT
-- );
-- CREATE TABLE IF NOT EXISTS media_assets (
--     id INTEGER PRIMARY KEY AUTOINCREMENT,
--     asset_type TEXT NOT NULL,
--     file_path TEXT NOT NULL,
--     file_url TEXT NOT NULL,
--     file_size_bytes INTEGER DEFAULT 0,
--     mime_type TEXT DEFAULT 'image/png',
--     aspect_ratio TEXT DEFAULT '1:1',
--     width INTEGER DEFAULT 1080,
--     height INTEGER DEFAULT 1080,
--     ai_generated INTEGER DEFAULT 0,
--     ai_disclosure_label INTEGER DEFAULT 0,
--     provider TEXT,
--     model TEXT,
--     prompt TEXT,
--     owner_id TEXT,
--     metadata_json TEXT,
--     campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
--     post_id INTEGER REFERENCES campaign_posts(id) ON DELETE SET NULL,
--     job_id INTEGER REFERENCES image_generation_jobs(id) ON DELETE SET NULL,
--     compliance_status TEXT DEFAULT 'approved',
--     created_at TEXT DEFAULT CURRENT_TIMESTAMP
-- );

-- -------------------------------------------------------------------
-- PHAN 3: ROLLBACK GUIDE (Chi chay khi can hoan tac Phase 1)
-- -------------------------------------------------------------------
-- DROP INDEX IF EXISTS idx_media_assets_type;
-- DROP INDEX IF EXISTS idx_media_assets_campaign;
-- DROP INDEX IF EXISTS idx_img_jobs_created;
-- DROP INDEX IF EXISTS idx_img_jobs_campaign;
-- DROP TABLE IF EXISTS media_assets;
-- DROP TABLE IF EXISTS image_generation_jobs;
