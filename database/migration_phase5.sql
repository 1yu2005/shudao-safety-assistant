-- =====================================================================
-- 阶段 5 数据库增量迁移脚本
-- 适用：已有阶段 1~4 schema 的数据库（MySQL 8.0+）
-- 执行方式：mysql -u<user> -p<db> < migration_phase5.sql
-- 说明：幂等设计（IF NOT EXISTS / 先查后加），重复执行安全。
-- 覆盖：F9 索引补充 + F10 LLM 成本日志表
-- =====================================================================

-- 1) F9 索引补充
-- hazards：列表常用「按状态过滤 + 创建时间倒序」（idx_hazards_status_level 不含时间序）
SET @has_idx := (
    SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'hazards'
      AND INDEX_NAME = 'idx_hazards_status_created'
);
SET @sql := IF(@has_idx = 0,
    'CREATE INDEX idx_hazards_status_created ON hazards (status, created_at)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- users.role：管理员按角色筛选/权限统计
SET @has_idx := (
    SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND INDEX_NAME = 'ix_users_role'
);
SET @sql := IF(@has_idx = 0,
    'CREATE INDEX ix_users_role ON users (role)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 2) F10 LLM 调用日志表（成本统计）
CREATE TABLE IF NOT EXISTS llm_call_logs (
    id               BIGINT        NOT NULL AUTO_INCREMENT,
    user_id          BIGINT        NULL COMMENT '发起用户 ID（后台任务可为空）',
    scene            VARCHAR(30)   NOT NULL COMMENT '调用场景：chat/ppt_outline/ppt_content/vlm',
    model            VARCHAR(50)   NOT NULL COMMENT '实际使用的模型名',
    status           VARCHAR(10)   NOT NULL DEFAULT 'ok' COMMENT '结果：ok/error/timeout',
    prompt_tokens    INT           NOT NULL DEFAULT 0 COMMENT '输入 token 数',
    completion_tokens INT          NOT NULL DEFAULT 0 COMMENT '输出 token 数',
    cost             DECIMAL(12,6) NOT NULL DEFAULT 0 COMMENT '本次调用成本（元）',
    estimated        TINYINT(1)    NOT NULL DEFAULT 0 COMMENT 'token 是否估算（无 usage 时按字符数估算）',
    duration_ms      BIGINT        NOT NULL DEFAULT 0 COMMENT '调用耗时（毫秒）',
    prompt_hash      CHAR(64)      NULL COMMENT 'prompt SHA-256（命中缓存分析）',
    error            TEXT          NULL COMMENT '错误摘要（不含堆栈）',
    created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '调用时间',
    PRIMARY KEY (id),
    KEY idx_llm_logs_scene_time (scene, created_at),
    KEY idx_llm_logs_user_time (user_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='LLM 调用日志（成本治理，F10）';
