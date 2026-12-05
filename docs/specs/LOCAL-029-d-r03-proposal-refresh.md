# LOCAL-029：刷新 D-R03 契约提案的迁移基线

日期：2026-12-05。状态：待跨组评审。责任范围：infra 文档协调；不创建外部 Issue。依据：PR #46 已将 M1 预约迁移 V5 合入 `main`，而 [LOCAL-028](LOCAL-028-d-spaces-m1-adapter-contract.md) 仍按 V4 和未合入候选描述迁移顺序。

## 范围与约束

- 仅更新 LOCAL-028 的现状和迁移顺序候选，并新增本任务记录。
- 保持 LOCAL-028 为提案，不把 PR #45 合入视为 G1/G2/G3 的契约确认。PR #45 当前没有 GitHub Review 记录。
- 不修改 schema、迁移、种子、M1/M2/M3 代码、接口、权限映射或既有用户改动；不分配迁移版本，不作跨组决定。
- 新增 D-R03 实现仍须等待受影响组确认字段、adapter 语义、CRUD 权限与迁移顺序，并按 G3/G1 责任拆 PR。

## 候选方案

| 方案 | 做法 | 结果 |
|---|---|---|
| A：刷新契约提案现状（采用） | 把已合入的 V5、当前 `main` SHA 和 V5 的 seat 外键现状写入 LOCAL-028，保留待确认事项 | 后续评审依据当前仓库，不会误按旧的 V4/V5 候选关系安排迁移 |
| B：不动提案，等实现时再解释 | 继续保留 V4 为最新版本、V5 尚未合入的描述 | 与 `main` 不符，可能导致重复使用版本或提出无法实施的历史改写 |

本次只采用方案 A 的文档更新，不表示采纳 LOCAL-028 中任何 schema 或 adapter 候选。

## 预计文件

- `docs/specs/LOCAL-028-d-spaces-m1-adapter-contract.md`：更新 main 基线、PR #46 事实和后续迁移候选。
- `docs/specs/LOCAL-029-d-r03-proposal-refresh.md`：记录范围、约束、方案与验收。

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| `origin/main` 已合入 PR #46 | 阅读 LOCAL-028 的当前状态 | 文档记录正式迁移为 V1–V5、V5 已合入，且 `reservation.seat_id` 尚无 seat 外键 |
| V5 已经是正式迁移 | 阅读迁移顺序候选 | 文档明确不得改写 V5，并把 D-R03 新迁移及 seat 外键安排留给 G1/G2/G3 确认 |
| PR #45 只合入了提案且无 GitHub Review 记录 | 阅读契约状态 | 文档仍标为待确认，不把 PR 合入或 CI 通过说成契约获批 |

## 验证计划与实际结果

本次为文档修订，不在本地运行 pytest 或业务测试。`git diff --cached --check`、`git diff --check origin/main...HEAD`、`python scripts/check_git_policy.py --base origin/main --head HEAD` 与实际 pre-push 门禁均已通过。

PR #47 初始内容 head `ea97c2b` 的 GitHub CI runs `47510389808`、`47510411948` 均通过。后续仅为记录这两项结果而新增的提交会触发新一轮 CI；以 PR 当前 head 的检查为准。跨组 review 仍待实际发生，提案合入、自动检查和 Agent 自查都不代表契约获批。
