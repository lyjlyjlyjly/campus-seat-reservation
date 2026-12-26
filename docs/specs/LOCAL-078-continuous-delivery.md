# LOCAL-078 持续交付方案

范围为 infra，无远端 Issue。用户已授权开发 CD、在 106 临时部署验证并清除该项目。按方案 A 实施。依据为[任务书](../Pj-任务书.md)的交付流水线要求、[计划书](../PJ-计划书.md)第 6 节和[发布安排](../release-process.md)。

106 仅做测试。使用现有非特权用户的 systemd 和独立回环端口，不更改主机的系统包、登录保活策略或其他项目。实施文件补充服务器接收器 `scripts/receive.py` 和用户服务模板。验收增加一项，Given 临时验证完成，When 停服并清理，Then 服务器无本项目进程、监听、服务单元、密钥、归档、数据和安装目录。

## 目标与现状

合入 main 且检查成功后，自动将 M1、M2、M3 和公共层作为一个 FastAPI 应用部署到测试环境。发布负责人选定已验证的 tag，经人工批准后发布到生产。两套环境分开存储数据、凭据和备份，允许短维护窗口。

2026-12-26 核对远端 main 为 `5f1a3e3`，[CI 通过](https://github.com/lyjlyjlyjly/campus-seat-reservation/actions/runs/48290390756)。[工作流](../../.github/workflows/ci.yml)只有 check。GitHub 显示 main 未受保护，环境、仓库级 Actions Secrets 和 tag 均为空。[现有 systemd 模板](../../deploy/systemd/)覆盖后台任务，Web 服务和部署脚本尚缺。实施应从最新 main 开始。

## 候选方案

| 方案 | 前提与代价 | 建议 |
|---|---|---|
| A. GitHub 托管 runner 通过 SSH 传送指定提交的归档，服务器使用 venv、Uvicorn 和 systemd | 需要从 runner 到主机的受控 SSH 通道。可沿用现有迁移和后台任务模板，发布时短暂停写 | 优先，符合课程计划 |
| B. 内网主机用 systemd timer 拉取已批准的发布产物 | 只需出站连接。需另建可信发布清单、校验产物、记录部署结果并防止重复执行 | 仅在课程机无法接收入站连接时考虑，需另行确认 |

## 建议实施顺序

1. **先准备主机。** G3 确认 Linux 发行版、Python、systemd、SSH 可达性和主机公钥。首次由管理员运行 `scripts/bootstrap.sh` 创建账户、目录和服务。以同机为例，test/prod 分别使用回环端口 18080/18081、独立系统账户、密钥、服务实例、配置和数据目录。端口只是示例。外部访问使用不同主机名，避免同域不同端口共用登录 Cookie。公开访问前与 G2 确认 HTTPS、Secure Cookie 和首批账号初始化方式。
2. **先跑通测试发布。** 保留现有 check。仅 `push` 到 `refs/heads/main` 且 `needs: check` 成功时运行 deploy-test。用已检查的完整 SHA 归档，包含 app、web、database 和依赖清单，通过 SSH 上传并核对摘要。部署前复核 SHA 仍为 main 头，旧运行不得覆盖新版本。PR、其他分支和普通手动检查均不能发布。
3. **再接生产审批。** G2 从 main 手动运行工作流，输入形如 `v1.0.0` 的 tag。无密钥的准备步骤严格校验格式、解析到完整提交、确认在 main 历史内且该 SHA 有成功的测试部署记录。针对该 SHA 重跑检查，列出 tag、SHA、变更和迁移范围供评审。deploy-prod 绑定 production 环境，批准后复核 tag 未移动，仅部署已批准的 SHA。手动运行本身不算批准。保留原有只检查模式。
4. **配置仓库。** main 要求 PR、评审和必需检查 check，限制发布标签改写。预建 test 和 production 两个 [GitHub Environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)，部署分支都明确限定 main，production 配置 Required reviewers，建议禁止自审和管理员绕过。每个环境单独保存 SSH 私钥和已核实的 known_hosts，配置目标主机、用户和端口。仅部署 job 获取对应环境凭据。远端账户只允许操作本环境，禁止以 root 执行上传的项目代码。启用自动发布前核实这些设置。
5. **处理并发。** 将当前工作流顶层的取消策略移到普通检查 job，手动生产检查单独分组。按环境设置[部署并发组](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)，不取消正在部署的任务。服务器按环境加锁，保证手动恢复与流水线互斥。生产同一时间只安排一次审批和发布。

## 主机端发布与失败处理

- 每个环境保留 `releases/<sha>/`、对应虚拟环境和 `current` 链接。SQLite 固定在版本目录外，例如 `/var/lib/campus-seat/test/campus.sqlite3`，由 `CAMPUS_DATABASE_PATH` 指定。先准备候选目录、安装依赖并检查配置，失败时不打断旧服务。
- `CAMPUS_VERSION` 由发布流程写入，测试用完整 SHA，生产用 tag 加完整 SHA。`CAMPUS_M1_BASE_URL` 必须指向本环境的 HTTP 回环地址和端口。为每个环境分别生成并持久保存 `CAMPUS_M1_CHECK_IN_SECRET`、`CAMPUS_M1_INTERNAL_TOKEN`、`CAMPUS_M1_MAINTENANCE_TOKEN`，三者不同且各至少 32 字节。不要调用本地演示启动脚本。
- 进入维护窗口，暂停本环境已启用的 M2/M3 timer，等待在途任务结束，停 M1 watch 和 Web。用 Python SQLite backup 接口备份并做完整性检查，记录原 SHA、schema 和备份位置。首次空库单独记录，已有环境缺库应中止。用候选版本执行 `python -m app.bootstrap`，默认不执行演示种子。逐个迁移独立提交，后续迁移失败时须重新读取实际版本。
- 迁移成功后原子切换 current，启动 Web。限时重试，要求 `/health` 返回 200、数据库正常且 schema_version 等于该发布包的迁移目标，`/version` 精确匹配目标版本。再检查三组页面与静态资源，恢复此前启用的后台任务并确认状态，最后开放流量。记录环境、操作者、审批、版本、时间和验证结果。测试环境另用受控账号验收预约、审批占用和报修占用。
- 切换失败时保持发布失败状态。确认旧代码兼容当前库后才能切回旧目录和虚拟环境并复查。若数据库版本超出旧包迁移范围，旧版初始化器会拒绝运行。兼容性不明时保持停写，保留现场，由负责人评估新增数据并批准恢复或向前修复。先恢复到独立文件并校验，再离线切换，避免混用 WAL 文件。禁止自动用旧备份覆盖生产库。

## 预计文件与验收

拟按两步交付。首步涉及 `scripts/bootstrap.sh`、`scripts/deploy.sh`、`deploy/systemd/`、`.github/workflows/ci.yml`、部署测试及 `docs/ci.md`。第二步增加 tag 校验、审批和回退演练，更新 `docs/release-process.md` 与 `docs/requirements.md`。GitHub 设置、真实主机和发布窗口另行记录。业务接口、账号管理和 schema 变更不在本提案内。

| Given | When | Then |
|---|---|---|
| PR、非 main 推送或失败的检查 | 工作流结束 | 无部署，拿不到环境 SSH 密钥 |
| main 检查通过 | 自动部署 test | 三个模块来自同一 SHA，版本和库版本正确，生产数据不变 |
| 两次合并接近发生 | 前一次已开始迁移 | 迁移不中断，最终运行最新通过部署的版本，旧任务不能降级 |
| tag 无验证记录、被移动或未批准 | 请求生产发布 | 不更新生产，记录拒绝原因 |
| 已批准的版本 | 发布及演练回退 | 能追溯到提交，核验后台任务与业务数据，记录恢复时间和结果 |
| 备份失败、部分迁移成功或版本探测错误 | 执行失败处理 | 不误报成功，不自动覆盖生产数据，记录恢复依据 |

## 调研时的本地验证

在 Windows 临时副本上用 main 的代码运行 `tests/test_app.py` 和 `tests/test_bootstrap.py`，34 项通过，2 条依赖弃用警告。另用 TestClient 和临时 SQLite 验证缺库返回 503、V13 和 V14 均可返回 200、V13 升 V14 后重复迁移成功、版本值与注入的 SHA 一致、三组入口及样式可访问。未执行种子时账号数为 0。V13 备份恢复到独立副本后版本与完整性检查通过。未在 Linux 主机运行 systemd、SSH 部署或真实生产回滚。

## 实施与联调结果

2026-12-26 采用方案 A。主机使用用户级 systemd 和 Python 3.12，路径与启用条件以[操作手册](../release-process.md)为准。安装器检查系统前提，管理员负责系统软件与用户保活。生产提交的测试证据取自 main 对应 SHA 的成功 deploy-test job。当前仍待人工验收。

| 试验 | 实测结果 |
|---|---|
| 本地 CI | Windows Python 3.10，766 项通过，2 条依赖弃用警告。新增测试覆盖真实 HTTP 探测、SQLite WAL 备份、归档拒绝和环境限制 |
| 106 首装 | 独立用户服务目录，回环端口 28471。重复安装两次，部署 `5f1a3e3`，V14 未写入种子。Web、M1 watch 和两个 timer 运行，M2、M3 单次执行均返回 0 |
| 注入故障 | 临时归档排除 CSS，探测返回 404，命令按预期失败。自动切回 `5f1a3e3`，四个单元恢复，未修改仓库业务代码 |
| GitHub 托管 runner | 在独立 infra 分支临时使用受限测试环境，[运行 51958638343](https://github.com/lyjlyjlyjly/campus-seat-reservation/actions/runs/51958638343) 的 check、deploy-test 成功，deploy-prod 跳过。主机复核 `/version` 为 `22065eb8909877270b5cd4b36c3b19dd0c138516`，`/health` 为 ok、schema 14。两份备份分别恢复到内存且完整性检查通过 |
| 清理 | 已恢复 main 触发条件，删除 GitHub 临时环境及环境凭据。106 的临时授权已撤销，授权文件摘要与原值一致。服务、定时器、安装目录、虚拟环境、配置、库、备份与临时目录均移除，端口不再监听。未改动主机的系统日志或保活设置 |

常驻安装增加了用户保活检查。106 未开启保活，确认常驻安装在写入前被拒绝。未合入 main，未配置长期发布目标，未发布生产，未执行跨 schema 生产恢复及真实账号业务验收。
