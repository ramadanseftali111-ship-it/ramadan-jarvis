-- 0002_column_migrations_compat.sql
-- Mirrors backend/lib/sqlite_schema.py COLUMN_MIGRATIONS for PostgreSQL parity.
-- Idempotent: ADD COLUMN IF NOT EXISTS.


ALTER TABLE tasks ADD COLUMN IF NOT EXISTS user_id TEXT;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS expires_at TEXT;
CREATE INDEX IF NOT EXISTS idx_tasks__user_created ON tasks(user_id ASC, created_at DESC);
