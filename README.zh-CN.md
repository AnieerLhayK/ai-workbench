# ai-workbench

主要帮助个人工作的辅助工具与成果集合。能力有限，不保证其他机器上的普适可用性。
0.5 版提供 **muti-ai** 原生 Qt 窗口：独立的 Commander/Hermes 控制开关、
Codex 与 Claude Code 项目终端入口，以及显式模拟演示。Workspace 保持源码权威。

## CI 修复

在 muti-ai 点击 **CI 修复**，打开独立原生面板。配置 GitHub.com 仓库、本地 clone
和测试命令；后台发现失败的 Actions 检查后，由用户逐项点击开始修复。默认 DSH，
可切换 Claude Code、Codex；model 按 agent 分别记忆，也可配置其他原生执行器。

关闭窗口后，独立后台继续监测和处理已开始的修复。每次修复使用独立 clone，
重新核对 PR head，保留原仓库分支，产出本地补丁与独立执行的测试结果。首版不推送、
不创建 PR、不 merge。演示仅使用内存中的合成数据，不调用模型。
原生运行前提、数据目录、自定义执行器回执及已验收范围见 [CI workflow](docs/ci-workflow.md)。

## e-Diary

独立 Qt 应用 **e-Diary** 支持 Markdown／纯文本日记编辑，以及按时期直接查看
开发、工作和个人状态总结。软件打开期间可运行独立周期 loop，通过已有本机
Codex CLI 或受支持的 DeepSeek Harness 生成内容；主题汇报可输出正文、证据、数据、PDF 与有来源的图表。
个人数据与自定义实时写作资源放在源码之外；通用 prose 规范在源码内维护并随发行版携带。本软件不具备脱敏能力。

运行 `python -B scripts/launch_e_diary.py --demo`，或使用
`--config <外部配置.json>`。真实首次使用为空；演示不读取真实资料、不调用 Codex。
存储、导入、周期、配置、安装与验收见 [e-Diary](docs/e-diary.md)。

可选的本人授权个人档案为个人回顾和显式选择的专题材料提供已确认、有来源的背景。
档案正文保留在外部目录；共用 `personal-archive` 命令校验和检索相同数据。

## 个人试验盒

独立桌面入口 **个人试验盒** 提供试验卡片、绑定安装配置的专用 CLI 和内置
Codex 助手。普通更新自动保存；目标调整、标记完成、批量变更与脚本计划由用户
在原生界面审批。按试验恢复对话及实际结果，另有总览对话和五个 `@` 模板。
复用 Codex 管理的 ChatGPT 登录，生成时禁用工具、宿主技能和通用 Shell。
自动离线脚本必须通过原生 Windows 隔离验证，运行环境不兼容时阻止执行。
保留手动编辑和单独确认的人工终端入口，不接 Pi；muti-ai 保持独立入口。

运行 `python -B scripts/launch_experiment_box.py --demo` 查看仅存于内存的示例，
或通过 `--config <外部配置>` 持久使用。正常首次打开为空。
独立配置、桌面安装和验证规则见 [experiment-box](docs/experiment-box.md)。
JSON 接口、审批边界、资料限制和运行环境要求见
[CLI 与助手调用指南](docs/experiment-box-cli.md)。

本公开仓库使用独立投影历史。自有内容采用 [MIT](LICENSE)，依赖保留各自许可。
Issues 开放反馈，不承诺通用支持；外部 PR 先迁回 Workspace 审阅，再由登记发布器
重新生成同步。本次不提供安装包。

配套的 [Frame-for-AI-workspace](https://github.com/AnieerLhayK/Frame-for-AI-workspace)
展示这些工具背后的工作区组织与维护方法，可用来参考自己的 Agent 辅助工作区建设。

[English](README.md)

## 使用

本机桌面入口为 **muti-ai**。同一可滚动窗口依次显示 ChatGPT、Claude、Codex、
Hermes 折叠分类。展开 ChatGPT 查看 Remote Desktop Commander，
展开 Hermes 查看 Hermes Bot，展开 Claude／Codex 查看终端操作。允许同时展开多个分类。
首次展开 ChatGPT、Hermes，之后记住上次选择；收起的标题继续显示状态和错误提示。
分类标题支持 Tab 聚焦和 Enter、Space 操作，折叠不会控制服务。打开窗口读取当前状态，
关闭窗口保留服务及已提交的操作；重复打开唤回现有窗口。
设置按钮选择深色或浅色模式并记住选择，不提供主题切换快捷键。

服务行显示已停止、启动中、运行中、停止中、失败或状态未确认。
等待时只禁用该行开关。进程仍在但连接异常时保持开启，并显示连接提示。
仅检测到 npx 安装进程不代表 Commander 已可用；账户授权由用户在供应方浏览器中完成。
启动失败会显示安全的原因类别和退出码。验证码过期时使用重新开启后打开的新页面；
未知错误不会被直接认定为授权失败，原始账户输出不会写入状态或日志。
存在 HTTP(S) 代理环境变量时，Commander 子进程会启用现代 Node 的环境代理支持，
保留显式 Node 代理设置；不修改全局环境或 Hermes 配置。

### 项目终端

在分类上方选择项目文件夹，首次使用不预选目录；最近十个目录保存在源码外。
Claude／Codex 各提供“新建会话”和“恢复最近会话”，每次明确点击在所选项目目录
打开一个 Windows Terminal 新窗口。派发期间禁用该工具的两个按钮，另一工具仍可操作。
目录已移动或失效时需重新选择。

新建使用 `codex`、`claude`；恢复使用 `codex resume --last`、`claude --continue`，
保留项目过滤。历史、登录、模型、权限及项目指令沿用 CLI 自身设置。工作台不发送任务
或添加权限绕过参数；无历史会话时由 CLI 提示。“已打开终端”仅代表终端派发成功，
不代表 Agent 已就绪；错误与信任、登录提示在终端内呈现。切换项目不影响已提交请求
或已有会话；关闭 muti-ai 保留终端及正在派发的操作。本版不提供终端停止或会话列表。

## 快速开始：模拟模式

使用 Python 3.13+ 与 **PySide6 6.9.2**，依照宿主存储规范在独立环境中安装依赖：

```powershell
python -m pip install '.[dev]'
python -B scripts/launch.py --demo
```

模拟模式无需供应方账户，不打开真实终端或服务。真实控制需要 Windows、已有 Node/npm
与 Hermes 环境；Commander 按需通过 npx 下载 `@latest`，工作台不安装 Hermes。

把[占位配置示例](examples/config.example.json)复制到克隆目录外，将每项替换为本机
绝对路径。数据与凭据均留在外部目录。`pythonw` 必须能使用 PySide6；Hermes 路径
指向其已有运行环境与 profile。可选的 `terminal`、`powershell`、`codex_cli`、
`claude_cli` 指向已有 Windows Terminal、PowerShell 与 CLI 可执行文件或 `.cmd`。
不用的可选字段可省略；缺失只影响对应终端操作，旧版服务配置仍有效。在本目录运行：

```powershell
./scripts/Start-Workbench.ps1 -Config <external-config.json> -PythonExe python
./scripts/Start-Workbench.ps1 -Demo -PythonExe python
```

其他 shell 可设置 PYTHONPATH=src，再运行 `python -B -m ai_workbench --demo`。
真实模式必须提供外部本机配置和已有服务环境，配置缺失不会静默切换模拟。
部署、进程识别和停止语义见[本机控制说明](docs/local-controls.md)。

隐藏桌面入口由 [Install-Local.ps1](scripts/Install-Local.ps1)接收明确的数据、桌面目录
与运行环境路径创建；已有目标会被拒绝，不安装依赖。快捷方式指向源码，因此部署后
保留克隆目录的原路径。Commander 使用[官方浏览器授权流程](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/main/src/remote-device/README.md)。
在聊天客户端启用或选择 Desktop Commander Remote，并授权同一设备；聊天客户端
可用性和供应方权限需分别满足。Hermes 授权沿用现有配置。工作台不读取、复制或重置凭据。

## 维护与验证

入口：[AGENTS.md](AGENTS.md)、[维护契约](shared/maintenance.md)、
[开发工作流](skills/ai-workbench-maintainer/references/development.md)。
使用 pytest 与 QtTest，临时输出必须使用宿主批准的 staging 路径：

```powershell
python -B -m pytest -q -p no:cacheprovider --basetemp <approved-staging-tests> tests
```

GUI 验证检查原生窗口、两个主题、最小尺寸与显示缩放，浏览器检查不适用。
交付证据应区分模拟测试、真实进程启停和客户端端到端连接。

## 本地投影

[内容契约](projection-contract.json)与[生成检查器](scripts/projection.py)
只导出源码、测试、自有资源和可移植维护文档；排除宿主台账、本机配置、
凭据、运行日志及旧入口归档。

```powershell
python -B scripts/projection.py export --destination <empty-staging-directory>
python -B scripts/projection.py check --destination <preview-directory>
```

`PROJECTION_SOURCE.json` 只记录包、相对源码位置和 Workspace 提交，不含私人仓库
地址或机器路径。本地预览可使用 null 提交；公开导出必须标明审阅后的来源提交。
在安装或测试产生构建文件之前，检查新克隆的公开边界：

```powershell
python -B scripts/projection.py check --destination . --require-revision
```

Windows CI 使用 Python 3.13、PySide6 6.9.2 和 Qt offscreen 执行边界检查与模拟测试，
不持有供应方凭据，不启动真实服务。

已有预览通过检查且清单相同时，可用 `export --refresh` 更新。导出目录独立运行
显式模拟模式和测试。分类在可移植 Catalog Module 中登记，不在运行时发现宿主平台。
安装包与 Pi 接入留待后续，Claude Remote Control 不在本版范围。
当前没有 Pi 应用；实际加入后，会在对应应用
文档与本 README 注明上游仓库、用途和适用依赖许可。

## e-Chatter

独立 Windows 角色聊天平台，使用自己的 Codex 登录与本机角色。便携启动、源码构建、诊断与原件只读的修改流程见 [e-Chatter](docs/e-chatter.md)。

## 外部工具（已收录 · 非自有资产）

除工作台自有应用外，`ai-workbench` 通过可移植注册表（[src/ai_workbench/external_tools.json](src/ai_workbench/external_tools.json)）收录独立的外部工具，用于统一发现与可选本机启动，不将其源码纳入工作台自有资产或公开投影。边界与可选宿主配置见 [外部工具契约](docs/external-tools.md)。

- [PaperDesk](https://github.com/AnieerLhayK/PaperDesk)：Windows 桌面 PDF 论文阅读工作台，支持 Zotero 只读导入、双语对照、高亮与 Markdown 笔记。基于 [egg-pikaq/PaperDesk](https://github.com/egg-pikaq/PaperDesk) 独立演进，源码、上游署名与依赖许可保留在其各自仓库。
