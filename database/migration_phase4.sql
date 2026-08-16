-- =====================================================================
-- 阶段 4 数据库增量迁移脚本
-- 适用：已有阶段 1~3 schema 的数据库（MySQL 8.0+）
-- 执行方式：mysql -u<user> -p<db> < migration_phase4.sql
-- 说明：幂等设计（IF NOT EXISTS / 先查后加），重复执行安全。
-- =====================================================================

-- 1) G8 乐观锁：hazards 表新增 version 列（默认 1，存量数据自动补齐）
SET @has_version := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'hazards' AND COLUMN_NAME = 'version'
);
SET @sql := IF(@has_version = 0,
    'ALTER TABLE hazards ADD COLUMN version INT NOT NULL DEFAULT 1 COMMENT ''乐观锁版本号（并发控制）'' AFTER images',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 2) E1 消息通知表
CREATE TABLE IF NOT EXISTS notifications (
    id           BIGINT       NOT NULL AUTO_INCREMENT,
    user_id      BIGINT       NOT NULL COMMENT '接收人 ID',
    type         VARCHAR(20)  NOT NULL COMMENT '通知类型：hazard_assign/hazard_rectify/hazard_review/register_approve/system',
    title        VARCHAR(100) NOT NULL COMMENT '通知标题',
    content      VARCHAR(500) NOT NULL COMMENT '通知正文',
    related_type VARCHAR(50)  NULL COMMENT '关联资源类型：hazard/user/...',
    related_id   BIGINT       NULL COMMENT '关联资源 ID',
    is_read      TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '是否已读：1=已读 0=未读',
    created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (id),
    KEY idx_notifications_user_read (user_id, is_read),
    KEY idx_notifications_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='站内消息通知表';

-- 3) B2 密码重置令牌表
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id         BIGINT       NOT NULL AUTO_INCREMENT,
    user_id    BIGINT       NOT NULL COMMENT '申请重置的用户 ID',
    token_hash CHAR(64)     NOT NULL COMMENT '令牌 SHA-256 摘要（不存明文）',
    expires_at DATETIME     NOT NULL COMMENT '过期时间',
    used       TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '是否已使用（一次性）',
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '签发时间',
    PRIMARY KEY (id),
    UNIQUE KEY uk_reset_token_hash (token_hash),
    KEY idx_reset_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='密码重置令牌表';

-- 4) E4/H2 知识库文档表
CREATE TABLE IF NOT EXISTS knowledge_documents (
    id          BIGINT       NOT NULL AUTO_INCREMENT,
    filename    VARCHAR(255) NOT NULL COMMENT '文件名（含扩展名）',
    doc_type    VARCHAR(20)  NOT NULL DEFAULT 'regulation' COMMENT '文档类型：law/regulation/case',
    file_path   VARCHAR(500) NOT NULL COMMENT '源文件绝对路径',
    status      VARCHAR(20)  NOT NULL DEFAULT 'pending' COMMENT '索引状态：pending/indexed/failed',
    version     INT          NOT NULL DEFAULT 1 COMMENT '版本号：同名重新上传 +1',
    chunk_count INT          NULL COMMENT '该文档产出的 chunk 数',
    uploaded_by BIGINT       NULL COMMENT '上传人 ID',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '上传时间',
    updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (id),
    KEY idx_kb_status (status),
    KEY idx_kb_filename (filename)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识库文档表';

-- 5) E5 PPT 模板表
CREATE TABLE IF NOT EXISTS ppt_templates (
    id          BIGINT       NOT NULL AUTO_INCREMENT,
    template_id VARCHAR(50)  NOT NULL COMMENT '模板标识（唯一）',
    name        VARCHAR(100) NOT NULL COMMENT '模板显示名称',
    description VARCHAR(255) NULL COMMENT '模板描述',
    file_path   VARCHAR(500) NOT NULL COMMENT '模板 .pptx 文件绝对路径',
    is_default  TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '是否为默认模板',
    is_builtin  TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '是否内置模板（内置不可删除）',
    created_by  BIGINT       NULL COMMENT '上传人 ID',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '上传时间',
    PRIMARY KEY (id),
    UNIQUE KEY uk_template_id (template_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='PPT 模板登记表';
