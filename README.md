# 校园资源服务平台

课程实践项目，包含 M1 自习座位预约、M2 整教室申请与审批、M3 物业报修及公共层 D。使用一个 FastAPI 应用、SQLite 和 HTML/CSS，由三组协作开发。

当前主分支已合入仓库基础设施、首页导航，以及 M1（预约、签到、运营、整教室占用与审计）、M2（整教室申请与两级审批、M1 教室占用同步、共享登录会话）和 M3（房间/座位报修、派单、状态流转、验收评价、超时升级与审计）的首阶段成果。V7 起的 D 空间主数据和 M1 adapter 已由 PR #53、#54 接入；V13（PR #73）支持有时段的座位级占用。M3→M1 无期限维修写回及浏览器端到端联合验收仍待完成。用户操作步骤见[使用说明](docs/使用说明.md)；实现范围、未完成事项及人工验收状态见 [需求基线](docs/requirements.md)，历史分批整合与 CI 证据见 [LOCAL-010](docs/specs/LOCAL-010-branch-integration.md)，长期要求见 [PJ 计划书](docs/PJ-计划书.md)。

## 快速开始

在仓库根目录操作，使用 Python 3.10 或更高版本。CI 固定使用 Python 3.10；以下命令直接调用虚拟环境，不依赖终端激活策略。

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
python start.py
```

Linux / macOS：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
python3 start.py
```

启动器会优先使用项目的 `.venv`，先运行 SQLite 迁移，再启动 Uvicorn。浏览器访问 `http://127.0.0.1:8000/`；`/health` 检查已初始化的 SQLite，`/version` 返回运行版本。可用 `python start.py --host 0.0.0.0 --port 8000` 调整监听地址和端口。数据库缺失或不可用时健康检查返回 503；健康检查不会检查业务账号或权限是否已齐备。

本机完整演示（含签到码、教室占用和维修占用）可运行 `.\.venv\Scripts\python.exe scripts\start_local_demo.py`（Windows PowerShell）。该脚本使用独立的 `var/local-demo.sqlite3`，首次创建时写入演示账号，之后保留业务数据，并为当前进程生成临时密钥；与上面的通用 `start.py` 入口用途不同。可加 `--port 8002`。

默认数据库为仓库内 `var/campus.sqlite3`。当前完整迁移链为 V1–V13：V1 建立用户、角色、权限、会话、最小房间与教室申请；V2–V4 建立 M3 工单、权限和完工/验收状态；V5 建立 M1 预约、历史、开放时段及房间级维修占用；V6 建立整教室时段占用；V7–V12 依次增加空间主数据、座位报修字段、院系、M1 权限、M3 超时事件与通用审计；V13 增加带时间区间的座位级占用，初始化后的 schema 版本为 `13`。LOCAL-056 的 V14 提案将为既有无期限维修占用增加座位定位。显式执行 `--seed` 会写入 6 个虚构演示账号与 3 间演示教室。数据库准备状态与演示账号口令见 [数据库说明](database/README.md)，M3 权限接入说明见 [M3 整合交接](docs/m3/INTEGRATION.md)。

已合入的各模块页面、接口入口及其依赖见 [架构](docs/architecture.md)。共享认证已随 G2 接入（`/m2/login`、`/m2/auth/*`），未登录访问受保护接口返回 `401`，不会使用演示身份放行；M1 查座/预约使用 D 座位 adapter，数据库未完成 V7 空间迁移时返回 `503`；M3 报修权限已由 V3 初始化，维修人员可开始维修并提交完工（V4），报修人可在详情页验收通过（可选 1–5 星评价）或驳回返修（LOCAL-023），真实账号和浏览器端到端验收仍待完成。页面能够打开、`/health` 返回成功均不代表三条业务链已全部验收。

## 配置与检查

| 环境变量 | 默认值 | 用途 |
|---|---|---|
| `CAMPUS_DATABASE_PATH` | `var/campus.sqlite3` | SQLite 文件；相对路径以仓库根解析 |
| `CAMPUS_VERSION` | `dev` | `/version` 中的 tag 或 commit，便于后续追溯 |
| `CAMPUS_M2_MAX_BOOKING_HOURS` | `4` | M2 单次申请最长时长；允许 1–4 的整数，非法值会使策略和申请接口返回 503 |

应用读取进程环境变量，不自动加载 `.env`。Windows 可用 `$env:CAMPUS_DATABASE_PATH = 'var/demo.sqlite3'` 设置；切换数据库后应使用相同配置重新初始化和启动。启动默认不写入演示数据；仅在本地验收需要时显式运行 `python start.py --seed`。也可单独运行 `python -m app.bootstrap --seed`，写入 `database/seed.sql` 中的虚构演示账号与教室（详见[数据库说明](database/README.md)）。

在已激活的虚拟环境中执行：

```bash
python scripts/ci.py
python scripts/check_notes.py
python -m pytest tests/test_app.py tests/test_bootstrap.py
```

未激活时，将 `python` 换成上文的虚拟环境完整路径。统一 CI 入口依次检查 Git 模块范围与 Conventional Commits、Note 格式和链接、Python 编译及 pytest；具体见 [CI 规范](docs/ci.md)。M3 的 Node 页面行为测试尚未纳入该入口，独立命令和历史结果见 [M3 整合交接](docs/m3/INTEGRATION.md)。远端 CI、模块测试、真实共享登录联调和浏览器人工验收各自记录结果，不相互替代。

## 目录

```text
AGENTS.md                  Agent 执行规则入口
start.py                   跨平台统一本地启动入口
.agents/notes/             ADR 理由、提案和生命周期规范
.github/                   CI、CODEOWNERS、Issue/PR 模板
app/main.py                单个 FastAPI 应用入口
app/common/                配置与 SQLite 连接
app/m1/                    G1：座位搜索与预约
app/m2/                    G2：整教室申请与审批
app/m3/                    G3：报修工单
app/d/                     公共子域：auth、audit、spaces
web/templates/             HTML 页面
web/assets/                CSS 与必要的原生 JavaScript
database/                  正式迁移和独立种子脚本
scripts/                   本地与 CI 共用检查入口
tests/                     基础设施及各模块行为测试
docs/                      需求、架构、任务规格和协作材料
```

三组路由和公共依赖见 [可交互项目逻辑图](docs/diagrams/project-logic.html)，可下载或直接用本地浏览器打开。图展示首轮目标与分工，实际交付状态以需求基线为准；[图源及验收说明](docs/diagrams/README.md) 随仓库保存。

## 参与开发

先读 [AGENTS.md](AGENTS.md) 和 [架构及分工](docs/architecture.md)。用 Issue 模板定义任务，在 [specs](docs/specs/README.md) 比较方案，经已有授权或人工确认后实现；提交前由组员审查 diff 和实际验收结果。持久决策使用 [Agent Note 规范](.agents/notes/README.md)，人类入口为 [决策索引](docs/decisions/README.md)。

安装本地的模块 push 检查（每个 clone 一次）：

```powershell
.\.venv\Scripts\python.exe scripts/install_git_hooks.py
```

Mac/Linux 在虚拟环境中执行 `python scripts/install_git_hooks.py`。若仓库已有 `core.hooksPath` 或已启用的 Git hook，安装器会停止并保留原配置；由维护者把现有 hook 与 `.githooks/pre-push` 合并后再调整。Windows 维护者新增或修改 hook 时，用 `git add --chmod=+x .githooks/pre-push` 保留 `100755` 可执行模式，确保 Linux/macOS clone 能运行。使用 `git fetch origin` 更新目标分支后，可先手动检查当前改动：

```powershell
.\.venv\Scripts\python.exe scripts/check_git_policy.py --base origin/main --head HEAD
```

每次 push 只推一个模块组的分支，每个 PR 也最多包含一个模块组。全局 `infra` 变更可独立推送，或随一个模块组配合；共享 D 根目录单独按 `d` 范围推送。分支、提交标题和 PR 标题均要遵守 [单模块推送规则与 Conventional Commit 格式](docs/specs/001-module-scoped-git.md)。共享契约和跨模块功能先拆分为单独的组内 PR；不要在同一次 push 中合并多个模块的实现。

[AI 协作说明](docs/ai-collaboration.md) 规定职责和证据；[工程伦理记录](docs/ethics-log.md) 只记录真实发生的事项；[发布流程](docs/release-process.md) 说明测试自动部署、生产审批及故障回退。

CI 工作流已随仓库维护，具体运行结果见对应提交和 PR。分支保护、真实组员 CODEOWNERS 映射和服务器环境仍需负责人核实配置。本轮不部署生产环境，长期任务继续保留在需求清单中。
