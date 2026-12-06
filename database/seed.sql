-- 演示种子入口；仅在 python -m app.bootstrap --seed 时执行。
-- 全部为虚构演示数据，不含任何真实师生信息。
-- 使用唯一约束与 INSERT OR IGNORE 保证重复执行不产生重复行。
-- 不在此脚本管理事务、PRAGMA user_version 或 PRAGMA foreign_keys。
-- 口令散列由 python -m app.d.auth.password 生成，明文口令只写在 README 与
-- 演示说明中，便于本机验收，不得用于任何真实环境。

-- 用户的可选院系外键依赖先初始化的虚构院系目录。
INSERT OR IGNORE INTO department (code, name) VALUES
  ('GENERAL', '公共空间'),
  ('SCIENCE', '理学部'),
  ('HUMANITIES', '人文部');

INSERT OR IGNORE INTO app_user
    (username, password_hash, display_name, status, department_code) VALUES
  ('student01', 'pbkdf2_sha256$200000$509c857de728808d9af56b2e51b927f3$8ada17fb8c9ecfdd0ff8bce6ae36ef8acaedf14966d2b7572c89101e653a7652', '演示学生', 'ACTIVE', 'SCIENCE'),
  ('teacher01', 'pbkdf2_sha256$200000$ab2e0047a0a70f333e8f86ac0f9a5223$6f0f7c5919d76d712458a576ee882a8c2978683cacee21a280ff5bd61ebefd3c', '演示教师', 'ACTIVE', 'SCIENCE'),
  ('leader01', 'pbkdf2_sha256$200000$dc9f8a75f44ab9bca7ab49bc759a75c7$35979089f24d0a6ec2ea085dbbba272d036b19898885965df85c44734d9e0f32', '演示组织负责人', 'ACTIVE', 'HUMANITIES'),
  ('approver01', 'pbkdf2_sha256$200000$80f136d66b5de667ad1f01b807c1d735$2506cf27351b5e193692c11f002a512b686b2946d8d86cf797aa4d0212bb1972', '演示审批员', 'ACTIVE', NULL),
  ('maint01', 'pbkdf2_sha256$200000$31c5e3a594bc1a41435c59785ebe36e8$9ed83ed6939e83076d1cf3020fb6ef702a65f5bd5923a45b4a2050b8d7ef22c6', '演示维修人员', 'ACTIVE', NULL),
  ('admin01', 'pbkdf2_sha256$200000$9a468fcb6cda695c9ccb9362ad1fd2f6$55a9ba980512d0c5a7026b313ce143a3f623f97f6c3278e98dcc284795535f97', '演示管理员', 'ACTIVE', NULL);

-- 角色 → 演示账号。权限由 V1 的 role_permission 决定，此处只绑角色。
INSERT OR IGNORE INTO user_role (user_id, role_id)
SELECT u.id, r.id
FROM app_user AS u
JOIN role AS r
WHERE (u.username = 'student01' AND r.code = 'student')
   OR (u.username = 'teacher01' AND r.code = 'teacher')
   OR (u.username = 'leader01' AND r.code = 'org_leader')
   OR (u.username = 'approver01' AND r.code = 'approver')
   OR (u.username = 'maint01' AND r.code = 'repairer')
   OR (u.username = 'admin01' AND r.code = 'admin');

-- 虚构楼宇、房间和座位仅供本地演示。
INSERT OR IGNORE INTO building (code, name) VALUES
  ('NORTH', '北区教学楼'),
  ('SOUTH', '南区教学楼');

-- 虚构教室，供 M1/M2/M3 演示；旧 room 主键与容量保持不变。
INSERT OR IGNORE INTO room (name, capacity, is_active) VALUES
  ('A101', 40, 1),
  ('A102', 60, 1),
  ('B201', 120, 1);

-- 兼容 V1 已有演示房间：仅为尚未归属楼宇的内置房间补充初始归属。
-- 后续管理员调整后的非空归属不会被重复执行种子覆盖。
UPDATE room
SET building_id = (SELECT id FROM building WHERE code = 'NORTH'),
    room_type = 'STUDY_ROOM',
    department_code = CASE WHEN name = 'A101' THEN 'SCIENCE' ELSE 'HUMANITIES' END
WHERE name IN ('A101', 'A102') AND building_id IS NULL;

UPDATE room
SET building_id = (SELECT id FROM building WHERE code = 'SOUTH'),
    room_type = 'STUDY_ROOM'
WHERE name = 'B201' AND building_id IS NULL;

-- 虚构座位，数量是演示子集，不表示教室真实容量。
WITH RECURSIVE seat_numbers(number) AS (
  SELECT 1
  UNION ALL
  SELECT number + 1 FROM seat_numbers WHERE number < 12
)
INSERT OR IGNORE INTO seat (room_id, label, location, has_power)
SELECT room.id,
       printf('%02d', seat_numbers.number),
       printf('第%d排', (seat_numbers.number + 3) / 4),
       CASE WHEN seat_numbers.number % 3 = 0 THEN 1 ELSE 0 END
FROM room
CROSS JOIN seat_numbers
WHERE room.name IN ('A101', 'A102', 'B201');
