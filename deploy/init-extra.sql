-- =====================================================================
-- monitorAgentDashboard 我方额外表（我方建表维护）
-- 内容：用户管理三表（user_groups / users / sessions）
--       设计沿用预览版 backend/auth.py 验证过的机制：
--       pbkdf2-hmac-sha256 密码、服务端会话（滑动续期）、组权限 JSON
-- 执行方：我方（与上游 init-schema.sql 分开，互不影响）
-- 幂等：全部 IF NOT EXISTS，可重复执行
-- 注意：known_issues 表不在本脚本 —— 上游 V1.1 提供（D10）
-- =====================================================================

-- 用户组：name 唯一；perms 为权限项 JSON 数组（review / manage_users）
CREATE TABLE IF NOT EXISTS user_groups (
  id    SERIAL PRIMARY KEY,
  name  TEXT NOT NULL UNIQUE,
  perms TEXT NOT NULL DEFAULT '[]'
);

-- 用户：pw_hash 存 pbkdf2_sha256$iter$salt$hash，不存明文
CREATE TABLE IF NOT EXISTS users (
  id         SERIAL PRIMARY KEY,
  username   TEXT NOT NULL UNIQUE,
  pw_hash    TEXT NOT NULL,
  group_id   INTEGER NOT NULL REFERENCES user_groups(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 服务端会话：cookie 只放 token；库里存 token 的 sha256
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id);

-- 初始用户组（演示用；正式账号由管理员在界面创建）
INSERT INTO user_groups (name, perms) VALUES
  ('管理员', '["review", "manage_users"]'),
  ('工程师', '["review"]'),
  ('访客',   '[]')
ON CONFLICT (name) DO NOTHING;
