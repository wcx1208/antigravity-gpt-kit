<div align="center">

<img src="assets/banner.svg" alt="antigravity-gpt-kit 横幅" width="100%" />

<br />
<br />

[![Release](https://img.shields.io/badge/Version-1.0.0-6366F1.svg)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-38BDF8.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64-0EA5E9.svg)](#环境要求)
[![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB.svg)](#环境要求)
[![Node.js](https://img.shields.io/badge/Node.js-22%2B-339933.svg)](#环境要求)
[![Adapters](https://img.shields.io/badge/Adapters-2.42.0%20%7C%202.43.1-10B981.svg)](#版本兼容矩阵)
[![CI](https://github.com/wcx1208/antigravity-gpt-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/wcx1208/antigravity-gpt-kit/actions/workflows/ci.yml)

[English](README.md) · **简体中文**

*面向 Windows 平台 Antigravity Desktop 的跨版本升级恢复助手、精确渲染器适配器注册表、加固版休眠自动续租守护（含可选 `--monitor-only` 只读模式）与 AI Agent 自维护协议。*

</div>

---

每次 Antigravity Desktop 升级，内嵌界面包都会重编并轮换混淆标识。盲目覆盖旧补丁不仅容易导致登录资格校验失败，还可能触发目录占用死锁或破坏主程序。**`antigravity-gpt-kit` v1.0.0** 将升级后的补丁恢复收敛为一套“先只读检查、再隔离预检、最后授权升级”的防错状态机，提供针对 `2.42.0` 与 `2.43.1` 的精确界面适配器、结构化 `--json` 输出、一键采集新版指纹的 `--fingerprint`、明确的退出码契约（`0 / 2 / 3 / 4 / 5`）、加固的 Windows 计划任务伴随工具（`antigravity-gpt.cjs`），以及开箱即用的 [AGENTS.md](AGENTS.md) 维护规范。

> [!IMPORTANT]
> **升级恢复伴随工具（不支持首次安装）：** 本仓库**不执行首次安装**，也不随仓库分发任何官方闭源程序包或上游发行归档。使用前，本机必须已有经授权安装的上游集成（如 [Ashisork009/antigravity-gpt-sub](https://github.com/Ashisork009/antigravity-gpt-sub)），并保留对应的基线包目录 `%LOCALAPPDATA%\antigravity-gpt-sub\<release>\package`（也可通过 `AGY_GPT_PACKAGES` 指向自定义绝对路径）。上游公版发行包并不保证与本工具所有已审查安装器指纹自动兼容。请始终先运行只读的 `.\AntigravityPatch.cmd --doctor` 核对前提条件。

## 为什么需要 `antigravity-gpt-kit`

| Antigravity 更新后的常见痛点 | 手工重装 / 盲目覆盖 | `antigravity-gpt-kit` v1.0.0 |
| :--- | :--- | :--- |
| 分不清“补丁失效”还是“网络/目录未刷新” | 看到菜单没模型就重装，反复折腾 | `--status`（支持 `--json`）严格区分就绪（`0`）、连接待确认（`4`）与宿主已变更（`5`） |
| 新版界面混淆变量改名（`2.42.0`、`2.43.1`） | 界面异常、历史会话恢复失效或报错 | 按 SHA-256 精确门禁的专用适配器（`adapters/renderer_242.py`、`adapters/renderer_243.py`），支持 `--list-adapters` 与 `node --check` |
| 新版本发布（`2.44+`）排查繁琐 | 手工拆包提取主程序与界面摘要 | 只读 `--fingerprint` 一键输出 PE 版本、嵌入 `main.js` SHA-256 及脱敏 Issue 片段 |
| 测试新版本风险高 | 直接改动线上安装目录 | `--preview` 在隔离临时目录完成构建、Authenticode 签名与请求头自检，对线上零写入 |
| Windows 休眠唤醒后租约过期 | GPT 模型消失，需手动重启 | 加固版 `antigravity-gpt.cjs` 复用已装插件自身 `gate.publishLease` 自动续租（原生恢复即退让），亦可选 `--monitor-only` 纯只读模式 |
| 网页登录卡在 Select plan 与 `WinError 5` 占用 | 漏转发 `x-aicode-account-track` 或 `agy.exe` 句柄锁死 | 内置模拟请求头自检、VS Code `agy.exe` 与 SDK sidecar 排查，拉起前自动清理 `ELECTRON_RUN_AS_NODE` |
| 交给 AI Agent 维护容易误操作 | Agent 乱猜参数或误把 `--restore` 当修复命令 | 提供自包含 [AGENTS.md](AGENTS.md)，全程严格按 `$LASTEXITCODE` 与 `--json` 决策 |

## 升级与验证生命周期

<div align="center">
  <img src="assets/workflow.svg" alt="升级与验证生命周期架构图" width="100%" />
</div>

内部模块架构、确定性界面包构建、双模式伴随工具与安全门禁详见 [docs/architecture.md](docs/architecture.md)。

## 环境要求

| 依赖项 | 要求 | 说明 |
| :--- | :--- | :--- |
| 操作系统 | Windows 10 / 11 x64 | 依赖 Windows PowerShell 5.1、Authenticode 签名校验与任务计划程序 |
| Python | 64 位 Python 3.12 或 3.13 + `psutil` | 通过 `python -m pip install psutil` 安装依赖 |
| Node.js | Node.js 22+（最低 `>=20`） | 用于 `node --check` 界面语法检查与运行 `antigravity-gpt.cjs` |
| 基线包目录 | 已留存的 `<release>\package` | 默认读取 `%LOCALAPPDATA%\antigravity-gpt-sub`，可用 `AGY_GPT_PACKAGES` 指定绝对根目录 |

## 三步快速上手

在仓库根目录打开 Windows PowerShell 5.1，严格按以下顺序执行。

### 第一步：前置依赖与基线自检（`--doctor`）

```powershell
.\AntigravityPatch.cmd --doctor
$LASTEXITCODE
```

`--doctor`（支持 `--doctor --json`）仅检查依赖、宿主安装与基线根目录，不读取本机日志，也不执行第三方代码。缺项时返回 `2`。

### 第二步：只读状态检查（`--status`）

```powershell
.\AntigravityPatch.cmd --status
$LASTEXITCODE
```

请严格依据 `$LASTEXITCODE` 决定下一步：返回 `0` 表示安装与连接均已通过，直接结束；返回 `4` 表示补丁文件正常但连接待确认，请检查登录与订阅状态，**不要重装**；仅当返回 `5`（宿主版本已变化）时进入第三步。平时也可随时运行无锁只读命令 `.\AntigravityPatch.cmd --list-adapters --json` 或 `.\AntigravityPatch.cmd --fingerprint --json`。

### 第三步：隔离预检（`--preview`）与授权升级（`--install`）

```powershell
.\AntigravityPatch.cmd --preview
$LASTEXITCODE
```

只有当 `--preview` 退出码为 `0` 且明确输出 `PREVIEW_ONLY` 时，才代表当前新版已通过安全与适配验证。请先保存全部未保存工作（若同时运行了 VS Code 的 Antigravity 扩展，请完全退出 VS Code），再执行单次授权升级：

```powershell
.\AntigravityPatch.cmd --install
$LASTEXITCODE
```

日常使用也可直接双击无参数的 `AntigravityPatch.cmd`：工具会自动检查版本、列出带编号的计划操作摘要，发现宿主变更时先执行候选预检，再由你确认是否安装（而非临时目录的 `--preview` 预览模式）。

> [!TIP]
> **自定义路径与任务名：** 可通过 `$env:AGY_GPT_PACKAGES = "D:\path\to\packages"`（必须为绝对路径）覆盖默认的 `%LOCALAPPDATA%\antigravity-gpt-sub` 根目录。全部 7 项可选环境变量（`AGY_GPT_PACKAGES`、`AGY_APP_DIR`、`AGY_STATE_DIR`、`AGY_GEMINI_CONFIG_DIR`、`AGY_LAUNCHER_SCRIPT`、`AGY_GPT_LOG`、`AGY_LEASE_TASK`）详见 [docs/architecture.md](docs/architecture.md#environment-variable-overrides)。

## 退出码与 CLI 契约

### 补丁助手（`AntigravityPatch.cmd` / `agy-patch.py` v1.0.0）

`--help`、`--version`、`--list-adapters`、`--fingerprint` 与 `--doctor` 均无需加锁（缺少 `psutil` 也不会阻断帮助/版本/列表/指纹命令；`--doctor` 发现缺 `psutil` 时返回 `2`）。`--json` 仅允许与 `--doctor`、`--status`、`--list-adapters`、`--fingerprint` 搭配（其他组合返回 `2`），且在非零退出时仍会在标准输出返回合法 JSON。

| 退出码 | 含义 | 推荐操作 |
| :---: | :--- | :--- |
| `0` | 执行成功（`--help`、`--version`、`--doctor`、`--list-adapters`、`--fingerprint`、`--status` 且 `ready=True`、`--preview` 输出 `PREVIEW_ONLY` 或当前版本已安装跳过而无 `PREVIEW_ONLY`、`--install` 完成或已安装跳过，或 `--restore` 完成/在确认提示处取消） | `--status` 为 `0` 时无需重装；`--preview` 仅在返回 `0` 且明确见 `PREVIEW_ONLY` 时才可授权执行 `--install` |
| `2` | 参数冲突（含 `--json` 误用）、依赖缺失或防错安全门禁拦截（`--preview` 拒绝未知目标版本、降级、哈希不符、签名未通过、重解析点、未完成事务，或 `--fingerprint` 找不到目标文件） | 立即停止并排查原因，严禁手改收据或绕过校验 |
| `3` | 运行期异常 | 保留现场并记录失败阶段，对照 [docs/troubleshooting.md](docs/troubleshooting.md) 诊断 |
| `4` | 补丁文件已安装，但运行连接或模型目录尚未确认 | **切勿重装**；确认 Antigravity 已启动并登录、订阅已连接，等待下一次模型目录刷新后再查 `--status` |
| `5` | 仅 `--status` 在宿主版本相对已安装收据发生变化时返回（未知目标版本在 `--preview` 阶段拒绝并返回 `2`） | 仅建议运行 `.\AntigravityPatch.cmd --preview` 验证新版兼容性 |

> [!NOTE]
> `--status` 返回 `0` 仅证明文件完整性、租约与语言服务状态及本地模型目录已包含 GPT（`catalogContainsGPT`），**不代表**已发送测试消息或验证模型实际生成回复。

### 休眠续租与只读监控伴随工具（`antigravity-gpt.cjs` v1.0.0）

`antigravity-gpt.cjs` 以当前用户权限管理 Windows 计划任务，提供两种运行模式：

**默认休眠自动续租模式（`install`）：** 应对 Windows 睡眠唤醒后的租约过期问题。仅当 `pluginDisabled === false`、存在已核实的既有 `session`，且本机 `127.0.0.1` 监听端口归属于单一 `Antigravity.exe`（匹配 `session.version`）及其携带 `--cloud_code_endpoint` 的子进程 `language_server.exe` 时，复用已安装插件自身导出的 `gate.publishLease(dir, session, process.pid, hostPid)` 续租；原生续租健康时立刻退让。全程经 `resolveGatePath` 防符号链接与目录逃逸，绝不伪造会话、存储凭据或修改权限。

**可选纯只读监控模式（`install --monitor-only`）：** 严格被动只读监测，绝不调用 `publishLease`，绝不探测本地端口，也不调用宿主进程识别脚本。

退出码 `0` 仅表示命令执行完毕（`status` 返回 `0` 不作为健康证明），`1` 表示命令失败或传入未知参数。

| 命令 | 用途 |
| :--- | :--- |
| `node .\antigravity-gpt.cjs status [--json]` | 查看计划任务、运行模式 `mode`（`renew` / `monitor-only` / `other-script` / `none` / `unknown`）、`monitorOnly` 标志、租约状态与目录缓存（同名非己有任务只读回报 `Other script (<State>)`） |
| `node .\antigravity-gpt.cjs doctor [--json]` | 只读核查 Node.js、状态目录、`gate.mjs` 路径安全、插件状态与计划任务归属 |
| `node .\antigravity-gpt.cjs install [--monitor-only]` | 为当前用户注册并启动计划任务（覆盖前严格校验单动作与完整脚本路径归属，非己有任务或查询异常一律拒绝） |
| `node .\antigravity-gpt.cjs start` | 重新启用并启动归属本脚本的既有计划任务 |
| `node .\antigravity-gpt.cjs stop` | 停止并禁用归属本脚本的既有计划任务 |
| `node .\antigravity-gpt.cjs --help` / `--version` | 输出帮助或版本号 `1.0.0`，不修改任何任务或文件 |

## 版本兼容矩阵

未知宿主版本、跨版本降级与未审查的渲染器摘要会被默认拒绝。运行 `.\AntigravityPatch.cmd --list-adapters` 可随时查看已注册版本及适配器 SHA-256 校验状态。

| Antigravity 宿主版本 | 支持级别 | 渲染器适配器 | 说明 |
| :---: | :--- | :--- | :--- |
| `2.43.1` | 精确适配 | `adapters/renderer_243.py` | 逐项核对混淆标识、推理档位排序、历史会话恢复护栏与多语言 `i18n` 预加载 |
| `2.42.0` | 精确适配 | `adapters/renderer_242.py` | 逐项核对混淆标识、推理档位排序、历史会话恢复护栏与多语言 `i18n` 预加载 |
| `2.41.3` | 仅历史基线 | 无（历史基线） | 界面未重混淆前的历史基线，引入了 `x-aicode-account-track` 请求头转发自检 |
| `2.39` 至 `2.41` | 不保证兼容 | 无 | 不在精确适配器注册表内，仅在存在对应基线时以 `--preview` 实测为准 |
| `2.44+` / 未知版本 | 拒绝放行（`Exit 2`） | 需新增适配器 | 运行 `.\AntigravityPatch.cmd --fingerprint` 一键提取脱敏指纹并提交 [新版适配申请](.github/ISSUE_TEMPLATE/new-antigravity-version.yml)，或按 [CONTRIBUTING.md](CONTRIBUTING.md) 贡献 |

## 实战踩坑与内建防护

| 常见故障现象 | 真实根因 | 本项目的防护与解法 |
| :--- | :--- | :--- |
| 网页登录返回 HTTP 200 却停在 **Select plan** | 旧补丁漏转发 `x-aicode-account-track` 请求头 | 内置模拟数据自检，确认官方头原样透传同时过滤无关请求头 |
| 升级重命名插件目录报 `WinError 5` | VS Code 的 Antigravity 扩展进程 `%USERPROFILE%\.gemini\bin\agy.exe` 持续占用句柄，强杀后约 2 秒内自动拉起 | 升级前保存工作并彻底关闭 VS Code，而非反复强杀子进程 |
| 主程序退出后仍提示目录被占 | SDK sidecar（`Antigravity.exe --import=...sidecar_sdk...`）及其包装进程工作目录滞留插件目录 | 助手先等待清理，授权 `--install` 时仅终止已核实的插件/运行目录残余 sidecar，不擅自结束未知子进程 |
| 启动 Antigravity 立刻退出且退出码为 `9`、无日志 | 父进程（常见于其他 Electron 应用）注入了 `ELECTRON_RUN_AS_NODE=1` 或 `NODE_OPTIONS` | 助手拉起主程序前自动剔除 Electron/Node 注入环境变量并保留系统代理 |
| 升级 `2.42.0` / `2.43.1` 后菜单失灵或文案异常 | 混淆变量名变更叠加异步 `i18n` 加载竞争 | 专用适配器精确锚定 7 处逻辑并内联 `en`、`zh-CN`、`zh-TW` 语言包兜底 |
| Windows 睡眠唤醒后 GPT 消失 | 原生租约在休眠期间过期 | `antigravity-gpt.cjs` 在核实宿主与语言服务后复用插件自身 `gate.publishLease` 恢复续租，原生恢复即退让 |

完整排查步骤请参阅 [docs/troubleshooting.md](docs/troubleshooting.md)。

## AI Agent 维护协议

如果你希望让本地 AI 编程助手在 Antigravity 更新后自动按规程诊断和恢复，直接让它遵循根目录的 [AGENTS.md](AGENTS.md)。该手册规定了完整的 `--doctor --json` -> `--status --json` -> `--fingerprint` / `--preview` -> 授权 `--install` 流程、严禁将 `--restore` 当作修复命令的边界，以及日志与凭据脱敏红线。

## 仓库结构、离线测试与 CI 模板

| 路径 | 职责 |
| :--- | :--- |
| `AntigravityPatch.cmd` | Windows PowerShell 与双击启动入口，准确保留退出码 |
| `agy-patch.py` | 主控脚本（`--doctor`、`--status`、`--list-adapters`、`--fingerprint`、`--preview`、`--install`、`--restore`、`--json`、`--help`、`--version`） |
| `adapters/__init__.py` | 精确版本到适配器注册表、SHA-256 校验与 `extract_main_js_sha256` 指纹提取 |
| `adapters/renderer_242.py`、`adapters/renderer_243.py` | 确定性 `ZIP_STORED` 界面覆盖包生成器（经 `.gitattributes` 强制 LF） |
| `antigravity-gpt.cjs` | 加固版休眠续租与 `--monitor-only` 只读监控计划任务工具 |
| `tests/` | 纯离线 Python `unittest`（29 项）与 Node `node --test`（9 项）套件（绝不触碰真实安装或计划任务） |
| `docs/ci.yml.example` | 开箱可用的 GitHub Actions CI 模板（在 GitHub 网页端或授予 `workflow` 权限后复制到 `.github/workflows/ci.yml` 即可启用） |
| `AGENTS.md`、`CONTRIBUTING.md`、`docs/` | AI 维护手册、新版本适配指南、架构文档与故障排查手册 |

在 Windows PowerShell 5.1 中运行全量离线验收测试：

```powershell
python -B -m py_compile agy-patch.py adapters/__init__.py adapters/renderer_242.py adapters/renderer_243.py tests/test_adapters.py tests/test_patch_cli.py
python -B -m unittest discover -s tests -v
node --check antigravity-gpt.cjs
node --test tests/lease.test.cjs
```

## 安全边界、诚信声明与致谢

**零闭源二进制、零凭据存储：** 本仓库不包含任何 Google 闭源二进制（如 `app.asar`）、上游发行包、令牌、会话凭据或账号信息。运行日志存放在仓库之外（`%LOCALAPPDATA%\antigravity-gpt-sub\logs\antigravity-gpt.log` 或 `AGY_GPT_LOG`）并自动脱敏路径，状态输出省略历史模型记录。

**不做权限绕过与套餐伪造：** 本工具对 Google 官方可执行文件（`Antigravity.exe`、`language_server.exe`）执行 Authenticode 签名校验，仅用合成数据验证 `x-aicode-account-track` 请求头转发过滤，备份复制与 `gate.mjs` 解析均拒绝符号链接/重解析点，计划任务覆盖前严格校验单动作归属；绝不伪造资格字段、绝不伪造套餐、绝不代写未授权权限状态。

**备份隐私与卸载边界：** 每次升级前的 `backup-before-install-*` 备份会留存旧版应用归档、收据、配置、插件、运行文件与界面包（不含聊天记录）。此类备份包含本地配置与运行态数据，请务必仅存本机切勿上传。本工具不承诺全自动回滚；仅在用户明确要求移除 GPT 集成时使用同版本卸载命令 `.\AntigravityPatch.cmd --restore`（切勿当作修复命令）。

**上游致谢与许可证范围：** 本项目是面向 [Ashisork009/antigravity-gpt-sub](https://github.com/Ashisork009/antigravity-gpt-sub) 生态的独立 Windows 跨版本维护与诊断伴随工具。本仓库原创源码采用 [MIT 许可证](LICENSE)，该许可证不覆盖第三方上游组件或闭源桌面程序。
