# M1 交接

- `app/m1/reservations.py` 提供区间校验、冲突读取、预约、本人查询和取消。
- `app/m1/sql/reservations.sql` 定义预约与状态历史草案。历史通过 reservation_id 关联预约，并记录状态和 UTC 状态变更时间。G3 确认目标版本及用户、座位外键后，将 SQL 纳入独立的版本迁移，再由 `python -m app.bootstrap` 重放。
- `tests/m1/test_reservations.py` 使用独立 SQLite 测试库运行真实业务代码。开放时段和座位用仅测试可用的适配器提供。
- 本地可执行 `python3 -m unittest discover -s tests/m1 -v` 验证核心。完整仓库检查为 `python scripts/ci.py`，应用启动为 `python -m uvicorn app.main:app --reload`。M1 HTTP 路由已挂载，正常业务流程仍依赖公共接入，浏览器页面尚未交付。
- G2 需提供共享会话认证与权限；G3 需提供 D 房间、座位、开放时段与正式迁移，并确认 M3 回写。签到、提醒、违约、再约、统计和状态来源追溯保留在需求基线。

详见 [任务规格](specs/M1-IMPLEMENTATION.md)、[M1 业务入口](M1_API.md)、[M2 候选契约](M1_M2_API_CONTRACT.md) 和 [M3 接入](M1_M3_INTEGRATION.md)。
