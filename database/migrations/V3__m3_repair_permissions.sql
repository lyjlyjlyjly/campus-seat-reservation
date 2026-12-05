-- V3：M3 报修五项权限及固定角色映射；不修改工单表或已提交的 V1/V2。
-- 映射沿用 docs/m3/INTEGRATION.md 的暂定方案，正式契约仍待 G2/迁移负责人评审。
INSERT OR IGNORE INTO permission (code, description) VALUES
  ('repair:report', '提交房间报修'),
  ('repair:read_own', '查看本人工单'),
  ('repair:assign', '指派维修工单'),
  ('repair:read_assigned', '查看本人受理工单'),
  ('repair:start', '开始维修');

INSERT OR IGNORE INTO role_permission (role_id, permission_id)
SELECT r.id, p.id
FROM role AS r
JOIN permission AS p
WHERE (p.code IN ('repair:report', 'repair:read_own')
       AND r.code IN ('student', 'teacher', 'org_leader', 'approver', 'repairer', 'admin'))
   OR (p.code = 'repair:assign' AND r.code = 'admin')
   OR (p.code IN ('repair:read_assigned', 'repair:start') AND r.code = 'repairer');
