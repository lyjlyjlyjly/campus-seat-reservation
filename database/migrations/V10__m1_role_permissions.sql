-- V10：登记 M1 教室配置与运营权限，默认仅授予不可修改映射的 admin 角色。
-- 权限码范围仍须 G1/G2 跨组评审；G1 接入检查由后续独立 PR 完成。
INSERT OR IGNORE INTO permission (code, description) VALUES
  ('m1:manage_opening_hours', '配置和读取教室预约开放时段'),
  ('m1:operate', '读取教室签到码、运营统计及状态历史');

INSERT OR IGNORE INTO role_permission (role_id, permission_id)
SELECT r.id, p.id
FROM role AS r
JOIN permission AS p ON p.code IN ('m1:manage_opening_hours', 'm1:operate')
WHERE r.code = 'admin';
