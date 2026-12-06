-- V9：为用户身份保存可选院系归属，供 G2 会话与 M1 可见范围后续接入。
-- 既有用户保持 NULL；本迁移不修改账号身份或既有业务记录。
ALTER TABLE app_user
    ADD COLUMN department_code TEXT REFERENCES department(code) ON DELETE RESTRICT;

CREATE INDEX app_user_department_status
    ON app_user (department_code, status);
