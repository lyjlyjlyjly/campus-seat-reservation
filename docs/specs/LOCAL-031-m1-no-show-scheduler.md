# LOCAL-031：部署 M1 未签到超时处理

日期：2026-12-05。状态：实现完成，PR #49 两项 CI 检查通过；待人工评审与真实主机验收。需求：M1-R06 超时未签到取消与违约。无外部 Issue。用户授权按组件补完剩余需求并分别创建 PR；[M1-LOCAL-010](M1-LOCAL-010-operations.md) 已提供幂等 `expire_unattended` 逻辑和 `watch --interval 30` 入口。

## 范围与约束

- 提供一个 systemd 常驻 service，运行现有 `python -m app.m1.attendance_cli watch --interval 30`；服务启动时立即处理一次，之后使用现有 30 秒轮询。
- 设置绝对 `CAMPUS_DATABASE_PATH`，必须与 FastAPI 主服务使用同一 SQLite 文件。部署方按真实路径调整该值、`ReadWritePaths`、虚拟环境、工作目录和运行账号。
- 不改超时状态规则、违约计数、提醒渠道、M1 schema、API 或应用启动生命周期；不要求签到密钥，因为 watch 命令不生成签到码。
- 不直接配置服务器；仓库未提供 Linux 主机、发布账号或实际安装路径。
- 因 SQLite、迁移或权限故障退出时由 systemd 延迟重启并记录 journal；不切换到其他数据库。重复扫描依赖现有幂等超时处理。

## 候选方案

| 方案 | 做法 | 收益与代价 |
|---|---|---|
| A：systemd 常驻 service（采用） | 运行现有 30 秒轮询命令，失败后由 systemd 重启 | 符合 PJ 计划书的 systemd 部署方式，不需要改 FastAPI worker；部署方仍需校准服务账号与数据库路径 |
| B：systemd timer 每 30 秒执行一次 CLI | 每次启动一个 oneshot，完成后退出 | 生命周期简单，但频率高于必要且每次重新启动 Python 进程 |
| C：在 FastAPI lifespan 内创建任务 | 应用进程启动后台协程定时扫描 | 无独立进程，但多 worker 会重复创建，且业务调度和 web 生命周期耦合 |

采用 A。该轮询只执行已实现的超时释放；不新增后台通知。通知渠道和真实浏览器/账号验收仍按需求基线另行确认。

## 预计文件

- `deploy/systemd/campus-seat-m1-no-show.service`：受限权限运行已有 `watch` 命令。
- `docs/requirements.md`、`docs/M1_HANDOVER.md`、`docs/specs/M1-LOCAL-010-operations.md`：说明模板可用、实际服务器服务仍待部署。
- 本规格：方案、部署步骤、验收与实际检查记录。

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| service 的代码路径、账号和绝对数据库路径已配置，且使用应用同一数据库 | systemd 启动 service | 现有 `watch --interval 30` 运行；达到开始后 15 分钟且未签到的预约只转为一次 `NO_SHOW` 并释放占用 |
| service 轮询到尚未超时、已签到或已处理预约 | 重复执行扫描 | 合法状态保持不变，不重复生成违约状态记录 |
| SQLite 暂不可用或服务账号不能访问数据库 | CLI 执行扫描 | CLI 非零退出，systemd 按 10 秒间隔重启并写入 journal；不切换到另一数据库 |
| 目标主机尚未提供 | 审查版本库配置 | 不包含真实服务器地址、会话密钥或数据库文件，也不声称服务已部署 |

## 部署步骤与边界

1. 将 unit 复制到 `/etc/systemd/system/campus-seat-m1-no-show.service`。
2. 修改 `User`/`Group`、`WorkingDirectory`、`ExecStart`、`CAMPUS_DATABASE_PATH` 和 `ReadWritePaths`，使其匹配运行 FastAPI 的专用账号、代码与虚拟环境路径、同一 SQLite 文件及其目录。
3. 执行 `systemd-analyze verify /etc/systemd/system/campus-seat-m1-no-show.service`、`systemctl daemon-reload` 和 `systemctl enable --now campus-seat-m1-no-show.service`。
4. 使用 `systemctl status campus-seat-m1-no-show.service` 和 `journalctl -u campus-seat-m1-no-show.service` 检查运行状态；在隔离数据库中制造一条合适的待签到预约，确认 NO_SHOW、占用释放及重复扫描幂等。
5. 当前没有获准的 Linux 主机、部署账号和正式数据库路径；本 PR 只提供模板，不执行安装、启动或正式数据更改。

## 验证计划与实际结果

- 文本与责任边界：`git diff --check`、`python scripts/check_git_policy.py --base origin/main --head HEAD` 与 pre-push 门禁。
- 本地 pytest：不运行；未修改业务逻辑，行为测试已随 M1 实现合入。
- `systemd-analyze verify` 与服务运行：需在实际 Linux 目标机和隔离数据库执行；当前 Windows 工作区无该部署目标。
- PR #49：2026-12-05，GitHub CI 两项 `check` 均通过；人工评审尚未发生。
- 未运行的系统验收不标记通过。
