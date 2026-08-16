-- ============================================================
-- 字典说明（以下 COMMENT 即为数据字典，无需单独建字典表）
-- ============================================================
-- users.role: admin(管理员) / safety_officer(安全员) / employee(普通员工)
-- hazards.level: critical(重大隐患) / major(较大隐患) / minor(一般隐患) / slight(轻微隐患)
-- hazards.status: pending(待处理) / processing(处理中) / reviewing(待验收) / closed(已闭环)
-- hazard_reviews.result: approved(通过) / rejected(驳回)
-- ppt_projects.status: outlining / outline_confirmed / generating / completed / failed

-- ============================================================
-- 初始用户（BCrypt 哈希的明文密码均为：admin123）
-- approval_status 显式置为 approved，避免默认 pending 导致种子账号无法登录
-- ============================================================
INSERT INTO users (username, password_hash, real_name, role, department, approval_status) VALUES
('admin',    '$2b$12$ge9ygNuZ4.mXSs655Osp.utn0X5fIRAyjRKltVh9BxAUx9aPNTJ26', '系统管理员', 'admin',             '信息中心', 'approved'),
('zhangsan', '$2b$12$ge9ygNuZ4.mXSs655Osp.utn0X5fIRAyjRKltVh9BxAUx9aPNTJ26', '张三',       'safety_officer', '安全监察部', 'approved'),
('lisi',     '$2b$12$ge9ygNuZ4.mXSs655Osp.utn0X5fIRAyjRKltVh9BxAUx9aPNTJ26', '李四',       'employee',         '工程管理部', 'approved'),
('wangwu',   '$2b$12$ge9ygNuZ4.mXSs655Osp.utn0X5fIRAyjRKltVh9BxAUx9aPNTJ26', '王五',       'safety_officer', '安全监察部', 'approved');
