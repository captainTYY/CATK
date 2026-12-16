# Security Policy / 安全与数据声明

## 数据与离线边界（给同事与信息安全审核）

| 检查项 | CATK 实际行为 |
|---|---|
| **网络连接** | **纯本地离线运行**，程序不会主动发起任何网络请求（仅手动点击帮助菜单外部链接时才由浏览器打开） |
| **遥测 / 自动更新** | **无遥测、无埋点、无后台检查更新** |
| **原始文件修改** | **只读打开**，绝不就地修改用户的日志或 DBC；损坏的 MF4 仅在临时副本中修复 |
| **公式安全性** | 计算信号公式经语法解析与白名单校验执行，**不会**将输入配置作为任意 Python 代码执行 |
| **本地缓存路径** | `%LOCALAPPDATA%\CATK\`（配置与运行日志）、`%TEMP%`（临时解压/Trace 缓存）及用户显式保存目录 |

> 完整磁盘写入清单与数据边界详见仓库文档：[Security and data handling](guide/security-and-data.md)。

## 支持版本

仅最新版本接收安全修复与功能更新：

| 版本 | 支持状态 |
|---|---|
| Latest (`main` / 最新发行版) | ✅ Yes |
| Older | ❌ No |

## 漏洞反馈渠道

如发现安全问题（例如：畸形 `BLF / ASC / MF4 / MDF / CSV / DBC / ARXML / LDF` 输入导致异常执行，或应用在未授权位置残留测量数据副本），请**勿在公开 GitHub Issue 中披露**，更不要附带任何真实项目 DBC 或实车日志。

请通过 GitHub 私密通道提交：
- [CATK Security Advisories](https://github.com/jintaotian460-Tony/CATK/security/advisories)

反馈时请尽量包含：
- 问题描述与潜在影响
- 最小脱敏复现步骤或构造样例（严禁包含任何专有/实车数据）

## 安全范围（Scope）

CATK 从本地文件系统读取测量日志（`BLF / ASC / MF4 / MDF / CSV`）与数据库文件（`DBC / ARXML / LDF`）。主要攻击面为**恶意构造或损坏的输入文件**（包括内含计算信号公式的配置文件），以及应用实际磁盘写入行为与 [Security and data handling](guide/security-and-data.md) 描述不一致的情况。
