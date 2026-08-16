-- ============================================================
-- users：系统用户
-- ============================================================
CREATE TABLE IF NOT EXISTS users (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    username    VARCHAR(50)  NOT NULL UNIQUE COMMENT '登录用户名',
    password_hash VARCHAR(255) NOT NULL COMMENT 'BCrypt 密码哈希',
    real_name   VARCHAR(50)  NOT NULL COMMENT '真实姓名',
    role        VARCHAR(20)  NOT NULL DEFAULT 'employee' COMMENT '角色：admin/safety_officer/employee',
    department  VARCHAR(100) COMMENT '所属部门',
    phone       VARCHAR(20)  COMMENT '联系电话',
    email       VARCHAR(100) COMMENT '电子邮箱',
    avatar_url  VARCHAR(500) COMMENT '头像地址',
    is_active   TINYINT(1)   NOT NULL DEFAULT 1 COMMENT '是否启用：1=启用 0=禁用',
    approval_status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '注册审批状态：pending=待审批/approved=已通过/rejected=已拒绝（存量用户为 approved）',
    last_login  DATETIME     NULL COMMENT '最后登录时间',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_users_role (role),
    INDEX idx_users_department (department),
    INDEX idx_users_approval (approval_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='系统用户表';

-- ============================================================
-- hazards：隐患主表
-- ============================================================
CREATE TABLE IF NOT EXISTS hazards (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    reporter_id BIGINT       NOT NULL COMMENT '上报人 ID',
    title       VARCHAR(200) NOT NULL COMMENT '隐患标题',
    description TEXT         NOT NULL COMMENT '隐患详细描述',
    level       VARCHAR(20)  NOT NULL COMMENT '隐患等级：critical/major/minor/slight',
    category    VARCHAR(20)  NOT NULL COMMENT '隐患类型：human/object/environment/management',
    status      VARCHAR(20)  NOT NULL DEFAULT 'pending' COMMENT '状态：pending/processing/reviewing/closed/rejected',
    location    VARCHAR(200) COMMENT '隐患位置',
    images      JSON         COMMENT '隐患图片 URL 列表，格式：["url1","url2"]',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (reporter_id) REFERENCES users(id) ON DELETE RESTRICT,
    INDEX idx_hazards_status (status),
    INDEX idx_hazards_level (level),
    INDEX idx_hazards_reporter (reporter_id),
    INDEX idx_hazards_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='隐患主表';

-- ============================================================
-- hazard_assignments：隐患派单记录
-- ============================================================
CREATE TABLE IF NOT EXISTS hazard_assignments (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    hazard_id   BIGINT   NOT NULL COMMENT '隐患 ID',
    assigner_id BIGINT   NULL COMMENT '派单人 ID',
    assignee_id BIGINT   NOT NULL COMMENT '责任人 ID',
    deadline    DATETIME NOT NULL COMMENT '整改截止日期',
    assigned_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '派单时间',
    FOREIGN KEY (hazard_id)   REFERENCES hazards(id) ON DELETE CASCADE,
    FOREIGN KEY (assigner_id) REFERENCES users(id) ON DELETE RESTRICT,
    FOREIGN KEY (assignee_id) REFERENCES users(id)   ON DELETE RESTRICT,
    INDEX idx_assignments_hazard (hazard_id),
    INDEX idx_assignments_assignee (assignee_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='隐患派单表';

-- ============================================================
-- hazard_rectifications：整改反馈记录
-- ============================================================
CREATE TABLE IF NOT EXISTS hazard_rectifications (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    hazard_id   BIGINT       NOT NULL COMMENT '隐患 ID',
    user_id     BIGINT       NULL COMMENT '整改人 ID',
    description TEXT         NOT NULL COMMENT '整改措施描述',
    images      JSON         COMMENT '整改后图片 URL 列表',
    submitted_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '提交时间',
    FOREIGN KEY (hazard_id) REFERENCES hazards(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
    INDEX idx_rectifications_hazard (hazard_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='隐患整改反馈表';

-- ============================================================
-- hazard_reviews：验收记录
-- ============================================================
CREATE TABLE IF NOT EXISTS hazard_reviews (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    hazard_id   BIGINT       NOT NULL COMMENT '隐患 ID',
    reviewer_id BIGINT       NOT NULL COMMENT '审核人 ID',
    result      VARCHAR(20)  NOT NULL COMMENT '验收结果：approved/rejected',
    comment     TEXT         COMMENT '审核意见',
    reviewed_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '审核时间',
    FOREIGN KEY (hazard_id)   REFERENCES hazards(id) ON DELETE CASCADE,
    FOREIGN KEY (reviewer_id) REFERENCES users(id)   ON DELETE RESTRICT,
    INDEX idx_reviews_hazard (hazard_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='隐患验收表';

-- ============================================================
-- chat_sessions：AI 对话会话
-- ============================================================
CREATE TABLE IF NOT EXISTS chat_sessions (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id     BIGINT       NOT NULL COMMENT '用户 ID',
    title       VARCHAR(200) NOT NULL DEFAULT '新会话' COMMENT '会话标题（自动生成或手动修改）',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_sessions_user (user_id),
    INDEX idx_sessions_updated (updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='AI 对话会话表';

-- ============================================================
-- chat_messages：AI 对话消息
-- ============================================================
CREATE TABLE IF NOT EXISTS chat_messages (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    session_id  BIGINT       NOT NULL COMMENT '会话 ID',
    role        VARCHAR(20)  NOT NULL COMMENT '角色：user/assistant',
    content     TEXT         NOT NULL COMMENT '消息内容',
    sources     JSON         COMMENT 'AI 回答引用的知识来源，格式：[{"title":"...","content":"...","chunk_id":"..."}]',
    feedback    TINYINT(1)   COMMENT '用户反馈：1=赞 0=踩 NULL=未反馈',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE,
    INDEX idx_messages_session (session_id),
    INDEX idx_messages_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='AI 对话消息表';

-- ============================================================
-- ppt_projects：PPT 制作项目
-- ============================================================
CREATE TABLE IF NOT EXISTS ppt_projects (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id     BIGINT       NOT NULL COMMENT '用户 ID',
    theme       VARCHAR(200) NOT NULL COMMENT '讲座主题',
    outline     JSON         COMMENT 'AI 生成的大纲 JSON',
    template    VARCHAR(50)  COMMENT '模板选择：business_blue/safety_orange/tech_green',
    status      VARCHAR(20)  NOT NULL DEFAULT 'outlining' COMMENT '状态：outlining/outline_confirmed/generating/completed/failed',
    file_path   VARCHAR(500) COMMENT '生成的 .pptx 文件路径',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_ppt_user (user_id),
    INDEX idx_ppt_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='PPT 制作项目表';

-- ============================================================
-- audit_logs：敏感操作审计日志（D4）
-- ============================================================
CREATE TABLE IF NOT EXISTS audit_logs (
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id     BIGINT       NOT NULL COMMENT '操作人 ID',
    action_type VARCHAR(50)  NOT NULL COMMENT '操作类型：user_role_change/user_disable/user_enable/password_change/user_approve/user_reject',
    target_type VARCHAR(50)  NOT NULL COMMENT '目标资源类型：user/...',
    target_id   BIGINT       NULL COMMENT '目标资源 ID',
    details     JSON         COMMENT '操作详情（旧值/新值等，不含密码明文/哈希）',
    ip_address  VARCHAR(45)  NULL COMMENT '操作来源 IP',
    user_agent  VARCHAR(500) NULL COMMENT 'User-Agent',
    created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '操作时间',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
    INDEX idx_audit_created (created_at),
    INDEX idx_audit_action (action_type),
    INDEX idx_audit_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='敏感操作审计日志表';
