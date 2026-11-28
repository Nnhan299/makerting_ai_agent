-- AuraAI v3.2 Security & Operations Migration (PostgreSQL 16 + SQLite parity)
-- Thêm cột last_login thực tế vào bảng users thay cho dữ liệu hardcode.

ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login TIMESTAMPTZ;

-- ============================================================
-- ROLLBACK SQL (Chỉ chạy khi cần hoàn tác migration này)
-- ============================================================
-- ALTER TABLE users DROP COLUMN IF EXISTS last_login;
