# LOCAL-030：为 M2-R04 提供 systemd 周期调度

日期：2026-12-05。状态：实现完成，PR #48 已创建，初始实现 head CI 通过；人工评审与真实主机验收待完成。任务：M2-R04 的周期调度部署模板。无外部 Issue。用户已授权按组件补完剩余需求并分别创建 PR；[LOCAL-025](LOCAL-025-m2-approval-timeout.md) 的幂等单次命令已实现，任务书与计划书均要求可配置超时和 systemd 单机部署。

## 范围与约束

- 为现有 `python -m app.m2.expiration_cli` 提供一个 `systemd` oneshot service 和 timer，默认启动后 2 分钟首跑、后续每 5 分钟调用一次。
- 使用既有 `CAMPUS_DATABASE_PATH` 与 `M2_APPROVAL_TIMEOUT_HOURS` 环境变量；不设置默认数据库路径或 N 小时阈值，不改申请状态规则、schema、API 或业务代码。
- unit 中的安装路径、服务账号与 SQLite 可写目录是部署模板值。部署负责人必须按实际服务器和应用服务的用户、目录及数据库路径调整。
- 不直接配置或修改任何服务器；仓库没有提供服务器、SSH 凭据、安装路径或获准的超时时限。
- 服务器上缺少环境文件、配置无效、迁移未应用或进程用户无权写共享 SQLite 时，systemd service 应失败并由 journal 保留错误；不会改用另一份数据库或跳过该次处理。

## 候选方案

| 方案 | 做法 | 收益与代价 |
|---|---|---|
| A：systemd oneshot service + timer（采用） | 每次调用已有 CLI；由进程环境读取 DB 路径和时限 | 符合 PJ 计划书的 systemd 部署方式，不增加依赖或 web worker；部署方仍须配置 unit 路径、环境文件和账号 |
| B：在 FastAPI 启动时创建后台轮询 | 每个应用进程启动轮询任务 | 无单独运维单元，但多 worker 会启动多份任务，应用生命周期与任务关闭耦合 |
| C：只要求运维人员手动安排外部 scheduler | 不提交调度配置 | 无代码改动，但无法从仓库审阅实际执行周期、账号与路径设置 |

采用 A。5 分钟调度频率只决定扫描间隔，申请超时阈值仍由负责人设置 `M2_APPROVAL_TIMEOUT_HOURS`；本规格不替负责人选择 N。

## 预计文件

- `deploy/systemd/campus-seat-m2-expiration.service`：受限权限运行现有 CLI 的模板。
- `deploy/systemd/campus-seat-m2-expiration.timer`：开机后启动并每 5 分钟触发。
- `docs/specs/LOCAL-025-m2-approval-timeout.md`、`docs/requirements.md`：说明周期调度文件已提供及真实部署待办。
- 本规格：部署步骤、验收和验证结果。

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| systemd timer 已启用，service 路径、账号、环境文件和数据库目录已按目标主机配置 | timer 到期触发 service | service 使用同一 SQLite 和现有 CLI；满足时限或开始时间条件的待审批申请最多撤销一次，输出进入 systemd journal |
| 机器开机或 timer 刚启用 | 到达 `OnBootSec` 或 `OnUnitActiveSec` | service 首次在开机后约定延时执行，后续按 5 分钟间隔调度；多次执行保持现有命令幂等性 |
| 环境文件缺失/时限无效，或迁移、DB 权限配置错误 | systemd 启动 service | 命令以失败状态退出；修复配置前不会声称超时处理成功，也不会切到另一数据库 |
| 部署方设置已获准的 N 小时值 | 检查版本库文件 | 仓库没有擅自固化超时阈值或真实账号、密码和数据库文件 |

## 部署步骤与边界

1. 复制两个 unit 到 `/etc/systemd/system/`，按主机实际安装路径修改 `WorkingDirectory` 和 `ExecStart`。
2. 将 `User`/`Group` 改为 FastAPI 应用所用的专用账号；确保该账号可读代码/虚拟环境，并对应用共用的 SQLite 文件及其目录有读写权限。
3. 创建 root 管理的 `/etc/campus-seat-reservation/m2-expiration.env`，设置与应用一致的绝对 `CAMPUS_DATABASE_PATH` 和负责人确认的正整数 `M2_APPROVAL_TIMEOUT_HOURS`；不要把环境文件提交到仓库。
4. 如果 SQLite 数据目录不在 `/var/lib/campus-seat-reservation`，同步调整 service 的 `ReadWritePaths`。
5. 执行 `systemctl daemon-reload`、`systemctl enable --now campus-seat-m2-expiration.timer`；用 `systemctl list-timers campus-seat-m2-expiration.timer` 查看计划时间，用 `journalctl -u campus-seat-m2-expiration.service` 查看结果。
6. 部署验收时先用 `systemd-analyze verify` 检查 unit，再在隔离验收库手动启动 service，确认它处理的是应用同一个 DB；真实服务器尚未提供，本 PR 不执行安装或启动。

## 验证计划与实际结果

- 文本与模块边界：`git diff --check`、`python scripts/check_git_policy.py --base origin/main --head HEAD` 与 pre-push 门禁。
- Linux 目标机：`systemd-analyze verify` 检查 unit；隔离库启动 service 后检查申请状态、重复执行和 journal；此项须真实部署环境提供后执行。
- 不新增业务测试或在本地运行 pytest；本 PR 的 GitHub CI 负责仓库现有检查。

实际结果：

- `git diff --check origin/main...HEAD`：通过。
- `python scripts/check_git_policy.py --base origin/main --head HEAD`：通过。
- 本地 pytest：未运行；本批仅新增 systemd unit 与部署说明，没有改业务逻辑。
- `systemd-analyze verify` 与真实 service 启动：未运行；当前工作区为 Windows，且项目尚未提供目标 Linux 主机、安装路径、服务账号和获准的 N 小时配置。
- pre-push 门禁：通过。
- PR #48 初始实现 head `109ff3b` 的 GitHub CI runs `47511456626`、`47511461755`：均通过。该 CI 不执行 systemd unit 解析或服务启动。
- 人工评审待完成；部署验收仍待 Linux 目标环境。后续仅记录 CI 的文档提交会触发新一轮检查。
