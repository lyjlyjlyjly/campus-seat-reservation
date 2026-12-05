# Agent Note: ADR-006 D 空间目录与 M1 只读适配

Status: implemented — 项目负责人已授权本范围接口与实现；跨组评审仍待 PR 审查

Date: 2026-12-05
Owner: G3；跨组评审人待 PR 指派
Decision record: 用户于 2026-12-05 明确要求代理人自行定义接口并实现全部剩余组件。
References: [LOCAL-033](../../../../docs/specs/LOCAL-033-d-r03-space-master-data.md)、[LOCAL-028](../../../../docs/specs/LOCAL-028-d-spaces-m1-adapter-contract.md)

## Problem

D-R03 要求管理楼宇、房间、院系和座位主数据，并向 M1 提供房间座位信息。main 已有最小 room 表和 M1 adapter 协议，但没有 building/seat 表或空间管理实现。V1–V6 均已发布，不能改写；V5 的预约 seat ID 目前不引用尚不存在的 seat 表。

## Alternatives considered

| 方案 | 收益 | 代价与结论 |
|---|---|---|
| 规范化 building/department/room/seat 表，提供稳定整数 seat ID 和本地只读 adapter | 有外键和稳定身份，直接兼容 M1 当前接口 | 新增 V7；采用 |
| 在 room 中嵌入楼宇文本并序列化座位 | 初期改动较少 | 无法稳定引用单个座位，也无法可靠实施插座筛选；拒绝 |

## Decision

使用规范化主数据表。room 保留现有列并关联 building 与可选 department；seat 关联 room，使用稳定整数主键。管理 API 沿用现有固定 `admin` 角色，不增加 G2 permission code；删除通过停用保留历史记录。M1 adapter 只判断主数据静态启用状态，预约时段、维修、整室占用和预约冲突仍归 M1。

V7 不给既有 `reservation.seat_id` 添加外键，避免在未知旧数据上臆造 seat 映射。房间院系数据由 D 保存，用户院系身份与 M1 访问过滤另行接入。应用装配由 infra PR 完成。

## Consequences

该模型可逐步接通 D-R03 和 M1 查座，但本决策本身不等于 CRUD、M1 接入、院系限制、跨模块写回或人工验收已交付。共享 schema 与 permission mapping 仍需另一责任组在 PR 中审阅；评审不得填写为本决策的既成事实。
