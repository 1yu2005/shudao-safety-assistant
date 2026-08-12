-- ============================================================
-- 字典说明（以下 COMMENT 即为数据字典，无需单独建字典表）
-- ============================================================
-- users.role: admin(管理员) / security_officer(安全员) / employee(普通员工)
-- hazards.level: major(重大隐患) / serious(较大隐患) / general(一般隐患) / minor(轻微隐患)
-- hazards.status: pending(待处理) / processing(处理中) / pending_review(待验收) / closed(已闭环)
-- hazard_reviews.result: approved(通过) / rejected(驳回)
-- ppt_projects.status: draft / outline_generated / generating / completed / failed

-- ============================================================
-- 初始用户（BCrypt 哈希的明文密码均为：admin123）
-- 说明：Day 2 认证模块开发时通过注册接口重新生成真实哈希替换
-- ============================================================
INSERT INTO users (username, password_hash, real_name, role, department) VALUES
('admin',    '$2b$12$LJ3m4ys3Lk0TSwHCjMFhoeCUBwVvjwqCxGFFQdHxjpgZ5IcLtDqRi', '系统管理员', 'admin',             '信息中心'),
('zhangsan', '$2b$12$LJ3m4ys3Lk0TSwHCjMFhoeCUBwVvjwqCxGFFQdHxjpgZ5IcLtDqRi', '张三',       'security_officer', '安全监察部'),
('lisi',     '$2b$12$LJ3m4ys3Lk0TSwHCjMFhoeCUBwVvjwqCxGFFQdHxjpgZ5IcLtDqRi', '李四',       'employee',         '工程管理部'),
('wangwu',   '$2b$12$LJ3m4ys3Lk0TSwHCjMFhoeCUBwVvjwqCxGFFQdHxjpgZ5IcLtDqRi', '王五',       'security_officer', '安全监察部');
