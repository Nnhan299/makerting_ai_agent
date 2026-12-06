"""
Module định nghĩa schema các bảng trong cơ sở dữ liệu hỗ trợ cả PostgreSQL & SQLite.
Bao gồm các bảng cốt lõi v2.4 và 5 bảng mở rộng v3.0:
1. campaigns
2. campaign_posts
3. brand_rules
4. audit_logs
5. users
6. brand_memory_embeddings (v3.0 pgvector / closed-loop memory)
7. legal_knowledge_chunks (v3.0 legal RAG)
8. published_posts_metrics (v3.0 social tracking)
9. video_audit_reports (v3.0 KOC video audit)
10. campaign_partners (v3.0 N-N KOL/KOC relations)
"""

from database.connection import get_connection, get_db_type


# ============================================================
# === SCHEMA CHO POSTGRESQL ===
# ============================================================
PG_CAMPAIGNS_TABLE = """
CREATE TABLE IF NOT EXISTS campaigns (
    id              BIGSERIAL PRIMARY KEY,
    name            VARCHAR(255) NOT NULL,
    product_name    VARCHAR(255) NOT NULL,
    product_id      BIGINT,
    target_audience TEXT,
    budget          VARCHAR(50),
    channels        VARCHAR(255),
    start_date      DATE NOT NULL,
    end_date        DATE NOT NULL CHECK (end_date >= start_date),
    status          VARCHAR(20) DEFAULT 'Draft' 
                    CHECK (status IN ('Draft', 'In-Progress', 'Approved', 'Completed')),
    created_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ
);
"""

PG_CAMPAIGN_POSTS_TABLE = """
CREATE TABLE IF NOT EXISTS campaign_posts (
    id              BIGSERIAL PRIMARY KEY,
    campaign_id     BIGINT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    stage           VARCHAR(20) NOT NULL 
                    CHECK (stage IN ('Teaser', 'Launch', 'CTA')),
    channel         VARCHAR(50) NOT NULL,
    title           VARCHAR(500),
    content         TEXT NOT NULL,
    scheduled_date  DATE,
    status          VARCHAR(20) DEFAULT 'Pending' 
                    CHECK (status IN ('Pending', 'Approved', 'Rejected', 'Published')),
    version         INT DEFAULT 1,
    is_deleted      BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_BRAND_RULES_TABLE = """
CREATE TABLE IF NOT EXISTS brand_rules (
    id                  BIGSERIAL PRIMARY KEY,
    rule_name           VARCHAR(255) NOT NULL,
    forbidden_words     TEXT,
    mandatory_keywords  TEXT,
    tone_of_voice       VARCHAR(100),
    created_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_USERS_TABLE = """
CREATE TABLE IF NOT EXISTS users (
    id            BIGSERIAL PRIMARY KEY,
    username      VARCHAR(50) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name     VARCHAR(100) NOT NULL,
    email         VARCHAR(100),
    role          VARCHAR(30) NOT NULL DEFAULT 'Content Creator'
                  CHECK (role IN ('Admin', 'Marketing Lead', 'Content Creator')),
    is_active     BOOLEAN DEFAULT TRUE,
    last_login    TIMESTAMPTZ,
    created_at    TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_AUDIT_LOGS_TABLE = """
CREATE TABLE IF NOT EXISTS audit_logs (
    id                  BIGSERIAL PRIMARY KEY,
    post_id             BIGINT REFERENCES campaign_posts(id) ON DELETE CASCADE,
    rule_id             BIGINT REFERENCES brand_rules(id) ON DELETE SET NULL,
    compliance_score    DOUBLE PRECISION CHECK (compliance_score >= 0 AND compliance_score <= 100),
    quality_score       DOUBLE PRECISION DEFAULT 85.0 CHECK (quality_score >= 0 AND quality_score <= 100),
    violations_json     JSONB NOT NULL,
    suggestions         TEXT,
    iteration_round     INT DEFAULT 1,
    audited_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_BRAND_MEMORY_TABLE = """
CREATE TABLE IF NOT EXISTS brand_memory_embeddings (
    id                  BIGSERIAL PRIMARY KEY,
    brand_id            VARCHAR(100) DEFAULT 'default',
    memory_type         VARCHAR(50) NOT NULL CHECK (memory_type IN ('human_edit', 'top_performing', 'golden_example')),
    channel             VARCHAR(50),
    original_text       TEXT,
    improved_text       TEXT NOT NULL,
    feedback_note       TEXT,
    performance_score   DOUBLE PRECISION DEFAULT 0.0,
    embedding           TEXT,
    created_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_LEGAL_KNOWLEDGE_TABLE = """
CREATE TABLE IF NOT EXISTS legal_knowledge_chunks (
    id                  BIGSERIAL PRIMARY KEY,
    source_name         VARCHAR(255) NOT NULL,
    article_code        VARCHAR(100) NOT NULL,
    category            VARCHAR(100) NOT NULL,
    content             TEXT NOT NULL,
    embedding           TEXT
);
"""

PG_PUBLISHED_METRICS_TABLE = """
CREATE TABLE IF NOT EXISTS published_posts_metrics (
    id                  BIGSERIAL PRIMARY KEY,
    post_id             BIGINT REFERENCES campaign_posts(id) ON DELETE CASCADE,
    platform            VARCHAR(50) NOT NULL CHECK (platform IN ('facebook_page', 'facebook_reels', 'youtube_shorts', 'wordpress', 'webhook', 'aura_web', 'instagram', 'tiktok', 'website')),
    external_post_id    VARCHAR(255),
    post_url            TEXT,
    status              VARCHAR(50) DEFAULT 'Published',
    likes               INT DEFAULT 0,
    comments            INT DEFAULT 0,
    shares              INT DEFAULT 0,
    views               INT DEFAULT 0,
    performance_tier    VARCHAR(20) DEFAULT 'medium' CHECK (performance_tier IN ('high', 'medium', 'low')),
    mode                VARCHAR(30) DEFAULT 'simulated',
    data_source         VARCHAR(50) DEFAULT 'scheduler_sync',
    published_at        TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    last_synced_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_PERFORMANCE_METRICS_TABLE = """
CREATE TABLE IF NOT EXISTS performance_metrics (
    id                  BIGSERIAL PRIMARY KEY,
    campaign_id         BIGINT REFERENCES campaigns(id) ON DELETE SET NULL,
    post_id             BIGINT REFERENCES campaign_posts(id) ON DELETE SET NULL,
    channel             TEXT NOT NULL,
    metric_date         DATE NOT NULL,
    traffic_type        TEXT NOT NULL DEFAULT 'organic',
    views               INT DEFAULT 0,
    impressions         INT DEFAULT 0,
    reach               INT DEFAULT 0,
    engagements         INT DEFAULT 0,
    clicks              INT DEFAULT 0,
    leads               INT DEFAULT 0,
    orders              INT DEFAULT 0,
    conversions         INT DEFAULT 0,
    gmv                 NUMERIC(16,2) DEFAULT 0,
    revenue             NUMERIC(16,2) DEFAULT 0,
    spend               NUMERIC(16,2) DEFAULT 0,
    content_type        VARCHAR(80),
    brand_name          VARCHAR(150),
    product_name        VARCHAR(255),
    data_source         VARCHAR(50) DEFAULT 'manual_input',
    mode                VARCHAR(30) DEFAULT 'manual',
    import_batch_id     VARCHAR(100),
    created_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_PARTNERS_TABLE = """
CREATE TABLE IF NOT EXISTS partners (
    id                  BIGSERIAL PRIMARY KEY,
    partner_type        TEXT NOT NULL,
    name                TEXT NOT NULL,
    platform            TEXT,
    follower_count      INT DEFAULT 0,
    contact_email       TEXT,
    fee_per_post        NUMERIC(16,2),
    created_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_VIDEO_AUDIT_TABLE = """
CREATE TABLE IF NOT EXISTS video_audit_reports (
    id                  BIGSERIAL PRIMARY KEY,
    campaign_id         BIGINT REFERENCES campaigns(id) ON DELETE CASCADE,
    video_filename      VARCHAR(255) NOT NULL,
    transcript_json     JSONB NOT NULL,
    violations_json     JSONB NOT NULL,
    compliance_score    DOUBLE PRECISION CHECK (compliance_score >= 0 AND compliance_score <= 100),
    created_at          TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
"""

PG_CAMPAIGN_PARTNERS_TABLE = """
CREATE TABLE IF NOT EXISTS campaign_partners (
    id                  BIGSERIAL PRIMARY KEY,
    campaign_id         BIGINT REFERENCES campaigns(id) ON DELETE CASCADE,
    partner_id          BIGINT,
    deliverable_type    VARCHAR(100) DEFAULT 'Video Review',
    fee                 DOUBLE PRECISION DEFAULT 0.0,
    status              VARCHAR(50) DEFAULT 'Invited'
);
"""

PG_IMAGE_JOBS_TABLE = """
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
"""

PG_MEDIA_ASSETS_TABLE = """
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
"""

PG_VIDEO_JOBS_TABLE = """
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
"""


# ============================================================
# === SCHEMA CHO SQLITE ===
# ============================================================
SQLITE_CAMPAIGNS_TABLE = """
CREATE TABLE IF NOT EXISTS campaigns (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    product_name    TEXT NOT NULL,
    product_id      INTEGER,
    target_audience TEXT,
    budget          TEXT,
    channels        TEXT,
    start_date      TEXT NOT NULL,
    end_date        TEXT NOT NULL,
    status          TEXT DEFAULT 'Draft'
                    CHECK (status IN ('Draft', 'In-Progress', 'Approved', 'Completed')),
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at      TEXT
);
"""

SQLITE_CAMPAIGN_POSTS_TABLE = """
CREATE TABLE IF NOT EXISTS campaign_posts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id     INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    stage           TEXT NOT NULL
                    CHECK (stage IN ('Teaser', 'Launch', 'CTA')),
    channel         TEXT NOT NULL,
    title           TEXT,
    content         TEXT NOT NULL,
    scheduled_date  TEXT,
    status          TEXT DEFAULT 'Pending'
                    CHECK (status IN ('Pending', 'Approved', 'Rejected', 'Published')),
    version         INTEGER DEFAULT 1,
    is_deleted      INTEGER DEFAULT 0,
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_BRAND_RULES_TABLE = """
CREATE TABLE IF NOT EXISTS brand_rules (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_name           TEXT NOT NULL,
    forbidden_words     TEXT,
    mandatory_keywords  TEXT,
    tone_of_voice       TEXT,
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_USERS_TABLE = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    email         TEXT,
    role          TEXT NOT NULL DEFAULT 'Content Creator'
                  CHECK (role IN ('Admin', 'Marketing Lead', 'Content Creator')),
    is_active     INTEGER DEFAULT 1,
    created_at    TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_AUDIT_LOGS_TABLE = """
CREATE TABLE IF NOT EXISTS audit_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id             INTEGER REFERENCES campaign_posts(id) ON DELETE CASCADE,
    rule_id             INTEGER REFERENCES brand_rules(id) ON DELETE SET NULL,
    compliance_score    REAL CHECK (compliance_score >= 0 AND compliance_score <= 100),
    quality_score       REAL DEFAULT 85.0,
    violations_json     TEXT NOT NULL,
    suggestions         TEXT,
    iteration_round     INTEGER DEFAULT 1,
    audited_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_BRAND_MEMORY_TABLE = """
CREATE TABLE IF NOT EXISTS brand_memory_embeddings (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    brand_id            TEXT DEFAULT 'default',
    memory_type         TEXT NOT NULL CHECK (memory_type IN ('human_edit', 'top_performing', 'golden_example')),
    channel             TEXT,
    original_text       TEXT,
    improved_text       TEXT NOT NULL,
    feedback_note       TEXT,
    performance_score   REAL DEFAULT 0.0,
    embedding           TEXT,
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_LEGAL_KNOWLEDGE_TABLE = """
CREATE TABLE IF NOT EXISTS legal_knowledge_chunks (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name         TEXT NOT NULL,
    article_code        TEXT NOT NULL,
    category            TEXT NOT NULL,
    content             TEXT NOT NULL,
    embedding           TEXT
);
"""

SQLITE_PUBLISHED_METRICS_TABLE = """
CREATE TABLE IF NOT EXISTS published_posts_metrics (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id             INTEGER REFERENCES campaign_posts(id) ON DELETE CASCADE,
    platform            TEXT NOT NULL CHECK (platform IN ('facebook_page', 'facebook_reels', 'youtube_shorts', 'wordpress', 'webhook', 'aura_web', 'instagram', 'tiktok', 'website')),
    external_post_id    TEXT,
    post_url            TEXT,
    status              TEXT DEFAULT 'Published',
    likes               INTEGER DEFAULT 0,
    comments            INTEGER DEFAULT 0,
    shares              INTEGER DEFAULT 0,
    views               INTEGER DEFAULT 0,
    performance_tier    TEXT DEFAULT 'medium' CHECK (performance_tier IN ('high', 'medium', 'low')),
    mode                TEXT DEFAULT 'simulated',
    data_source         TEXT DEFAULT 'scheduler_sync',
    published_at        TEXT DEFAULT CURRENT_TIMESTAMP,
    last_synced_at      TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_PERFORMANCE_METRICS_TABLE = """
CREATE TABLE IF NOT EXISTS performance_metrics (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id         INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    post_id             INTEGER REFERENCES campaign_posts(id) ON DELETE SET NULL,
    channel             TEXT NOT NULL,
    metric_date         TEXT NOT NULL,
    traffic_type        TEXT NOT NULL DEFAULT 'organic',
    views               INTEGER DEFAULT 0,
    impressions         INTEGER DEFAULT 0,
    reach               INTEGER DEFAULT 0,
    engagements         INTEGER DEFAULT 0,
    clicks              INTEGER DEFAULT 0,
    leads               INTEGER DEFAULT 0,
    orders              INTEGER DEFAULT 0,
    conversions         INTEGER DEFAULT 0,
    gmv                 REAL DEFAULT 0,
    revenue             REAL DEFAULT 0,
    spend               REAL DEFAULT 0,
    content_type        TEXT,
    brand_name          TEXT,
    product_name        TEXT,
    data_source         TEXT DEFAULT 'manual_input',
    mode                TEXT DEFAULT 'manual',
    import_batch_id     TEXT,
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_PARTNERS_TABLE = """
CREATE TABLE IF NOT EXISTS partners (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    partner_type        TEXT NOT NULL,
    name                TEXT NOT NULL,
    platform            TEXT,
    follower_count      INTEGER DEFAULT 0,
    contact_email       TEXT,
    fee_per_post        REAL,
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_VIDEO_AUDIT_TABLE = """
CREATE TABLE IF NOT EXISTS video_audit_reports (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id         INTEGER REFERENCES campaigns(id) ON DELETE CASCADE,
    video_filename      TEXT NOT NULL,
    transcript_json     TEXT NOT NULL,
    violations_json     TEXT NOT NULL,
    compliance_score    REAL CHECK (compliance_score >= 0 AND compliance_score <= 100),
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_CAMPAIGN_PARTNERS_TABLE = """
CREATE TABLE IF NOT EXISTS campaign_partners (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id         INTEGER REFERENCES campaigns(id) ON DELETE CASCADE,
    partner_id          INTEGER,
    deliverable_type    TEXT DEFAULT 'Video Review',
    fee                 REAL DEFAULT 0.0,
    status              TEXT DEFAULT 'Invited'
);
"""

SQLITE_IMAGE_JOBS_TABLE = """
CREATE TABLE IF NOT EXISTS image_generation_jobs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id             INTEGER REFERENCES campaign_posts(id) ON DELETE SET NULL,
    campaign_id         INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    owner_id            TEXT,
    job_type            TEXT DEFAULT 'product_composite',
    status              TEXT DEFAULT 'queued',
    provider            TEXT NOT NULL,
    model               TEXT,
    prompt_sent         TEXT,
    aspect_ratio        TEXT DEFAULT '1:1',
    variants_count      INTEGER DEFAULT 1,
    options_json        TEXT,
    output_urls_json    TEXT,
    cost_estimate       REAL DEFAULT 0.0,
    duration_ms         INTEGER DEFAULT 0,
    error_message       TEXT,
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP,
    completed_at        TEXT,
    cancelled_at        TEXT
);
"""

SQLITE_MEDIA_ASSETS_TABLE = """
CREATE TABLE IF NOT EXISTS media_assets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_type          TEXT NOT NULL,
    file_path           TEXT NOT NULL,
    file_url            TEXT NOT NULL,
    file_size_bytes     INTEGER DEFAULT 0,
    mime_type           TEXT DEFAULT 'image/png',
    aspect_ratio        TEXT DEFAULT '1:1',
    width               INTEGER DEFAULT 1080,
    height              INTEGER DEFAULT 1080,
    ai_generated        INTEGER DEFAULT 0,
    ai_disclosure_label INTEGER DEFAULT 0,
    provider            TEXT,
    model               TEXT,
    prompt              TEXT,
    owner_id            TEXT,
    metadata_json       TEXT,
    campaign_id         INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    post_id             INTEGER REFERENCES campaign_posts(id) ON DELETE SET NULL,
    job_id              INTEGER REFERENCES image_generation_jobs(id) ON DELETE SET NULL,
    compliance_status   TEXT DEFAULT 'approved',
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_VIDEO_JOBS_TABLE = """
CREATE TABLE IF NOT EXISTS video_generation_jobs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id         INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    post_id             INTEGER REFERENCES campaign_posts(id) ON DELETE SET NULL,
    owner_id            TEXT,
    project_key         TEXT,
    mode                TEXT DEFAULT 'assembly_2a',
    status              TEXT DEFAULT 'queued',
    provider            TEXT NOT NULL DEFAULT 'ffmpeg_2a',
    model               TEXT,
    aspect_ratio        TEXT DEFAULT '9:16',
    duration_target_sec REAL DEFAULT 30.0,
    script_json         TEXT,
    scenes_json         TEXT,
    options_json        TEXT,
    output_video_url    TEXT,
    output_video_path   TEXT,
    output_srt_url      TEXT,
    output_srt_path     TEXT,
    audio_status        TEXT DEFAULT 'unknown',
    ai_generated        INTEGER DEFAULT 0,
    cost_estimate       REAL DEFAULT 0.0,
    duration_ms         INTEGER DEFAULT 0,
    error_message       TEXT,
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP,
    completed_at        TEXT,
    cancelled_at        TEXT
);
"""

PG_MARKET_REPORTS_TABLE = """
CREATE TABLE IF NOT EXISTS market_research_reports (
    id SERIAL PRIMARY KEY,
    campaign_id INT REFERENCES campaigns(id) ON DELETE SET NULL,
    owner_id VARCHAR(100),
    status VARCHAR(30) DEFAULT 'draft',
    title VARCHAR(255) NOT NULL,
    business_name VARCHAR(255),
    industry VARCHAR(100),
    product_name VARCHAR(255),
    input_payload_json TEXT NOT NULL,
    report_json TEXT,
    sources_json TEXT,
    missing_data_json TEXT,
    web_search_used BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_MARKET_REPORTS_TABLE = """
CREATE TABLE IF NOT EXISTS market_research_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER,
    owner_id TEXT,
    status TEXT DEFAULT 'draft',
    title TEXT NOT NULL,
    business_name TEXT,
    industry TEXT,
    product_name TEXT,
    input_payload_json TEXT NOT NULL,
    report_json TEXT,
    sources_json TEXT,
    missing_data_json TEXT,
    web_search_used INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

PG_CAMPAIGN_STRATEGIES_TABLE = """
CREATE TABLE IF NOT EXISTS campaign_strategies (
    id SERIAL PRIMARY KEY,
    campaign_id INT REFERENCES campaigns(id) ON DELETE CASCADE,
    market_report_id INT REFERENCES market_research_reports(id) ON DELETE SET NULL,
    owner_id VARCHAR(100),
    status VARCHAR(30) DEFAULT 'draft',
    builder_payload_json TEXT NOT NULL,
    ai_plan_json TEXT,
    confirmed_plan_json TEXT,
    confirmed_by VARCHAR(100),
    confirmed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_CAMPAIGN_STRATEGIES_TABLE = """
CREATE TABLE IF NOT EXISTS campaign_strategies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER,
    market_report_id INTEGER,
    owner_id TEXT,
    status TEXT DEFAULT 'draft',
    builder_payload_json TEXT NOT NULL,
ai_plan_json TEXT,
    confirmed_plan_json TEXT,
    confirmed_by TEXT,
    confirmed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

PG_OBJECTIVES_TABLE = """
CREATE TABLE IF NOT EXISTS objectives (
    id              BIGSERIAL PRIMARY KEY,
    campaign_id     BIGINT REFERENCES campaigns(id) ON DELETE CASCADE,
    objective_type  TEXT NOT NULL,
    metric          TEXT NOT NULL,
    target_value    NUMERIC(18,4) NOT NULL,
    unit            TEXT,
    deadline        DATE NOT NULL,
    baseline_value  NUMERIC(18,4),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

PG_BUDGET_LINES_TABLE = """
CREATE TABLE IF NOT EXISTS budget_lines (
    id              BIGSERIAL PRIMARY KEY,
    campaign_id     BIGINT REFERENCES campaigns(id) ON DELETE CASCADE,
    category        TEXT NOT NULL,
    channel         TEXT,
    planned_amount  NUMERIC(16,2) NOT NULL DEFAULT 0,
    actual_amount   NUMERIC(16,2) NOT NULL DEFAULT 0,
    note            TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

PG_PRODUCTS_TABLE = """
CREATE TABLE IF NOT EXISTS products (
    id                  BIGSERIAL PRIMARY KEY,
    name                TEXT NOT NULL,
    code                TEXT UNIQUE,
    key_ingredients     TEXT,
    skin_types          TEXT[] DEFAULT '{}',
    notification_number TEXT,
    price               NUMERIC(14,2),
    status              TEXT NOT NULL DEFAULT 'active',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

PG_PRODUCT_CLAIMS_TABLE = """
CREATE TABLE IF NOT EXISTS product_claims (
    id          BIGSERIAL PRIMARY KEY,
    product_id  BIGINT REFERENCES products(id) ON DELETE CASCADE,
    claim_text  TEXT NOT NULL,
    claim_type  TEXT NOT NULL DEFAULT 'benefit',
    status      TEXT NOT NULL DEFAULT 'draft',
    valid_until DATE,
    approved_by TEXT,
    approved_at TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

PG_COMPLIANCE_CHECKS_TABLE = """
CREATE TABLE IF NOT EXISTS compliance_checks (
    id              BIGSERIAL PRIMARY KEY,
    post_id         BIGINT REFERENCES campaign_posts(id) ON DELETE CASCADE,
    score           INT NOT NULL DEFAULT 100,
    risk_level      TEXT NOT NULL DEFAULT 'low',
    findings        JSONB NOT NULL DEFAULT '[]',
    engine_version  TEXT NOT NULL DEFAULT '1.0',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

PG_AI_JOBS_TABLE = """
CREATE TABLE IF NOT EXISTS ai_jobs (
    id              BIGSERIAL PRIMARY KEY,
    agent           TEXT NOT NULL,
    campaign_id     BIGINT REFERENCES campaigns(id),
    post_id         BIGINT REFERENCES campaign_posts(id),
    input           JSONB NOT NULL DEFAULT '{}',
    output          JSONB,
    status          TEXT NOT NULL DEFAULT 'queued',
    error           TEXT,
    model           TEXT,
    input_tokens    INT DEFAULT 0,
    output_tokens   INT DEFAULT 0,
    cost_usd        NUMERIC(10,4) DEFAULT 0,
    queued_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    requested_by    TEXT
);
"""

SQLITE_OBJECTIVES_TABLE = """
CREATE TABLE IF NOT EXISTS objectives (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id     INTEGER REFERENCES campaigns(id) ON DELETE CASCADE,
    objective_type  TEXT NOT NULL,
    metric          TEXT NOT NULL,
    target_value    REAL NOT NULL,
    unit            TEXT,
    deadline        TEXT NOT NULL,
    baseline_value  REAL,
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_BUDGET_LINES_TABLE = """
CREATE TABLE IF NOT EXISTS budget_lines (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id     INTEGER REFERENCES campaigns(id) ON DELETE CASCADE,
    category        TEXT NOT NULL,
    channel         TEXT,
    planned_amount  REAL NOT NULL DEFAULT 0,
    actual_amount   REAL NOT NULL DEFAULT 0,
    note            TEXT,
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_PRODUCTS_TABLE = """
CREATE TABLE IF NOT EXISTS products (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT NOT NULL,
    code                TEXT UNIQUE,
    key_ingredients     TEXT,
    skin_types          TEXT DEFAULT '[]',
    notification_number TEXT,
    price               REAL,
    status              TEXT NOT NULL DEFAULT 'active',
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_PRODUCT_CLAIMS_TABLE = """
CREATE TABLE IF NOT EXISTS product_claims (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id  INTEGER REFERENCES products(id) ON DELETE CASCADE,
    claim_text  TEXT NOT NULL,
    claim_type  TEXT NOT NULL DEFAULT 'benefit',
    status      TEXT NOT NULL DEFAULT 'draft',
    valid_until TEXT,
    approved_by TEXT,
    approved_at TEXT,
    created_at  TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_COMPLIANCE_CHECKS_TABLE = """
CREATE TABLE IF NOT EXISTS compliance_checks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id         INTEGER REFERENCES campaign_posts(id) ON DELETE CASCADE,
    score           INTEGER NOT NULL DEFAULT 100,
    risk_level      TEXT NOT NULL DEFAULT 'low',
    findings        TEXT NOT NULL DEFAULT '[]',
    engine_version  TEXT NOT NULL DEFAULT '1.0',
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SQLITE_AI_JOBS_TABLE = """
CREATE TABLE IF NOT EXISTS ai_jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    agent           TEXT NOT NULL,
    campaign_id     INTEGER REFERENCES campaigns(id),
    post_id         INTEGER REFERENCES campaign_posts(id),
    input           TEXT NOT NULL DEFAULT '{}',
    output          TEXT,
    status          TEXT NOT NULL DEFAULT 'queued',
    error           TEXT,
    model           TEXT,
    input_tokens    INTEGER DEFAULT 0,
    output_tokens   INTEGER DEFAULT 0,
    cost_usd        REAL DEFAULT 0,
    queued_at       TEXT DEFAULT CURRENT_TIMESTAMP,
    started_at      TEXT,
    finished_at     TEXT,
    requested_by    TEXT
);
"""


def init_database():
    """
    Khởi tạo bảng trong cơ sở dữ liệu (tự động nhận biết PostgreSQL hoặc SQLite).
    Bao gồm cả các bảng v2.4, mở rộng v3.0 và v3.1 (image_jobs, media_assets).
    """
    conn = get_connection()
    db_type = get_db_type(conn)
    
    try:
        if db_type == "postgres":
            # 1. Bật extension vector nếu có thể (chạy riêng để không dính lỗi abort transaction)
            try:
                with conn.cursor() as cursor:
                    cursor.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                conn.commit()
            except Exception:
                conn.rollback()

            with conn.cursor() as cursor:
                # 2. Tạo các bảng cơ bản
                cursor.execute(PG_CAMPAIGNS_TABLE)
                cursor.execute(PG_CAMPAIGN_POSTS_TABLE)
                cursor.execute(PG_BRAND_RULES_TABLE)
                cursor.execute(PG_AUDIT_LOGS_TABLE)
                cursor.execute(PG_USERS_TABLE)

                # 3. Tạo các bảng v3.0 & v3.1
                cursor.execute(PG_BRAND_MEMORY_TABLE)
                cursor.execute(PG_LEGAL_KNOWLEDGE_TABLE)
                cursor.execute(PG_PUBLISHED_METRICS_TABLE)
                cursor.execute(PG_VIDEO_AUDIT_TABLE)
                cursor.execute(PG_CAMPAIGN_PARTNERS_TABLE)
                cursor.execute(PG_IMAGE_JOBS_TABLE)
                cursor.execute(PG_MEDIA_ASSETS_TABLE)
                cursor.execute(PG_VIDEO_JOBS_TABLE)
                cursor.execute(PG_MARKET_REPORTS_TABLE)
                cursor.execute(PG_CAMPAIGN_STRATEGIES_TABLE)
                cursor.execute(PG_PERFORMANCE_METRICS_TABLE)
                cursor.execute(PG_PARTNERS_TABLE)
                cursor.execute(PG_OBJECTIVES_TABLE)
                cursor.execute(PG_BUDGET_LINES_TABLE)
                cursor.execute(PG_PRODUCTS_TABLE)
                cursor.execute(PG_PRODUCT_CLAIMS_TABLE)
                cursor.execute(PG_COMPLIANCE_CHECKS_TABLE)
                cursor.execute(PG_AI_JOBS_TABLE)

                # 4. Thêm các cột mở rộng cho bảng cũ nếu chưa có
                for alter_sql in [
                    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS archetype TEXT DEFAULT 'launch';",
                    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS total_budget NUMERIC(16,2);",
                    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS plan_description TEXT;",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS format TEXT DEFAULT 'text_post';",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS post_kind TEXT DEFAULT 'organic';",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS disclosure_label TEXT;",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS hook TEXT;",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS hashtags TEXT[] DEFAULT '{}';",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS ad_metadata_json TEXT;",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS assigned_to TEXT;",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS version INT DEFAULT 1;",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE;",
                    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS product_id BIGINT;",
                    "ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS quality_score DOUBLE PRECISION DEFAULT 85.0;",
                    "ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS iteration_round INT DEFAULT 1;",
                    "ALTER TABLE image_generation_jobs ADD COLUMN IF NOT EXISTS owner_id VARCHAR(100);",
                    "ALTER TABLE image_generation_jobs ADD COLUMN IF NOT EXISTS duration_ms INT DEFAULT 0;",
                    "ALTER TABLE image_generation_jobs ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMPTZ;",
                    "ALTER TABLE media_assets ADD COLUMN IF NOT EXISTS owner_id VARCHAR(100);",
                    "ALTER TABLE media_assets ADD COLUMN IF NOT EXISTS metadata_json TEXT;",
                    "ALTER TABLE media_assets ADD COLUMN IF NOT EXISTS ai_disclosure_label BOOLEAN DEFAULT FALSE;",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS impressions INT DEFAULT 0;",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS leads INT DEFAULT 0;",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS conversions INT DEFAULT 0;",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS revenue NUMERIC(16,2) DEFAULT 0;",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS content_type VARCHAR(80);",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS brand_name VARCHAR(150);",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS product_name VARCHAR(255);",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS data_source VARCHAR(50) DEFAULT 'manual_input';",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS mode VARCHAR(30) DEFAULT 'manual';",
                    "ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS import_batch_id VARCHAR(100);",
                    "ALTER TABLE published_posts_metrics ADD COLUMN IF NOT EXISTS mode VARCHAR(30) DEFAULT 'simulated';",
                    "ALTER TABLE published_posts_metrics ADD COLUMN IF NOT EXISTS data_source VARCHAR(50) DEFAULT 'scheduler_sync';",
                    "ALTER TABLE published_posts_metrics DROP CONSTRAINT IF EXISTS published_posts_metrics_platform_check;",
                    "ALTER TABLE published_posts_metrics ADD CONSTRAINT published_posts_metrics_platform_check CHECK (platform IN ('facebook_page', 'facebook_reels', 'youtube_shorts', 'wordpress', 'webhook', 'aura_web', 'instagram', 'tiktok', 'website'));",
                    "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login TIMESTAMPTZ;"
                ]:
                    try:
                        cursor.execute(alter_sql)
                    except Exception:
                        pass

            conn.commit()
            print("[OK] Database PostgreSQL da duoc khoi tao thanh cong voi day du cac bang v3.1.")
        else:
            cursor = conn.cursor()
            cursor.execute(SQLITE_CAMPAIGNS_TABLE)
            cursor.execute(SQLITE_CAMPAIGN_POSTS_TABLE)
            cursor.execute(SQLITE_BRAND_RULES_TABLE)
            cursor.execute(SQLITE_AUDIT_LOGS_TABLE)
            cursor.execute(SQLITE_USERS_TABLE)

            cursor.execute(SQLITE_BRAND_MEMORY_TABLE)
            cursor.execute(SQLITE_LEGAL_KNOWLEDGE_TABLE)
            cursor.execute(SQLITE_PUBLISHED_METRICS_TABLE)
            cursor.execute(SQLITE_VIDEO_AUDIT_TABLE)
            cursor.execute(SQLITE_CAMPAIGN_PARTNERS_TABLE)
            cursor.execute(SQLITE_IMAGE_JOBS_TABLE)
            cursor.execute(SQLITE_MEDIA_ASSETS_TABLE)
            cursor.execute(SQLITE_VIDEO_JOBS_TABLE)
            cursor.execute(SQLITE_MARKET_REPORTS_TABLE)
            cursor.execute(SQLITE_CAMPAIGN_STRATEGIES_TABLE)
            cursor.execute(SQLITE_PERFORMANCE_METRICS_TABLE)
            cursor.execute(SQLITE_PARTNERS_TABLE)
            cursor.execute(SQLITE_OBJECTIVES_TABLE)
            cursor.execute(SQLITE_BUDGET_LINES_TABLE)
            cursor.execute(SQLITE_PRODUCTS_TABLE)
            cursor.execute(SQLITE_PRODUCT_CLAIMS_TABLE)
            cursor.execute(SQLITE_COMPLIANCE_CHECKS_TABLE)
            cursor.execute(SQLITE_AI_JOBS_TABLE)

            # SQLite alter columns safely
            for col_sql in [
                "ALTER TABLE campaigns ADD COLUMN archetype TEXT DEFAULT 'launch'",
                "ALTER TABLE campaigns ADD COLUMN total_budget REAL",
                "ALTER TABLE campaigns ADD COLUMN plan_description TEXT",
                "ALTER TABLE campaign_posts ADD COLUMN version INTEGER DEFAULT 1",
                "ALTER TABLE campaign_posts ADD COLUMN is_deleted INTEGER DEFAULT 0",
                "ALTER TABLE campaign_posts ADD COLUMN media_url TEXT",
                "ALTER TABLE campaign_posts ADD COLUMN format TEXT DEFAULT 'text_post'",
                "ALTER TABLE campaign_posts ADD COLUMN post_kind TEXT DEFAULT 'organic'",
                "ALTER TABLE campaign_posts ADD COLUMN disclosure_label TEXT",
                "ALTER TABLE campaign_posts ADD COLUMN hook TEXT",
                "ALTER TABLE campaign_posts ADD COLUMN hashtags TEXT DEFAULT '[]'",
                "ALTER TABLE campaign_posts ADD COLUMN ad_metadata_json TEXT",
                "ALTER TABLE campaign_posts ADD COLUMN assigned_to TEXT",
                "ALTER TABLE campaign_posts ADD COLUMN disclosure_label TEXT",
                "ALTER TABLE campaigns ADD COLUMN product_id INTEGER",
                "ALTER TABLE audit_logs ADD COLUMN quality_score REAL DEFAULT 85.0",
                "ALTER TABLE audit_logs ADD COLUMN iteration_round INTEGER DEFAULT 1",
                "ALTER TABLE image_generation_jobs ADD COLUMN owner_id TEXT",
                "ALTER TABLE image_generation_jobs ADD COLUMN duration_ms INTEGER DEFAULT 0",
                "ALTER TABLE image_generation_jobs ADD COLUMN cancelled_at TEXT",
                "ALTER TABLE media_assets ADD COLUMN owner_id TEXT",
                "ALTER TABLE media_assets ADD COLUMN metadata_json TEXT",
                "ALTER TABLE media_assets ADD COLUMN ai_disclosure_label INTEGER DEFAULT 0",
                "ALTER TABLE performance_metrics ADD COLUMN impressions INTEGER DEFAULT 0",
                "ALTER TABLE performance_metrics ADD COLUMN leads INTEGER DEFAULT 0",
                "ALTER TABLE performance_metrics ADD COLUMN conversions INTEGER DEFAULT 0",
                "ALTER TABLE performance_metrics ADD COLUMN revenue REAL DEFAULT 0",
                "ALTER TABLE performance_metrics ADD COLUMN content_type TEXT",
                "ALTER TABLE performance_metrics ADD COLUMN brand_name TEXT",
                "ALTER TABLE performance_metrics ADD COLUMN product_name TEXT",
                "ALTER TABLE performance_metrics ADD COLUMN data_source TEXT DEFAULT 'manual_input'",
                "ALTER TABLE performance_metrics ADD COLUMN mode TEXT DEFAULT 'manual'",
                "ALTER TABLE performance_metrics ADD COLUMN import_batch_id TEXT",
                "ALTER TABLE published_posts_metrics ADD COLUMN mode TEXT DEFAULT 'simulated'",
                "ALTER TABLE published_posts_metrics ADD COLUMN data_source TEXT DEFAULT 'scheduler_sync'",
                "ALTER TABLE users ADD COLUMN last_login TEXT"
            ]:
                try:
                    cursor.execute(col_sql)
                except Exception:
                    pass

            conn.commit()
            print("[OK] Database SQLite da duoc khoi tao thanh cong voi day du cac bang v3.1.")
    except Exception as e:
        conn.rollback()
        print(f"[ERROR] Loi khoi tao database ({db_type}): {e}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    init_database()
