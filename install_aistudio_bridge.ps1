<#
.SYNOPSIS
  One-click Windows installer for AI Studio <-> Local Agent Harness Bridge (Codex / DeepSeek / Claude Code / Antigravity / any CLI).
.DESCRIPTION
  Auto-detects your Google Drive root (any drive letter, Chinese "我的云端硬盘" or English "My Drive"),
  installs `aistudio_bridge.py` locally, registers `aisb` / `aistudio-bridge` in PATH, sets `AISTUDIO_DRIVE_ROOT`,
  and installs universal skill/instruction files for Codex, Claude/DeepSeek harnesses, and Antigravity.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File "H:\我的云端硬盘\AI-Projects\_aistudio-bridge-kit\install_aistudio_bridge.ps1"
#>
param(
    [string]$DriveRoot = "",
    [switch]$SkipPath
)

$ErrorActionPreference = "Stop"

function Find-GoogleDriveRoot {
    param([string]$Override)
    if ($Override -and (Test-Path $Override)) {
        return (Resolve-Path $Override).Path
    }
    # Prefer the drive where this installer itself resides (avoids picking a personal account drive by mistake)
    $selfPath = $PSScriptRoot
    foreach ($candidateName in @("我的云端硬盘", "My Drive")) {
        if ($selfPath -match "^([A-Z]:\\$([regex]::Escape($candidateName)))") {
            $root = $Matches[1]
            if (Test-Path (Join-Path $root "Google AI Studio")) { return $root }
            if (Test-Path (Join-Path $root "AI-Projects")) { return $root }
        }
    }
    # Fallback: scan D:..Z: for a Google Drive containing BOTH AI-Projects and Google AI Studio
    $letters = [char[]](68..90)
    foreach ($ch in $letters) {
        foreach ($sub in @("我的云端硬盘", "My Drive")) {
            $root = "${ch}:\$sub"
            if ((Test-Path (Join-Path $root "AI-Projects")) -and (Test-Path (Join-Path $root "Google AI Studio"))) {
                return $root
            }
        }
    }
    foreach ($ch in $letters) {
        foreach ($sub in @("我的云端硬盘", "My Drive")) {
            $root = "${ch}:\$sub"
            if (Test-Path (Join-Path $root "Google AI Studio")) {
                return $root
            }
        }
    }
    throw "未自动检测到 Google Drive（需已安装 Google Drive for Desktop 并登录 AI Studio 同一账号，且存在 'Google AI Studio' 目录）。请通过 -DriveRoot 'H:\我的云端硬盘' 手动指定。"
}

Write-Host "=== [1/5] 检测环境与 Google Drive 路径 ===" -ForegroundColor Cyan
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "未找到 python，请先安装 Python 3.10+ 并勾选 Add to PATH。" }
Write-Host "Python : $($py.Source) ($(python --version))"

$git = Get-Command git -ErrorAction SilentlyContinue
if ($git) { Write-Host "Git    : $($git.Source)" } else { Write-Warning "未检测到 git（不影响基本打包/拉取，但无法使用 --git-ref origin/main）。" }

$resolvedDrive = Find-GoogleDriveRoot -Override $DriveRoot
Write-Host "Drive  : $resolvedDrive" -ForegroundColor Green

$kitDir = if (Test-Path (Join-Path $PSScriptRoot "aistudio_bridge.py")) {
    $PSScriptRoot
} else {
    Join-Path $resolvedDrive "AI-Projects\_aistudio-bridge-kit"
}
$srcScript = Join-Path $kitDir "aistudio_bridge.py"
if (-not (Test-Path $srcScript)) {
    throw "未找到 $srcScript，请确认 Google 云盘已同步 AI-Projects\_aistudio-bridge-kit 目录。"
}

Write-Host "`n=== [2/5] 安装本地桥接程序与全局 CLI (aisb / aistudio-bridge) ===" -ForegroundColor Cyan
$installRoot = Join-Path $env:USERPROFILE ".aistudio-bridge"
$binDir = Join-Path $env:USERPROFILE ".local\bin"
New-Item -ItemType Directory -Force -Path $installRoot, $binDir | Out-Null

$localScript = Join-Path $installRoot "aistudio_bridge.py"
Copy-Item -Force $srcScript $localScript

# Create lightweight .cmd shims usable from PowerShell, CMD, Codex, DeepSeek, or any harness
$shimContent = "@echo off`r`npython `"$localScript`" %*`r`n"
Set-Content -Path (Join-Path $binDir "aisb.cmd") -Value $shimContent -Encoding ASCII
Set-Content -Path (Join-Path $binDir "aistudio-bridge.cmd") -Value $shimContent -Encoding ASCII

Write-Host "已安装 : $localScript"
Write-Host "快捷命令: aisb / aistudio-bridge -> $binDir"

Write-Host "`n=== [3/5] 写入用户环境变量 AISTUDIO_DRIVE_ROOT 与 PATH ===" -ForegroundColor Cyan
[Environment]::SetEnvironmentVariable("AISTUDIO_DRIVE_ROOT", $resolvedDrive, "User")
$env:AISTUDIO_DRIVE_ROOT = $resolvedDrive
Write-Host "AISTUDIO_DRIVE_ROOT = $resolvedDrive"

if (-not $SkipPath) {
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $entries = @($userPath -split ";" | Where-Object { $_ -and $_.Trim() -ne "" })
    if ($entries -notcontains $binDir) {
        $newPath = ($entries + $binDir) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
        $env:Path = "$binDir;$env:Path"
        Write-Host "已将 $binDir 加入用户 PATH（重开终端后全局生效）" -ForegroundColor Green
    } else {
        Write-Host "$binDir 已在用户 PATH 中"
    }
}

Write-Host "`n=== [4/5] 同步通用技能说明到各主流 Agent Harness 目录 ===" -ForegroundColor Cyan
$universalSkill = @"
---
name: aistudio-bridge
description: >-
  AI Studio <-> 本地代码仓库跨端桥接 CLI（aisb / aistudio-bridge）。
  用于把代码或 diff 打包到 Google Drive AI-Projects/<project>/bundle/ 喂给 AI Studio 网页端做需求设计/代码审阅，
  并从 Google Drive 的 Google AI Studio 目录自动拉取方案/审阅结论到 specs/ 目录供本地 Agent 核验施工与上线。
---

# AI Studio Bridge（通用 Agent Harness 协同规范）

- **全局命令**：`aisb`（等价于 `python "$localScript"`）
- **云盘总线**：`$resolvedDrive\AI-Projects\<project>\`（严禁混用其他个人盘）
- **核心子目录**：
  - `CONTEXT.md` / `STATUS.md`：项目架构与最新进度
  - `bundle/`：喂给 AI Studio 的纯净源码包与增量 diff 包（自动过滤密钥）
  - `specs/`：从 AI Studio 拉回的开发文档、架构方案、审阅意见

## 标准 6 步闭环命令
1. **初始化/绑定新仓库**：`aisb init <project-slug> --repo "<本地仓库路径>"`
2. **打包代码喂给 AI Studio**：`aisb sync --repo "<本地仓库路径>"`（或单包 `aisb pack --repo "<路径>" --git-ref origin/main --out 00-context.md --include src docs`）
3. **查看 AI Studio 最近保存对话**：`aisb list-chats --limit 10`
4. **拉取需求/设计文档到 specs/**：`aisb pull --repo "<路径>" --chat 1 --out spec-feature.md`
5. **施工完回传代码 + diff 给 AI Studio 审阅**：重新运行 `aisb sync`（或 `git diff > "$resolvedDrive\AI-Projects\<project>\bundle\00-review-diff.md"`）
6. **拉取 AI Studio 审阅结论**：`aisb pull --repo "<路径>" --chat 1 --out review-result.md` → 核验无阻断项后部署上线。

## 铁律
- 严禁上传 `.env*`、私钥、Token、生产数据库；
- 读完 `specs/*.md` 后必须对照本地真实源码逐行核验，防止网页模型幻觉。
"@

$skillTargets = @(
    (Join-Path $env:USERPROFILE ".codex\skills\aistudio-bridge\SKILL.md"),
    (Join-Path $env:USERPROFILE ".claude\skills\aistudio-bridge\SKILL.md"),
    (Join-Path $env:USERPROFILE ".gemini\config\skills\aistudio-bridge\SKILL.md")
)
foreach ($t in $skillTargets) {
    New-Item -ItemType Directory -Force -Path (Split-Path $t -Parent) | Out-Null
    Set-Content -Path $t -Value $universalSkill -Encoding UTF8
    Write-Host "已写入技能: $t"
}

Write-Host "`n=== [5/5] 自检连通性（读取 AI Studio 最新 5 条对话元数据） ===" -ForegroundColor Cyan
& python $localScript list-chats --limit 5
Write-Host "`n✅ AI Studio Bridge 一键部署完成！任意新终端/Codex/DeepSeek 可直接运行 `aisb status` 或 `aisb list-chats`。" -ForegroundColor Green
