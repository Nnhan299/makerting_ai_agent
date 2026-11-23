-- =============================================================================
-- AuraAI v3.1 — Phase 3 Migration: Market Research Reports & Campaign Strategies
-- Hỗ trợ cả PostgreSQL 16 (production) và SQLite 3 (fallback/test)
-- =============================================================================

-- -----------------------------------------------------------------------------
-- [POSTGRESQL 16] UP MIGRATION
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS market_research_reports (
    id SERIAL PRIMARY KEY,
    campaign_id INT REFERENCES campaigns(id) ON DELETE SET NULL,
    owner_id VARCHAR(100),
    status VARCHAR(30) DEFAULT 'draft',          -- draft | completed
    title VARCHAR(255) NOT NULL,
    business_name VARCHAR(255),
    industry VARCHAR(100),
    product_name VARCHAR(255),
    input_payload_json TEXT NOT NULL,            -- Toàn bộ dữ liệu form 6 bước (hỗ trợ lưu nháp)
    report_json TEXT,                            -- Báo cáo 16 mục có nhãn nguồn + tương thích v3
    sources_json TEXT,                           -- Danh sách nguồn URL/file + thời điểm truy cập
    missing_data_json TEXT,                      -- Danh sách thông tin thiếu cần bổ sung
    web_search_used BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_market_reports_campaign ON market_research_reports(campaign_id);
CREATE INDEX IF NOT EXISTS idx_market_reports_status ON market_research_reports(status);

CREATE TABLE IF NOT EXISTS campaign_strategies (
    id SERIAL PRIMARY KEY,
    campaign_id INT REFERENCES campaigns(id) ON DELETE CASCADE,
    market_report_id INT REFERENCES market_research_reports(id) ON DELETE SET NULL,
    owner_id VARCHAR(100),
    status VARCHAR(30) DEFAULT 'draft',          -- draft | ai_proposed | confirmed
    builder_payload_json TEXT NOT NULL,          -- Toàn bộ dữ liệu Campaign Builder 9 bước
    ai_plan_json TEXT,                           -- Kế hoạch AI đề xuất (gắn nhãn ước tính & lý do)
    confirmed_plan_json TEXT,                    -- Kế hoạch người dùng đã chỉnh sửa & xác nhận
    confirmed_by VARCHAR(100),
    confirmed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_campaign_strategies_campaign ON campaign_strategies(campaign_id);
CREATE INDEX IF NOT EXISTS idx_campaign_strategies_status ON campaign_strategies(status);


-- -----------------------------------------------------------------------------
-- [SQLITE 3] UP MIGRATION (Tham khảo / dùng trong database/models.py)
-- -----------------------------------------------------------------------------
-- CREATE TABLE IF NOT EXISTS market_research_reports (
--     id INTEGER PRIMARY KEY AUTOINCREMENT,
--     campaign_id INTEGER,
--     owner_id TEXT,
--     status TEXT DEFAULT 'draft',
--     title TEXT NOT NULL,
--     business_name TEXT,
--     industry TEXT,
--     product_name TEXT,
--     input_payload_json TEXT NOT NULL,
--     report_json TEXT,
--     sources_json TEXT,
--     missing_data_json TEXT,
--     web_search_used INTEGER DEFAULT 0,
--     created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
--     updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
-- );
-- CREATE TABLE IF NOT EXISTS campaign_strategies (
--     id INTEGER PRIMARY KEY AUTOINCREMENT,
--     campaign_id INTEGER,
--     market_report_id INTEGER,
--     owner_id TEXT,
--     status TEXT DEFAULT 'draft',
--     builder_payload_json TEXT NOT NULL,
--     ai_plan_json TEXT,
--     confirmed_plan_json TEXT,
--     confirmed_by TEXT,
--     confirmed_at TIMESTAMP,
--     created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
--     updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
-- );


-- -----------------------------------------------------------------------------
-- ROLLBACK SQL (An toàn: chỉ xóa 2 bảng mới của Phase 3, không đụng dữ liệu v3.0)
-- -----------------------------------------------------------------------------
-- DROP TABLE IF EXISTS campaign_strategies;
-- DROP TABLE IF EXISTS market_research_reports;
