-- ============================================================
-- 阶段 2 增量迁移脚本（C1/C2/D4/D9）
-- 适用：已用旧版 schema.sql 初始化过、且 mysql_data 数据卷已持久化的环境。
--   （全新部署无需执行，docker 首次挂载的 schema.sql 已包含新结构）
--
-- 执行方式（容器内）：
--   docker exec -i shudao-mysql mysql -uroot -p'<MYSQL_ROOT_PASSWORD>' shudao_safety < database/migration_phase2.sql
-- ============================================================

-- 1. users 表新增列：approval_status（注册审批，D9）、last_login（最后登录，C1）
--    存量用户全部视为已审批（approved），否则历史账号将无法登录
--    幂等设计：先查 information_schema 再决定是否执行，重复执行安全。
SET @has_approval := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'approval_status'
);
SET @sql := IF(@has_approval = 0,
    'ALTER TABLE users ADD COLUMN approval_status VARCHAR(20) NOT NULL DEFAULT ''pending'' COMMENT ''注册审批状态：pending=待审批/approved=已通过/rejected=已拒绝'' AFTER is_active',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_last_login := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'last_login'
);
SET @sql := IF(@has_last_login = 0,
    'ALTER TABLE users ADD COLUMN last_login DATETIME NULL COMMENT ''最后登录时间'' AFTER approval_status',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @has_approval_idx := (
    SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND INDEX_NAME = 'idx_users_approval'
);
SET @sql := IF(@has_approval_idx = 0,
    'ALTER TABLE users ADD INDEX idx_users_approval (approval_status)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

UPDATE users SET approval_status = 'approved' WHERE approval_status = 'pending';

-- 2. audit_logs 审计日志表（D4）
CREATE TABLE IF NOT EXISTS audit_logs (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    user_id     INT       NOT NULL COMMENT '操作人 ID',
    action_type VARCHAR(50)  NOT NULL COMMENT '操作类型：user_role_change/user_disable/user_enable/password_change/user_approve/user_reject',
    target_type VARCHAR(50)  NOT NULL COMMENT '目标资源类型：user/...',
    target_id   INT       NULL COMMENT '目标资源 ID',
    details     JSON         COMMENT '操作详情（旧值/新值等，不含密码明文/哈希）',
    ip_address  VARCHAR(45)  NULL COMMENT '操作来源 IP',
    user_agent  VARCHAR(500) NULL COMMENT 'User-Agent',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '操作时间',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
    INDEX idx_audit_created (created_at),
    INDEX idx_audit_action (action_type),
    INDEX idx_audit_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='敏感操作审计日志表';
