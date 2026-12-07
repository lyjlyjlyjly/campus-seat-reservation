# LOCAL-068：M1 页面导航与运营教室列表

日期：2026-12-07。状态：按用户“接着下一批次”的授权实施；人工验收待完成。责任组：G1；无远端 Issue。依赖上一批共享页面导航资源。

## 范围与约束

本批统一 `/m1/booking`、`/m1/operations`、`/m1/repair` 的顶部导航与按钮样式，并修复 `admin01` 在运营页只能选公共教室 B201 的问题。普通用户的座位搜索和预约仍按院系过滤，不扩大其可访问范围。不改 D 空间 adapter、账号数据或 M1 预约业务规则。

## 候选方案

| 方案 | 收益 | 代价 | 选择 |
|---|---|---|---|
| A：给管理员账号指定某个院系 | 不改页面逻辑 | 仍无法管理另一院系，且篡改管理员身份含义 | 不采用 |
| B：运营页核验 `m1:operate` 后读取 D 的启用房间目录；三页接入共享导航 | 管理员可选所有启用教室，普通预约范围保持原样 | 运营页多一个只读目录请求 | 采用 |

## 预计文件

- `web/templates/m1/*.html`、`web/assets/m1/page-controls.css`：共享导航及 M1 操作按钮外观。
- `web/assets/m1/operations.js`：权限确认后读取 D 的启用房间目录。
- `tests/m1/`：实际执行运营页脚本，验证管理员与无权限账号的列表请求。
- `docs/使用说明.md`：说明运营页教室范围。

## 验收标准

- Given `admin01` 已登录，When 打开运营页，Then 可选 A101、A102、B201 并查询其运营数据。
- Given 无 `m1:operate` 权限的账号，When 打开运营页，Then 不加载管理教室目录，也不能执行管理操作。
- Given 学生账号，When 打开预约页，Then 房间和座位仍按原院系规则过滤。
- Given 任一 M1 页面，When 查看页头，Then 有统一首页入口、当前账号和退出按钮；按钮主次样式与第一批一致。
- Given 预约页选择房间，When 点击设施报修入口，Then 仍能携带当前房间 ID 跳转。

## 验证

运行 M1 页面脚本测试、M1 Python 测试及全仓测试；由用户在预览环境逐页检查视觉和实际角色操作。

## 本地结果

- `tests/m1/test_router.py`、`tests/m1/test_department_scope.py`、`tests/test_app.py`：25 项通过。
- 全仓 `pytest tests -q`：757 项及 5 个子测试通过；Node 页面脚本测试：58 项通过。
- 预览服务使用工作副本的独立演示库。`admin01` 有 `m1:operate` 权限，其 D 启用教室目录为 A101、A102、B201；三间教室的 M1 运营统计接口均返回 HTTP 200。
- `student01` 的 M1 预约房间目录仍为 A101、B201；无 `m1:operate` 权限的页面脚本不会请求管理教室目录。
- `node --check web/assets/m1/operations.js`、`git diff --check`、Agent Note 格式检查通过。浏览器视觉和交互仍待用户验收。
