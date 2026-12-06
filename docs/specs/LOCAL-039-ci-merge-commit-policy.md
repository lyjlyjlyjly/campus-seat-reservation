# LOCAL-039：修复同步主分支后的 CI 范围检查

## 范围与授权

用户报告：在人工解决 PR #55 冲突并将主分支合入 M3 分支后，CI 因普通合并提交标题及从主分支导入的 G2 路径失败。用户已授权继续完成仓库需求；本次只修复 Git push/PR 范围检查，不修改 M3 业务逻辑或共享业务契约。

约束：保留 PR #55 现有历史，不改写或强推；不增加依赖；推送只更新一个 ref；修复单独放在 `infra/` 分支和 PR。最终分支差异、普通提交格式和责任组仍须通过检查。

## 候选方案

1. **把结构性 merge commit 与普通提交分开核验（采用）**：忽略 merge commit 的自动标题和相对第一父提交的导入路径；push 增量只核验尚未进入默认分支的普通提交；累计差异仍核验 PR 的最终文件范围。保留用户历史且能区分功能改动与同步操作。
2. **重建 PR 分支并重写 merge 历史**：可能消除当前标题问题，但会改写用户冲突解决历史，需要强推，也可能重新引入冲突；违反仓库协作约束。
3. **关闭或放宽整体推送策略**：容易消除误报，但会失去跨组改动和提交格式门禁，不能接受。

## 预计文件

- `scripts/check_git_policy.py`：过滤默认分支已包含的提交，正确核验 merge 后的 push 增量和累计范围。
- `tests/test_git_policy.py`：覆盖主分支合入功能分支后的 push 与 PR 检查。
- `AGENTS.md`、`docs/ci.md`：记录 merge commit 的结构性例外及最终差异检查规则。
- 本 spec：留存范围、方案与 Given–When–Then 验收。

## 验收（Given–When–Then）

- Given 一个 M3 分支含有效 M3 提交，且 main 新增了 G2 提交；When 将 main 合并进 M3 并运行 push event 检查；Then 不把已在 main 的 G2 提交或 merge commit 自动标题误判为本次 M3 推送，累计范围仍通过。
- Given 一个 PR 分支含结构性 merge commit；When 检查 PR 相对 base 的最终差异和普通提交；Then merge commit 本身不触发标题/导入路径误报，跨组最终差异及不合规普通提交仍被拒绝。
- Given 一次 push 新增两个责任组的普通提交；When 检查 push 增量；Then 检查仍拒绝该 push。
