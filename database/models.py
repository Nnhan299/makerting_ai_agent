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
    platform            VARCHAR(50) NOT NULL CHECK (platform IN ('facebook_page', 'facebook_reels', 'youtube_shorts')),
    external_post_id    VARCHAR(255),
    post_url            TEXT,
    status              VARCHAR(50) DEFAULT 'Published',
    likes               INT DEFAULT 0,
    comments            INT DEFAULT 0,
    shares              INT DEFAULT 0,
    views               INT DEFAULT 0,
    performance_tier    VARCHAR(20) DEFAULT 'medium' CHECK (performance_tier IN ('high', 'medium', 'low')),
    published_at        TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    last_synced_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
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
    platform            TEXT NOT NULL CHECK (platform IN ('facebook_page', 'facebook_reels', 'youtube_shorts')),
    external_post_id    TEXT,
    post_url            TEXT,
    status              TEXT DEFAULT 'Published',
    likes               INTEGER DEFAULT 0,
    comments            INTEGER DEFAULT 0,
    shares              INTEGER DEFAULT 0,
    views               INTEGER DEFAULT 0,
    performance_tier    TEXT DEFAULT 'medium' CHECK (performance_tier IN ('high', 'medium', 'low')),
    published_at        TEXT DEFAULT CURRENT_TIMESTAMP,
    last_synced_at      TEXT DEFAULT CURRENT_TIMESTAMP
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


def init_database():
    """
    Khởi tạo bảng trong cơ sở dữ liệu (tự động nhận biết PostgreSQL hoặc SQLite).
    Bao gồm cả các bảng v2.4 và mở rộng v3.0 (pgvector, legal chunks, video audit, social metrics).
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

                # 3. Tạo các bảng v3.0
                cursor.execute(PG_BRAND_MEMORY_TABLE)
                cursor.execute(PG_LEGAL_KNOWLEDGE_TABLE)
                cursor.execute(PG_PUBLISHED_METRICS_TABLE)
                cursor.execute(PG_VIDEO_AUDIT_TABLE)
                cursor.execute(PG_CAMPAIGN_PARTNERS_TABLE)

                # 4. Thêm các cột mở rộng cho bảng cũ nếu chưa có
                for alter_sql in [
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS version INT DEFAULT 1;",
                    "ALTER TABLE campaign_posts ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE;",
                    "ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS product_id BIGINT;",
                    "ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS quality_score DOUBLE PRECISION DEFAULT 85.0;",
                    "ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS iteration_round INT DEFAULT 1;"
                ]:
                    try:
                        cursor.execute(alter_sql)
                    except Exception:
                        pass

            conn.commit()
            print("[OK] Database PostgreSQL da duoc khoi tao thanh cong voi day du cac bang v3.0.")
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

            # SQLite alter columns safely
            for col_sql in [
                "ALTER TABLE campaign_posts ADD COLUMN version INTEGER DEFAULT 1",
                "ALTER TABLE campaign_posts ADD COLUMN is_deleted INTEGER DEFAULT 0",
                "ALTER TABLE campaigns ADD COLUMN product_id INTEGER",
                "ALTER TABLE audit_logs ADD COLUMN quality_score REAL DEFAULT 85.0",
                "ALTER TABLE audit_logs ADD COLUMN iteration_round INTEGER DEFAULT 1"
            ]:
                try:
                    cursor.execute(col_sql)
                except Exception:
                    pass

            conn.commit()
            print("[OK] Database SQLite da duoc khoi tao thanh cong voi day du cac bang v3.0.")
    except Exception as e:
        conn.rollback()
        print(f"[ERROR] Loi khoi tao database ({db_type}): {e}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    init_database()
