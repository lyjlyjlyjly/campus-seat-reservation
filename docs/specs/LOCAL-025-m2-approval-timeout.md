# LOCAL-025：M2 待审申请超时撤销

日期：2026-12-05。状态：已获实施授权。负责人：项目负责人（用户授权本轮补完剩余组件）。Issue：本地任务，无外部 Issue。需求：M2-R04。

## 背景与范围

教室申请已使用 `PENDING_L1`、`PENDING_L2`、`REVOKED` 状态，表中已有 `start_at` 与 `updated_at`。任务书要求某级 N 小时未处理或申请开始时间已过时由定时处理撤销申请，且 N 可配置。本组件仅处理待审状态；审批通过后的教室占用释放仍属于 M2-R06 跨组契约。

- 对 `PENDING_L1` / `PENDING_L2`，当 `updated_at` 已到 N 小时处理时限，或 `start_at` 已到开始时刻时，改为 `REVOKED`。
- 使用一个条件更新和 SQLite 写事务保证重复执行安全；只更新执行时仍为待审的申请。
- N 从必填正整数进程环境变量 `M2_APPROVAL_TIMEOUT_HOURS` 读取；配置缺失或无效时命令失败，不修改数据库。
- 提供单次运行命令，由部署方的现有调度器按配置频率调用。本 PR 不创建后台线程、部署服务或新的依赖。
- 不改共享 schema。`updated_at` 在申请进入当前待审阶段时作为阶段计时起点；后续二级审批实现须在进入 `PENDING_L2` 时更新该字段。
- 本组件只更新状态和 `updated_at`，不覆盖单级决策备注或操作者字段；操作审计仍由 D-R05 另行处理。

## 候选方案

| 方案 | 收益 | 代价 | 结论 |
|---|---|---|---|
| A：必填环境变量配置 N，提供幂等单次命令，由外部调度器周期执行 | 符合 N 可配置；使用现有标准库和 SQLite；方便手动重跑 | 部署方仍需配置环境变量和调度器 | 采用；不引入新的调度依赖或默认业务阈值 |
| B：代码内固定 24 小时并在 Web 进程启动后台轮询 | 默认启动后自动运行 | 不能由部署配置阈值；多进程会重复启动任务，生命周期和关闭行为复杂 | 不采用；与任务书可配置要求不符 |
| C：添加外部调度依赖并在应用中注册周期任务 | 周期执行集中在应用内 | 新增依赖和运行契约；多 worker 部署需额外协调 | 不采用；超出本组件必要范围 |

AI 初始建议与采用方案：A。人的授权依据：用户于 2026-12-05 明确授权按组件实现剩余功能并分别提交 PR；此方案只使用任务书已要求的可配置 N，不新增公共字段、状态或依赖。

## 预计文件

- `app/m2/expiration.py`：配置校验与事务性超时撤销逻辑。
- `app/m2/expiration_cli.py`：可由外部调度器周期调用的单次命令。
- `tests/m2/test_expiration.py`：成功、阈值前、开始时间已过、非待审、重跑及错误配置行为。
- `docs/requirements.md` 与本规格：同步交付范围、实际验证和 PR 状态。

## Given–When–Then 验收

- Given 待一级或待二级申请的 `updated_at` 不晚于当前时刻减 N 小时，When 执行处理命令，Then 状态变为 `REVOKED` 且更新时间刷新。
- Given 待审申请的开始时间已到，When 执行处理命令，Then 即使未达到 N 小时也变为 `REVOKED`。
- Given 待审申请尚未超时，或申请已批准、驳回、撤销、取消，When 执行处理命令，Then 申请状态不变。
- Given 同一命令成功运行后再次运行，When 重复扫描相同数据库，Then 已撤销申请不再被更新，命令返回成功且结果计数为零。
- Given `M2_APPROVAL_TIMEOUT_HOURS` 缺失、非正整数，When 运行命令，Then 返回错误且数据库保持不变。

## 约束与待办

仓库现提供 systemd 周期调度模板，安装方式与主机限制见 [LOCAL-030](LOCAL-030-m2-timeout-scheduler.md)。模板不等同于真实环境已部署：负责人仍需配置 `M2_APPROVAL_TIMEOUT_HOURS`、同一数据库路径、服务账号和 unit 路径，并安装、启用与验收 timer。LOCAL-040 补入二级审批转换，并在进入 PENDING_L2 时更新 `updated_at`，使现有超时处理按当前阶段重新计时；其 GitHub CI 与评审仍待完成。M2-R06 座位占用写回、D-R05 审计不在该组件范围。

## 实际验证与交付

`.venv` Python 3.10：`python -m pytest tests/m2/test_expiration.py -q` → 10 passed；`python -m pytest tests/m2 -q` → 27 passed。测试使用正式迁移与虚构种子库；覆盖两种待审状态、时限边界、开始时间、终态隔离、重复运行、无效配置及 CLI。`git diff --cached --check` → 通过。核心实现提交 `9bc3e96` 后执行 `python scripts/ci.py` → All checks passed，656 passed，2 条依赖弃用警告；随后仅改 CLI 帮助文案并增加其测试，最终分支的完整 GitHub CI 待复核。

2026-12-05 重建 PR 分支时以 `3dc66e5` 为基线，未携带导致门禁失败的非 Conventional Merge 提交；`git diff --check` 与 `python scripts/check_git_policy.py --base origin/main --head HEAD` 通过。本次重建未重跑 pytest，PR CI 以 [PR #44](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/44) 检查页为准。人工审阅人、验收人、日期、依据：待负责人安排与验收。
