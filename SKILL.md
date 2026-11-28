---
name: aistudio-bridge
description: >-
  AI Studio <-> 本地代码仓库跨端桥接 CLI（aisb / aistudio-bridge）。
  用于把代码或 diff 打包到 Google Drive AI-Projects/<project>/bundle/ 喂给 AI Studio 网页端做需求设计/代码审阅，
  并从 Google Drive 的 Google AI Studio 目录自动拉取方案/审阅结论到 specs/ 目录供本地 Agent 核验施工与上线。
---

# AI Studio Bridge（通用 Agent Harness 协同规范）

- **全局命令**：`aisb`（等价于 `aistudio-bridge`）
- **云盘总线**：`$env:AISTUDIO_DRIVE_ROOT\AI-Projects\<project>\`（严禁混用其他个人 Google 账号云盘）
- **核心子目录**：
  - `CONTEXT.md` / `STATUS.md`：项目架构与最新进度
  - `bundle/`：喂给 AI Studio 的纯净源码包与增量 diff 包（自动过滤密钥与二进制）
  - `specs/`：从 AI Studio 拉回的开发文档、架构方案、审阅结论

## 标准 6 步闭环命令
1. **初始化/绑定新仓库**：`aisb init <project-slug> --repo "<本地仓库路径>"`
2. **打包代码喂给 AI Studio**：`aisb sync --repo "<本地仓库路径>"`（或单包 `aisb pack --repo "<路径>" --git-ref origin/main --out 00-context.md --include src docs`）
3. **查看 AI Studio 最近保存对话**：`aisb list-chats --limit 10`
4. **拉取需求/设计文档到 `specs/`**：`aisb pull --repo "<路径>" --chat 1 --out spec-feature.md`
5. **施工完回传代码 + diff 给 AI Studio 审阅**：导出 `git diff origin/main > "$env:AISTUDIO_DRIVE_ROOT\AI-Projects\<project>\bundle\00-review-diff.md"` 并运行 `aisb pack` / `aisb sync`
6. **拉取 AI Studio 审阅结论**：`aisb pull --repo "<路径>" --chat 1 --out review-verdict.md` → 核验无阻断项后部署上线。

## 安全与质量铁律
- 严禁上传 `.env*`、私钥、Token、密码、生产数据库；
- 读完 `specs/*.md` 后必须对照本地真实源码逐行核验文件路径与符号名，防止网页模型幻觉；
- 若在 AI Studio 开启 Code execution + Extra High Thinking，单包尽量控制在 20万~45万 tokens（<1.3 MB）避免 1M 上下文溢出。
