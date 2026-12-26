# 发布与回退

[工作流](../.github/workflows/ci.yml)按一个 FastAPI 应用发布 M1、M2、M3 和公共层。每个环境有独立的 Linux 用户、SSH 密钥、服务、端口、SQLite 和备份。[LOCAL-078](specs/LOCAL-078-continuous-delivery.md)记录实际验证范围。临时联调环境已撤销，常驻环境需先完成以下配置。没有可用目标时，main 的部署会明确失败。

## G3 首次安装

1. 准备可由 GitHub 托管 runner 经 SSH 到达的 Ubuntu 主机。验证基线为 Ubuntu 24.04、Python 3.12、venv、systemd 用户管理器、flock 和可访问的 Python 包源。脚本只用现有系统工具和隔离虚拟环境。分别为 test 和 production 准备无 sudo 权限的服务用户。管理员为各用户启用 `loginctl enable-linger 用户名`，核实 `loginctl show-user 用户名 -p Linger` 为 yes。
2. 在对应用户的受信任仓库副本中执行以下命令之一。端口仅为示例。最后一项是经业务确认的 M2 审批时限（小时），示例为 48，省略时只安装 Web。提供该值会一起安装 M1 每 30 秒轮询、M2 和 M3 每 5 分钟扫描。不要再对同一数据库启动其他定时任务。

   ```bash
   bash scripts/bootstrap.sh test 18080 48
   bash scripts/bootstrap.sh production 18081 48
   ```

3. [安装脚本](../scripts/bootstrap.sh)写入 `~/.config/systemd/user/` 下的服务和 `~/.local/share/campus-seat-<环境>/` 下的接收器与 app.env。重复执行同一命令不轮换密钥。变更端口和定时策略需单独安排维护。升级接收器或服务模板时重新执行安装命令。仅短期 test 联调可设 `CAMPUS_EPHEMERAL_TEST=1`，此时最后一个登录会话关闭后服务可能停止。
4. 使用专用部署密钥。test 用户可将以下限制作为公钥行的前缀，production 用户将路径中的 test 改为 production。请使用实际绝对路径。部署密钥能下发可执行代码，必须隔离部署账户。

   ```text
   restrict,command="/home/服务用户/.local/share/campus-seat-test/receive.py --forced"
   ```

5. 服务只监听回环。上线前配置受控入口、不同主机名和 HTTPS，与 G2 确认 Secure Cookie、初始账号及基础数据。不要向公网开放演示账号。部署不运行 `--seed`，空库只迁移不会创建可登录用户。

## 仓库设置与发布

- 负责人设置 main 必须通过 PR、评审及 check，保护发布标签。预建 test、production 两个 GitHub Environments，部署分支均明确限定 main。production 配置 Required reviewers，禁止自审和管理员绕过。工作流不会代替管理员设置这些规则。
- 两个环境分别配置 Secrets。填入 `DEPLOY_TARGET`（用户@主机）、`DEPLOY_PORT`（SSH 端口，默认 22）、`DEPLOY_KEY`（专用私钥）和 `DEPLOY_KNOWN_HOSTS`（通过可信渠道核验过的完整 known_hosts 行，非默认端口用 [主机]:端口）。应用内部密钥仅保存在服务器 app.env。
- 合并 main 后，check 通过才运行 deploy-test。工作流复核 main 最新提交，[部署客户端](../scripts/deploy.sh)从指定提交归档 app、web、database 和 requirements.txt，发送给[接收器](../scripts/receive.py)。接收器校验摘要，独占本环境锁，在 releases 下创建独立虚拟环境，停写后备份、迁移、切换 current、重启并核验。发布期间三组暂停该环境的写入和集成测试，避免在维护窗口误报。
- G2 发布负责人选择曾在 main 成功完成 deploy-test 的提交，按仓库规则单独推送 `vX.Y.Z` 标签并记录变更。在 Actions → CI → Run workflow 选择 main 并填写 release_tag。留空时仅运行检查。[候选检查](../scripts/release.sh)核对审批配置、提交归属和对应测试部署记录，复测该 SHA。审批人核对运行摘要中的标签、SHA、迁移、发布窗口和备份安排后批准。部署前再核对标签指向，拒绝移动后的标签。
- 版本验收要求 `/health` 的数据库状态正常且 schema_version 与迁移数一致，`/version` 为完整 SHA 或 `标签+完整SHA`。脚本也检查三组入口与 CSS。随后使用受控账号验收预约、审批和报修链路，记录运行链接、审批人、时间、变更和结果。

## 故障处理与回退

以下示例用于 test 用户。生产排查时将 test 改为 production，并使用实际回环端口。

```bash
systemctl --user status campus-seat-test-web.service
systemctl --user list-timers 'campus-seat-test-*'
journalctl --user -u campus-seat-test-web.service -n 80
curl -fsS http://127.0.0.1:18080/health
curl -fsS http://127.0.0.1:18080/version
```

- 安装依赖失败不打断当前版本。已有库在迁移前用 SQLite backup 保存到 backups，并检查完整性。切换失败且数据库版本仍与上一版一致时，脚本切回上次的代码和虚拟环境，重新验活，流水线仍报失败。保持已提交迁移不变，并在评审时确认同一 schema 下的数据语义可兼容。
- 已发布的生产版本要回退时，重新发起上一个通过测试部署的标签并审批。若当前库比旧包支持的版本新，脚本拒绝降级。旧标签必须有成功部署记录。
- 迁移按版本提交，失败可能已部分升级。发现 recovery-required 标记或库版本不匹配时停止自动重试，隔离入口并停掉所有写入者，检查 current、运行日志、库版本、备份及新增数据。由 G2/G3 决定向前修复或恢复，记录可能丢失的写入。经确认后先保留现场，恢复到独立文件，校验完整性与版本，离线切换匹配的代码、库和配置，避免混用 WAL 文件。完成复核后由负责人解除标记、重新启动和验收。脚本从不自动用备份覆盖线上库。
- 定期核查磁盘、备份保留期和异机副本。每次发布会保留独立版本目录和已有库的备份，清理前确认 current、回退版本及恢复所需数据都在保留范围内。
