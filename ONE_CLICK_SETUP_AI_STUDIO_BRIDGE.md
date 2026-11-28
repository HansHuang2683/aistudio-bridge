# 一键部署指南：AI Studio ↔ 本地任意智能体 Harness 跨端开发闭环

> **适用对象**：任意一台新的 Windows 电脑 + 任意本地编程智能体及其 Harness（**Codex CLI/Desktop、DeepSeek Harness / OpenCode、Claude Code、Cursor、Windsurf、Cline、Antigravity** 等），**不绑定特定 IDE 或单一 Agent**。
>
> **核心理念**：把「长上下文需求讨论、方案设计、全量代码审阅」交给 **AI Studio 网页端**（每天重置大额度 + 1M 上下文）；把「本地文件修改、跑测试、构建打包、部署上线」交给 **本地智能体 Harness**；中间用 **Google Drive（与 AI Studio 同号云盘）+ 纯 Python 零依赖脚本 `aistudio_bridge.py`** 彻底打通。

---

## 一、端到端 6 步协同闭环总览

```text
[1. 打包喂料] 本地 Harness 运行 `aisb sync` / `aisb pack`
       │  生成脱敏源码包 → 云盘 AI-Projects/<项目>/bundle/*.md
       ▼
[2. 需求与设计] 人 + AI Studio 网页端挂载 bundle/*.md 讨论需求、输出完整开发文档 → 点右上角 Save
       │  自动同步 → 云盘 Google AI Studio/<对话名>
       ▼
[3. 拉取方案] 本地 Harness 运行 `aisb pull` → 自动剥离思考链落盘至 specs/<feature-spec>.md
       │
       ▼
[4. 核验施工] 本地 Harness（Codex / DeepSeek 等）读 specs/ → 对照真实源码防幻觉核验 → 改代码 & 跑全套测试
       │
       ▼
[5. 回传审阅] 本地 Harness 打包更新后源码 + `git diff` → 云盘 bundle/ → 喂给 AI Studio 做深度 Code Review → 点 Save
       │
       ▼
[6. 审阅上线] 本地 Harness `aisb pull` 拉回审阅结论 → 修复阻断项（如有）→ 通过后执行部署 / 上线 / 推送 main
```

---

## 二、新电脑 3 分钟一键部署（从零到跑通）

### 第 1 步：装好 3 个基础前提
1. **Google Drive for Desktop（谷歌云端硬盘桌面版）**：登录与网页端 AI Studio 相同的 Google 账号，确认云盘已挂载（盘符可能是 `H:`、`G:` 等，中英文路径 `我的云端硬盘` / `My Drive` 均自动兼容），并存在 `Google AI Studio` 目录。
2. **Python 3.10+**（安装时勾选 `Add python.exe to PATH`；桥接脚本**零第三方依赖**，无需 `pip install`）。
3. **Git for Windows**（可选但强烈推荐，支持 `--git-ref origin/main` 直接从主干打包，不受脏工作区影响）。

### 第 2 步：运行一键安装脚本（任选其一）

**方式 A：从 GitHub 克隆安装（任意新电脑零前置）**
```powershell
git clone https://github.com/HansHuang2683/aistudio-bridge.git "$env:USERPROFILE\aistudio-bridge-repo"
powershell -ExecutionPolicy Bypass -File "$env:USERPROFILE\aistudio-bridge-repo\install_aistudio_bridge.ps1"
```

**方式 B：直接从同步好的 Google 云盘安装**（把 `H:` 换成新电脑上的云盘盘符，英文系统将 `我的云端硬盘` 换成 `My Drive`）
```powershell
powershell -ExecutionPolicy Bypass -File "H:\我的云端硬盘\AI-Projects\_aistudio-bridge-kit\install_aistudio_bridge.ps1"
```

> **多云盘显式指定**：若同机登录了多个 Google 账号，务必加上 `-DriveRoot "H:\我的云端硬盘"` 锁死目标工作盘。
> **免手敲用法**：直接把本文件或上面两行命令贴给新电脑上的 **Codex / DeepSeek / Claude Code**，说「帮我执行安装并确认 `aisb list-chats` 输出正常」即可！

**安装脚本会自动完成 5 件事**：
1. 自动识别目标云盘盘符，写入系统用户环境变量 `AISTUDIO_DRIVE_ROOT`；
2. 将 `aistudio_bridge.py` 复制到 `%USERPROFILE%\.aistudio-bridge\aistudio_bridge.py`；
3. 在 `%USERPROFILE%\.local\bin\` 生成全局命令 **`aisb`** 与 **`aistudio-bridge`** 并写入用户 `PATH`；
4. 自动把通用技能说明写入主流 Harness 目录（`~/.codex/skills/`、`~/.claude/skills/`、`~/.gemini/config/skills/`）；
5. 自动执行 `list-chats --limit 5` 自检连通性。

### 第 3 步：绑定本机任意项目仓库（每项目仅需 1 次）

重开终端（使 `aisb` 生效），在你的代码仓库根目录执行：

```powershell
# 1. 初始化云盘总线目录并生成本地 .ai-bridge.json（自动写入 .git/info/exclude，不污染 Git）
aisb init my-project --repo "D:\work\my-project"

# 2. 立刻打第一份上下文包到云盘 AI-Projects/my-project/bundle/
aisb pack --repo "D:\work\my-project" --out "00-context.md"
```

> **如果新电脑上是拉取云盘里已有的老项目**：
> 只需运行一次 `aisb init <已有项目名> --repo "<新电脑上的本地仓库路径>"` 重新绑定本地路径，云盘里已有的 `CONTEXT.md`、`STATUS.md`、`specs/` 会直接复用不覆盖！

---

## 三、全闭环标准操作命令（本地 Harness 通用速查）

### 阶段 A：需求讨论前喂料（本地 → AI Studio）
```powershell
# 常规一键刷新（按 .ai-bridge.json 的 profiles 自动分包）
aisb sync --repo "<仓库路径>"

# 按需精准打单包（推荐单包控制在 20万~45万 tokens，给 AI Studio 留足推理与 Code Execution 空间）
aisb pack --repo "<仓库路径>" --git-ref origin/main --out "00-feature-context.md" --include src docs
```
*在 AI Studio 网页端：点击 `+` →「从 Google 云端硬盘添加」→ 选 `AI-Projects/<项目>/bundle/*.md` → 讨论定方案 → **点击右上角 `Save`**。*

### 阶段 B：拉取开发文档并施工（AI Studio → 本地 Harness）
```powershell
# 1. 查看最新保存的 AI Studio 对话列表（纯元数据，秒级零下载）
aisb list-chats --limit 10

# 2. 拉取第 1 条（最新）对话的开发文档到 specs/（自动剥离思考链）
aisb pull --repo "<仓库路径>" --chat 1 --out "spec-20261129-feature.md"

# （若需保留多轮问答完整上下文，加 --all-turns）
aisb pull --repo "<仓库路径>" --chat 1 --all-turns --out "spec-full-discussion.md"
```
*本地 Harness（Codex / DeepSeek 等）读取 `$env:AISTUDIO_DRIVE_ROOT\AI-Projects\<项目>\specs\spec-20261129-feature.md`，对照真实源码逐条核验后施工并跑测试。*

### 阶段 C：施工完回传代码 + Diff 给 AI Studio 审阅（本地 → AI Studio）
```powershell
# 方式 1：只把本次改动的增量 Diff + 关键改动文件打包（审阅最精准、token 最省！）
$CLOUD = "$env:AISTUDIO_DRIVE_ROOT\AI-Projects\<项目名>\bundle"
git -C "<仓库路径>" diff origin/main > "$CLOUD\00-review-diff.md"
aisb pack --repo "<仓库路径>" --out "00-review-changed-files.md" --include <改动文件1> <改动文件2>

# 方式 2：整仓刷新分包
aisb sync --repo "<仓库路径>"
```
*在 AI Studio 网页端挂载 `00-review-diff.md` + `00-review-changed-files.md`（可附带之前的 `specs/spec-*.md`）→ 跑完代码审阅 → **点击右上角 `Save`**。*

### 阶段 D：拉取审阅结论并上线（AI Studio → 本地 Harness）
```powershell
aisb list-chats --limit 5
aisb pull --repo "<仓库路径>" --chat 1 --out "review-20261129-verdict.md"
```
*本地 Harness 读取 `specs/review-20261129-verdict.md`：*
- 若结论为 **BLOCK / 需修复**：原地修完阻断项、复测全绿，重复阶段 C 复审（小瑕疵无需二次往返）；
- 若结论为 **APPROVE / 放行**：执行构建打包、受控部署上线并推送主干，顺手更新云盘 `STATUS.md`。

---

## 四、即插即用 Prompt 模板（直接复制）

### 1. 给 AI Studio 网页端的 System Instructions（架构师 + 代码审阅官双模）
```markdown
你是我本地多智能体开发体系（Codex / DeepSeek / 本地 Harness）的上游架构顾问与代码审阅官。你没有本地终端执行权限，你的输出会被自动提取到 `specs/*.md` 供本地编程智能体直接施工或验收。

请严格遵守以下输出规范：
1. **零幻觉原则**：严禁臆造附件中不存在的文件路径、函数名或字段契约；若某关联文件未在本次附件中，请在开头「缺失文件核验清单」中明确标出，提醒本地智能体施工前先 grep 核实。
2. **输出开发文档时**，必须按四段结构输出：
   - 一、需求边界与现状根因（精确到文件路径与符号名）
   - 二、分文件改动清单（含关键边界条件、兼容与异常兜底）
   - 三、风险点与回滚方案
   - 四、可执行的本地验收与单元测试步骤
3. **输出代码审阅结论时**，必须在第一行给出明确判定：`[APPROVE]` / `[APPROVE WITH MINOR NOTES]` / `[BLOCK]`，随后按「P0 阻断缺陷 → P1 建议改进 → 缺失测试覆盖」分级列出精确文件与行号。
4. 若开启了 Code execution，检索大文件时每次仅 print 命中行号与精简片段（<100 行），不要整段打印大文件以免撑爆 1M 上下文。
```

### 2. 给新电脑上任意本地智能体 Harness（Codex / DeepSeek / Claude Code / Cursor 等）的接活指令
```markdown
本机已安装 `aistudio-bridge`（全局命令 `aisb`，云盘目录 `$env:AISTUDIO_DRIVE_ROOT\AI-Projects\`）。请按以下闭环与我的 AI Studio 网页端协作：

1. **领需求**：先运行 `aisb list-chats --limit 5` 或直接读取 `$env:AISTUDIO_DRIVE_ROOT\AI-Projects\<项目名>\specs\` 下最新的方案文档；如我刚在网页端保存，用 `aisb pull --repo "<仓库路径>" --chat 1 --out "<文件名>.md"` 拉取落盘。
2. **防幻觉核验**：动手改代码前，必须逐条对照本仓库真实源码核验方案里的文件路径、符号名和未入包依赖，先修正明显偏差或回归风险再施工。
3. **闭环施工**：在独立干净分支/工作树完成修改、构建与全量单元测试，遇报错原地自修到全绿。
4. **回传审阅**：施工完成后，导出 `git diff` 到 `bundle/00-review-diff.md` 并用 `aisb pack` 打包受影响文件到 `bundle/`，告诉我「已打包到云盘，可喂 AI Studio 审阅」。
5. **按审阅结论收口上线**：我审阅保存后，用 `aisb pull` 拉取审阅报告到 `specs/`；若无阻断项则完成部署/上线/推送并更新 `STATUS.md`。

安全红线：严禁上传 `.env*`、密钥、Token、生产库文件；严禁混用其他 Google 账号云盘。
```

---

## 五、核心安全与提效最佳实践（血泪避坑总结）

1. **控制单包体积（防 AI Studio 1M 上下文爆仓）**：
   - 如果在 AI Studio 里开启了 **Code execution + Extra High Thinking**，单次挂载的 `bundle/*.md` 建议控制在 **20 万～45 万 tokens**（1～1.3 MB 以内），给模型沙盒多轮 Python 检索留出 60 万+ 余量；超过 60 万 tokens 时务必拆成前端包/后端包或关掉 `Code execution`，并把 `Output length` 保持在 `65536`。
2. **多 Profile 自动分包（`.ai-bridge.json` 示例）**：
   在仓库根目录 `.ai-bridge.json` 中配置 `profiles`，一次 `aisb sync` 自动生成多份纯净分包，且默认直读 `origin/main` 不受未提交草稿污染：
   ```json
   {
     "project": "my-project",
     "git_ref": "origin/main",
     "profiles": [
       { "name": "docs", "out": "01-docs.md", "include": ["README.md", "docs"], "max_total_kb": 1500 },
       { "name": "backend", "out": "02-backend.md", "include": ["server", "src"], "exclude": ["*.test.*"], "max_total_kb": 1500 },
       { "name": "frontend", "out": "03-frontend.md", "include": ["web", "frontend"], "exclude": ["*.test.*", "*.min.*"], "max_total_kb": 1500 }
     ]
   }
   ```
3. **绝对脱敏与双号隔离**：
   - `aistudio_bridge.py` 已内置二进制过滤、大文件截断、敏感文件名拦截（`.env*`, `*key*`, `*token*`, `*secret*`, `*密码*`）和私钥正则扫描（`PRIVATE KEY` / `sk-*` / `AIza*` / `ghp_*`）；
   - 如果同一台电脑同时登录了工作号和生活号 Google Drive，务必通过 `AISTUDIO_DRIVE_ROOT` 锁死工作号盘符，严禁混写。
4. **双通道备份（GitHub + Google 云盘）**：
   - 以后换任何一台 Windows 电脑，无论先登 Google Drive 还是先 `git clone`，3 分钟内都能让全套 `AI Studio ↔ 本地任意智能体 Harness` 研发闭环直接上线！
