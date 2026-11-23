-- =============================================================================
-- AuraAI v3.1 — Phase 4 Migration: Analytics, Published Metrics Mode & Tracking
-- Hỗ trợ cả PostgreSQL 16 (production) và SQLite 3 (fallback/test)
-- =============================================================================

-- -----------------------------------------------------------------------------
-- [POSTGRESQL 16] UP MIGRATION (Idempotent, không làm mất dữ liệu cũ)
-- -----------------------------------------------------------------------------
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS impressions INT DEFAULT 0;
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS leads INT DEFAULT 0;
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS conversions INT DEFAULT 0;
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS revenue NUMERIC(16,2) DEFAULT 0;
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS content_type VARCHAR(80);
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS brand_name VARCHAR(150);
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS product_name VARCHAR(255);
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS data_source VARCHAR(50) DEFAULT 'manual_input';
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS mode VARCHAR(30) DEFAULT 'manual';
ALTER TABLE performance_metrics ADD COLUMN IF NOT EXISTS import_batch_id VARCHAR(100);

-- Đồng bộ conversions/revenue cho các dòng v3 cũ nếu cột mới = 0 và cột cũ > 0
UPDATE performance_metrics
SET conversions = orders
WHERE (conversions IS NULL OR conversions = 0) AND COALESCE(orders, 0) > 0;

UPDATE performance_metrics
SET revenue = gmv
WHERE (revenue IS NULL OR revenue = 0) AND COALESCE(gmv, 0) > 0;

ALTER TABLE published_posts_metrics ADD COLUMN IF NOT EXISTS mode VARCHAR(30) DEFAULT 'simulated';
ALTER TABLE published_posts_metrics ADD COLUMN IF NOT EXISTS data_source VARCHAR(50) DEFAULT 'scheduler_sync';

-- Đánh dấu trung thực các bản ghi mô phỏng v3 trước đây
UPDATE published_posts_metrics
SET mode = 'simulated'
WHERE mode IS NULL
   OR external_post_id LIKE 'fb_post_%'
   OR external_post_id LIKE 'fb_reel_%'
   OR external_post_id LIKE 'yt_short_%'
   OR external_post_id LIKE 'auto_sync_%';

CREATE INDEX IF NOT EXISTS idx_perf_metrics_campaign_date ON performance_metrics(campaign_id, metric_date);
CREATE INDEX IF NOT EXISTS idx_perf_metrics_mode ON performance_metrics(mode);
CREATE INDEX IF NOT EXISTS idx_pub_metrics_mode ON published_posts_metrics(mode);


-- -----------------------------------------------------------------------------
-- ROLLBACK SQL (Chỉ xóa các cột mở rộng của Phase 4 khi cần hạ phiên bản)
-- -----------------------------------------------------------------------------
-- ALTER TABLE published_posts_metrics DROP COLUMN IF EXISTS mode;
-- ALTER TABLE published_posts_metrics DROP COLUMN IF EXISTS data_source;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS impressions;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS leads;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS conversions;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS revenue;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS content_type;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS brand_name;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS product_name;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS data_source;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS mode;
-- ALTER TABLE performance_metrics DROP COLUMN IF EXISTS import_batch_id;
