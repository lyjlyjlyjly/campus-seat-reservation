# LOCAL-075：空间管理下拉 ID 提交修复

状态：仅在用户指定的 test 副本实施；用户已授权修改。
责任组：G3/M3（D 空间管理）。

## 范围与方案

新增房间和座位时，页面下拉框产生字符串 ID，而接口使用严格整数校验，导致有效输入被 422 拒绝。保持后端契约和数据库不变，仅修正页面 JSON 序列化。

- 方案 A：放宽后端整数校验。可接受字符串，但扩大接口契约；不采用。
- 方案 B：页面在提交前将 `building_id`、`room_id` 转为数字，空楼宇仍提交 `null`；采用。

预计仅修改 `web/assets/d/spaces/spaces.js`。不提交数据库或账号数据。

## 验收

- Given 选择有效楼宇并填写房间，When 保存，Then 请求中的 `building_id` 是整数，房间可创建。
- Given 选择有效房间并填写座位，When 保存，Then 请求中的 `room_id` 是整数，座位可创建。
- Given 编辑房间并选择空楼宇，When 保存，Then `building_id` 保持 `null`。
- Given 不合法或不存在的 ID，When 提交，Then 后端仍按原有规则拒绝。