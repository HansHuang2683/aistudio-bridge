# AI Studio Bridge (`aisb`)

> **跨电脑、智能体无关（Codex / DeepSeek Harness / Claude Code / Cursor / Windsurf / Cline / Antigravity 通用）的 Google AI Studio ↔ 本地代码仓库开发闭环工具。**
>
> 纯 Python 3.10+ 标准库实现（**零第三方依赖**），通过 **Google Drive for Desktop（与网页端 AI Studio 同账号）** 打通：
> **需求讨论 & 架构设计（AI Studio） → 拉取施工文档（`aisb pull`） → 本地智能体核验施工 & 测试 → 打包更新源码 + `git diff` 回传审阅（`aisb pack` / `sync`） → 拉取审阅结论 → 部署上线**。

---

## 新电脑 1 分钟一键部署（Windows）

### 前置条件
1. **Google Drive for Desktop**：登录与网页端 AI Studio 相同的 Google 账号，确认云盘里已出现 `Google AI Studio` 目录（盘符 `G:` / `H:` / `I:` 以及中文 `我的云端硬盘` / 英文 `My Drive` 均自动识别）。
2. **Python 3.10+**（勾选 `Add python.exe to PATH`）与 **Git for Windows**。

### 一键安装命令（PowerShell）

```powershell
git clone https://github.com/HansHuang2683/aistudio-bridge.git "$env:USERPROFILE\aistudio-bridge-repo"
powershell -ExecutionPolicy Bypass -File "$env:USERPROFILE\aistudio-bridge-repo\install_aistudio_bridge.ps1"
```

> 若电脑同时挂载了多个 Google Drive 账号，可显式指定工作云盘根目录防止误判：
> ```powershell
> powershell -ExecutionPolicy Bypass -File "$env:USERPROFILE\aistudio-bridge-repo\install_aistudio_bridge.ps1" -DriveRoot "H:\我的云端硬盘"
> ```
>
> **懒人用法**：直接把本仓库地址或 [`ONE_CLICK_SETUP_AI_STUDIO_BRIDGE.md`](./ONE_CLICK_SETUP_AI_STUDIO_BRIDGE.md) 丢给新电脑上的 **Codex / DeepSeek / Claude Code**，让它替你执行安装并运行 `aisb list-chats` 自检。

安装完成后重开终端，即可在任意目录使用全局命令 **`aisb`**（或 **`aistudio-bridge`**），并已自动为 `~/.codex/skills/`、`~/.claude/skills/`、`~/.gemini/config/skills/` 写入通用 [`SKILL.md`](./SKILL.md)。

---

## 端到端 6 步开发闭环

```text
[1. 打包喂料] 本地 Harness 运行 `aisb sync` / `aisb pack`
       │  生成脱敏源码包 → 云盘 AI-Projects/<项目>/bundle/*.md
       ▼
[2. 需求与设计] 人 + AI Studio 网页端挂载 bundle/*.md 讨论需求、输出施工文档 → 点右上角 Save
       │  自动同步 → 云盘 Google AI Studio/<对话名>
       ▼
[3. 拉取方案] 本地 Harness 运行 `aisb pull` → 自动剥离思考链落盘至 specs/<feature-spec>.md
       │
       ▼
[4. 核验施工] 本地 Harness（Codex / DeepSeek 等）读 specs/ → 对照真实源码防幻觉核验 → 改代码 & 跑全套测试
       │
       ▼
[5. 回传审阅] 本地 Harness 导出 `git diff` + 改动源码包 → 云盘 bundle/ → 喂给 AI Studio 审阅 → 点 Save
       │
       ▼
[6. 审阅上线] 本地 Harness `aisb pull` 拉回审阅结论 → 修复阻断项（如有）→ 通过后部署 / 上线 / 推送主干
```

---

## 仓库文件清单

| 文件 | 说明 |
| --- | --- |
| [`ONE_CLICK_SETUP_AI_STUDIO_BRIDGE.md`](./ONE_CLICK_SETUP_AI_STUDIO_BRIDGE.md) | 完整一键部署手册、4 阶段精确命令速查、可直接复制的 AI Studio + Harness Prompt 模板、`.ai-bridge.json` 多分包配置与 1M 上下文避坑指南 |
| [`install_aistudio_bridge.ps1`](./install_aistudio_bridge.ps1) | Windows 一键安装脚本（自动探测 Google Drive、写入 `AISTUDIO_DRIVE_ROOT`、注册全局 `aisb` 命令、写入多 Harness 技能并自检） |
| [`aistudio_bridge.py`](./aistudio_bridge.py) | 核心桥接 CLI（零依赖 Python 标准库，内置二进制过滤、大文件截断、敏感文件与私钥正则脱敏、真实 Gemini token 估算） |
| [`SKILL.md`](./SKILL.md) | 智能体通用技能说明（Codex / Claude Code / DeepSeek Harness / Antigravity 通用） |

---

## 快速上手命令

```powershell
# 1. 绑定本地仓库（每项目仅 1 次，不污染 Git）
aisb init my-project --repo "D:\work\my-project"

# 2. 打包代码喂给 AI Studio
aisb pack --repo "D:\work\my-project" --git-ref origin/main --out "00-context.md" --include src docs

# 3. 查看 AI Studio 最近保存的对话（纯元数据，秒级零下载）
aisb list-chats --limit 10

# 4. 拉取最新开发文档到 specs/（自动剥离思考链）
aisb pull --repo "D:\work\my-project" --chat 1 --out "spec-feature.md"

# 5. 施工完导出 diff + 改动源码回传 AI Studio 审阅
$CLOUD = "$env:AISTUDIO_DRIVE_ROOT\AI-Projects\my-project\bundle"
git -C "D:\work\my-project" diff origin/main > "$CLOUD\00-review-diff.md"
aisb pack --repo "D:\work\my-project" --out "00-review-changed.md" --include src/changed_file.py

# 6. 拉取 AI Studio 审阅结论并按结论上线
aisb pull --repo "D:\work\my-project" --chat 1 --out "review-verdict.md"
```

更多完整操作与即插即用 Prompt 模板，请直接阅读 [`ONE_CLICK_SETUP_AI_STUDIO_BRIDGE.md`](./ONE_CLICK_SETUP_AI_STUDIO_BRIDGE.md)。
