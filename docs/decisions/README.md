# 决策索引与会议记录

ADR 的问题、方案比较和结论只存于 [Agent Notes](../../.agents/notes/README.md)。本目录维护索引及真实会议记录，不复制 ADR 正文。

| 编号 | 主题 | 当前状态 | 确认依据 |
|---|---|---|---|
| [ADR-001](../../.agents/notes/proposed/architecture/2026-10-20-adr-001-public-layer-ownership.md) | 公共层子域归属 | proposed | 等待三组确认、真实成员认领 |
| [ADR-002](../../.agents/notes/proposed/architecture/2026-10-20-adr-002-minimal-stack.md) | 单体技术栈与本轮工程范围 | proposed | 已授权骨架任务；正式组内决定待记录 |
| [ADR-003](../../.agents/notes/proposed/architecture/2026-10-20-adr-003-seat-state-integration.md) | 座位状态边界与 HTTP 写回 | proposed | 本轮延期；契约及课程口径待确认 |
| [ADR-004](../../.agents/notes/implemented/process/2026-10-23-adr-004-module-scoped-pushes.md) | 每次推送一个模块组并使用 Conventional Commits | implemented | 用户于 2026-10-23 明确指示；其余组员流程仍以实际评审为准 |
| [ADR-005](../../.agents/notes/proposed/architecture/2026-10-21-adr-005-session-authentication.md) | 服务端会话与 HttpOnly Cookie | proposed | G2 来源分支已实现；公共契约仍待实际跨组确认，编号整理不改变状态 |
| [ADR-006](../../.agents/notes/implemented/architecture/2026-12-05-adr-006-d-spaces-catalog.md) | D 空间目录与 M1 只读适配 | implemented | 用户于 2026-12-05 授权代理人自行定义接口；跨组 PR 评审仍待完成 |
| [ADR-007](../../.agents/notes/proposed/architecture/2026-12-06-adr-007-m1-role-permissions.md) | M1 教室配置与运营权限码 | proposed | LOCAL-043 V10 候选；等待 G1/G2 跨组评审 |

当前未有可引用的组内会议记录。使用 [会议模板](_meeting-template.md)，按 `yyyy-mm-dd-topic.md` 命名；只填写实际参加人、讨论和决定。表决只在确实进行时记录票数，不能把 AI 草案当成人的结论。

采纳、否决或替代 Note 时，同一 PR 更新本索引、原 Note 的入站链接以及相关规则。模板和空目录不是已完成评审的证据。
