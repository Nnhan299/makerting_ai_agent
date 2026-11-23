-- ===================================================================
-- MIGRATION v3.1 (Phase 2): video_generation_jobs
-- Tuong thich PostgreSQL 16 va SQLite fallback
-- Bao toan 100% du lieu cu, co huong dan ROLLBACK
-- ===================================================================

-- -------------------------------------------------------------------
-- PHAN 1: POSTGRESQL 16 UPGRADE (idempotent)
-- -------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS video_generation_jobs (
    id                  BIGSERIAL PRIMARY KEY,
    campaign_id         BIGINT REFERENCES campaigns(id) ON DELETE SET NULL,
    post_id             BIGINT REFERENCES campaign_posts(id) ON DELETE SET NULL,
    owner_id            VARCHAR(100),
    project_key         VARCHAR(120),
    mode                VARCHAR(50) DEFAULT 'assembly_2a',
    status              VARCHAR(50) DEFAULT 'queued',
    provider            VARCHAR(100) NOT NULL DEFAULT 'ffmpeg_2a',
    model               VARCHAR(100),
    aspect_ratio        VARCHAR(20) DEFAULT '9:16',
    duration_target_sec DOUBLE PRECISION DEFAULT 30.0,
    script_json         TEXT,
    scenes_json         TEXT,
    options_json        TEXT,
    output_video_url    TEXT,
    output_video_path   TEXT,
    output_srt_url      TEXT,
    output_srt_path     TEXT,
    audio_status        VARCHAR(100) DEFAULT 'unknown',
    ai_generated        BOOLEAN DEFAULT FALSE,
    cost_estimate       DOUBLE PRECISION DEFAULT 0.0,
    duration_ms         INT DEFAULT 0,
    error_message       TEXT,
    created_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    completed_at        TIMESTAMPTZ,
    cancelled_at        TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_vid_jobs_campaign ON video_generation_jobs(campaign_id);
CREATE INDEX IF NOT EXISTS idx_vid_jobs_post ON video_generation_jobs(post_id);
CREATE INDEX IF NOT EXISTS idx_vid_jobs_created ON video_generation_jobs(created_at DESC);

-- -------------------------------------------------------------------
-- PHAN 2: SQLITE EQUIVALENT (tu dong chay qua database/models.py)
-- -------------------------------------------------------------------
-- CREATE TABLE IF NOT EXISTS video_generation_jobs (
--     id INTEGER PRIMARY KEY AUTOINCREMENT,
--     campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
--     post_id INTEGER REFERENCES campaign_posts(id) ON DELETE SET NULL,
--     owner_id TEXT,
--     project_key TEXT,
--     mode TEXT DEFAULT 'assembly_2a',
--     status TEXT DEFAULT 'queued',
--     provider TEXT NOT NULL DEFAULT 'ffmpeg_2a',
--     model TEXT,
--     aspect_ratio TEXT DEFAULT '9:16',
--     duration_target_sec REAL DEFAULT 30.0,
--     script_json TEXT,
--     scenes_json TEXT,
--     options_json TEXT,
--     output_video_url TEXT,
--     output_video_path TEXT,
--     output_srt_url TEXT,
--     output_srt_path TEXT,
--     audio_status TEXT DEFAULT 'unknown',
--     ai_generated INTEGER DEFAULT 0,
--     cost_estimate REAL DEFAULT 0.0,
--     duration_ms INTEGER DEFAULT 0,
--     error_message TEXT,
--     created_at TEXT DEFAULT CURRENT_TIMESTAMP,
--     completed_at TEXT,
--     cancelled_at TEXT
-- );

-- -------------------------------------------------------------------
-- PHAN 3: ROLLBACK GUIDE (Chi chay khi can hoan tac Phase 2)
-- -------------------------------------------------------------------
-- DROP INDEX IF EXISTS idx_vid_jobs_created;
-- DROP INDEX IF EXISTS idx_vid_jobs_post;
-- DROP INDEX IF EXISTS idx_vid_jobs_campaign;
-- DROP TABLE IF EXISTS video_generation_jobs;
