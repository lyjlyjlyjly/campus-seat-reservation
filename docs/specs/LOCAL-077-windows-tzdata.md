# LOCAL-077：Windows 时区数据依赖

状态：用户在新的 Windows 虚拟环境复现 `ZoneInfoNotFoundError: Asia/Shanghai`，授权将时区包加入 requirements；仅在 test 副本实施。责任组：infra。

## 范围与方案

应用使用 Python `zoneinfo`，而 Windows 环境通常没有系统 IANA 时区数据。现有 requirements 未列出 `tzdata`，新环境启动时可能失败。

- 方案 A：要求每位 Windows 用户手工安装 `tzdata`。无法保证重新安装后的可复现性；不采用。
- 方案 B：为 Windows 安装条件化固定版本的 `tzdata`。沿用已有依赖安装命令；采用。

仅修改 `requirements.txt`，不修改业务代码、数据库或演示数据。

## 验收

- Given 新 Windows 虚拟环境，When 安装 requirements，Then `ZoneInfo("Asia/Shanghai")` 可加载。
- Given 非 Windows 环境，When 安装 requirements，Then条件标记不额外安装该包。