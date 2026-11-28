#!/usr/bin/env python3
r"""
AI Studio <-> Local Codebase Bridge (Google Drive H: Ultra Account)

Bridges local code repositories on Windows with Google AI Studio (web) via the
mounted Google Drive (default: H:\我的云端硬盘):
  - `init`:       Create H:\我的云端硬盘\AI-Projects\<project> bus & link repo
  - `pack`:       Bundle repo source code + CONTEXT/STATUS into bundle/*.md (secrets excluded)
  - `list-chats`: List saved chats from H:\我的云端硬盘\Google AI Studio
  - `pull`:       Extract latest/selected AI Studio response into specs/*.md
  - `status`:     Inspect project bus, bundles, specs, and recent AI Studio chats
"""

from __future__ import annotations

import argparse
import fnmatch
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_DRIVE_ROOT = Path(os.environ.get("AISTUDIO_DRIVE_ROOT", r"H:\我的云端硬盘"))
DEFAULT_BOARD_DB = Path(os.environ.get("AGENT_BOARD_DB", r"E:\project\agent-board\board.sqlite"))
PROJECTS_DIRNAME = "AI-Projects"
AISTUDIO_DIRNAME = "Google AI Studio"
BRIDGE_MARKER = ".ai-bridge.json"

DEFAULT_EXCLUDE_DIRS = {
    ".git",
    ".svn",
    ".hg",
    ".idea",
    ".vscode",
    ".tmp",
    ".tmp.driveupload",
    ".tmp.drivedownload",
    ".codex-temp",
    ".cache",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "node_modules",
    "bower_components",
    "dist",
    "build",
    "out",
    ".next",
    ".nuxt",
    ".svelte-kit",
    "target",
    "coverage",
    "vendor",
    "credentials",
    "secrets",
    ".ai",
}

DEFAULT_EXCLUDE_GLOBS = [
    "*.pyc",
    "*.pyo",
    "*.pyd",
    "*.so",
    "*.dll",
    "*.exe",
    "*.bin",
    "*.obj",
    "*.o",
    "*.a",
    "*.lib",
    "*.class",
    "*.jar",
    "*.war",
    "*.whl",
    "*.zip",
    "*.tar",
    "*.gz",
    "*.tgz",
    "*.bz2",
    "*.7z",
    "*.rar",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.webp",
    "*.ico",
    "*.bmp",
    "*.svg",
    "*.tif",
    "*.tiff",
    "*.mp4",
    "*.mov",
    "*.avi",
    "*.mkv",
    "*.webm",
    "*.mp3",
    "*.wav",
    "*.flac",
    "*.m4a",
    "*.pdf",
    "*.doc",
    "*.docx",
    "*.xls",
    "*.xlsx",
    "*.ppt",
    "*.pptx",
    "*.ttf",
    "*.otf",
    "*.woff",
    "*.woff2",
    "*.eot",
    "*.sqlite",
    "*.sqlite3",
    "*.db",
    "*.dmp",
    "*.log",
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.br",
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "Cargo.lock",
    "poetry.lock",
    # Security / secret patterns (never upload secrets to cloud bus)
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.kdbx",
    "*.ovpn",
    "*secret*",
    "*credential*",
    "*service-account*",
    "*service_account*",
    "*id_rsa*",
    "*id_ed25519*",
    "*key*.txt",
    "*key*.json",
    "*api*.txt",
    "*token*.txt",
    "pushplus.txt",
    "tunnels.txt",
    "*v2rayn*",
    "*密码*",
    "*密钥*",
    "*账号*",
    "*赠金*",
]

CONTENT_SECRET_RE = re.compile(
    r"(?:-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\"type\"\s*:\s*\"service_account\""
    r"|\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b"
    r"|\bAIza[0-9A-Za-z_-]{28,}\b"
    r"|\bgh[pousr]_[A-Za-z0-9_]{28,}\b)"
)

LANG_BY_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".md": "markdown",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".less": "less",
    ".sql": "sql",
    ".sh": "bash",
    ".bash": "bash",
    ".ps1": "powershell",
    ".bat": "bat",
    ".cmd": "bat",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".php": "php",
    ".rb": "ruby",
    ".xml": "xml",
    ".ini": "ini",
    ".cfg": "ini",
    ".dockerfile": "dockerfile",
}


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def estimate_gemini_tokens(text: str) -> int:
    """Realistic Gemini token estimate (~1.25 tok/CJK char + ~0.35 tok/non-CJK char)."""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef")
    other = len(text) - cjk
    return int(cjk * 1.25 + other * 0.35)


def safe_slug(name: str, max_len: int = 64) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name.strip())
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = cleaned.strip("._")
    return (cleaned or "untitled")[:max_len]


def get_drive_root(override: str | None) -> Path:
    root = Path(override) if override else DEFAULT_DRIVE_ROOT
    if not root.exists():
        raise SystemExit(f"[ERROR] Google Drive 根目录不存在: {root}\n请确认 Ultra 账号云盘已挂载，或使用 --drive-root 指定。")
    return root


def resolve_repo_path(repo_arg: str | None) -> Path:
    return Path(repo_arg).resolve() if repo_arg else Path.cwd().resolve()


def find_bridge_config(start: Path) -> tuple[Path | None, dict[str, Any] | None]:
    cur = start.resolve()
    for p in [cur, *cur.parents]:
        cfg_file = p / BRIDGE_MARKER
        if cfg_file.is_file():
            try:
                return p, json.loads(cfg_file.read_text(encoding="utf-8"))
            except Exception:
                return p, None
    return None, None


def resolve_project_context(args: argparse.Namespace) -> tuple[str, Path, Path | None]:
    """Return (project_name, project_cloud_dir, repo_path_or_none)."""
    drive_root = get_drive_root(getattr(args, "drive_root", None))
    repo_arg = getattr(args, "repo", None)
    project_arg = getattr(args, "project", None)

    repo_path: Path | None = Path(repo_arg).resolve() if repo_arg else None
    cfg_root, cfg = find_bridge_config(repo_path or Path.cwd())

    if project_arg:
        project_name = safe_slug(project_arg)
        if repo_path is None and cfg_root is not None and cfg and cfg.get("project") == project_name:
            repo_path = cfg_root
    elif cfg and cfg.get("project"):
        project_name = str(cfg["project"])
        if repo_path is None:
            repo_path = cfg_root
    else:
        raise SystemExit(
            "[ERROR] 未指定 --project，且当前目录及上级未找到 .ai-bridge.json。\n"
            "请先运行 `init <项目名> --repo <仓库路径>` 或显式传入 `--project <项目名>`。"
        )

    cloud_dir = drive_root / PROJECTS_DIRNAME / project_name
    return project_name, cloud_dir, repo_path


def ensure_git_exclude(repo_path: Path, patterns: list[str]) -> bool:
    git_dir = repo_path / ".git"
    if git_dir.is_file():
        # Worktree or submodule: resolve gitdir
        txt = git_dir.read_text(encoding="utf-8", errors="ignore").strip()
        if txt.lower().startswith("gitdir:"):
            target = txt.split(":", 1)[1].strip()
            git_dir = (repo_path / target).resolve()
    exclude_file = git_dir / "info" / "exclude"
    if not git_dir.is_dir():
        return False
    exclude_file.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude_file.read_text(encoding="utf-8", errors="ignore").splitlines() if exclude_file.exists() else []
    missing = [pat for pat in patterns if pat not in existing]
    if missing:
        with exclude_file.open("a", encoding="utf-8", newline="\n") as fh:
            if existing and existing[-1].strip():
                fh.write("\n")
            fh.write("# aistudio-bridge local metadata\n")
            for pat in missing:
                fh.write(pat + "\n")
    return True


def git_info(repo_path: Path, git_ref: str | None = None) -> dict[str, str]:
    info: dict[str, str] = {}
    if not (repo_path / ".git").exists():
        return info
    cmds = [
        ("remote", ["git", "-C", str(repo_path), "remote", "get-url", "origin"]),
    ]
    if git_ref:
        cmds.extend(
            [
                ("branch", ["git", "-C", str(repo_path), "rev-parse", "--abbrev-ref", git_ref]),
                ("commit", ["git", "-C", str(repo_path), "rev-parse", "--short", git_ref]),
                ("subject", ["git", "-C", str(repo_path), "log", "-1", "--pretty=%s", git_ref]),
            ]
        )
    else:
        cmds.extend(
            [
                ("branch", ["git", "-C", str(repo_path), "rev-parse", "--abbrev-ref", "HEAD"]),
                ("commit", ["git", "-C", str(repo_path), "rev-parse", "--short", "HEAD"]),
                ("subject", ["git", "-C", str(repo_path), "log", "-1", "--pretty=%s", "HEAD"]),
            ]
        )
    for key, cmd in cmds:
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
            if res.returncode == 0 and res.stdout.strip():
                info[key] = res.stdout.strip()
        except Exception:
            pass
    return info


def cmd_init(args: argparse.Namespace) -> None:
    drive_root = get_drive_root(args.drive_root)
    project_name = safe_slug(args.project)
    repo_path = resolve_repo_path(args.repo) if args.repo else None

    cloud_dir = drive_root / PROJECTS_DIRNAME / project_name
    for sub in ("specs", "bundle"):
        (cloud_dir / sub).mkdir(parents=True, exist_ok=True)

    ginfo = git_info(repo_path) if repo_path else {}
    context_file = cloud_dir / "CONTEXT.md"
    if not context_file.exists():
        lines = [
            f"# {project_name} · 项目架构与规则（CONTEXT）",
            "",
            f"- 本地路径：`{repo_path}`" if repo_path else "- 本地路径：（未绑定）",
            f"- Git 分支：`{ginfo.get('branch', 'N/A')}`（`{ginfo.get('commit', 'N/A')}`）" if ginfo else "- Git：非 Git 仓库或未检测",
            f"- 远程地址：`{ginfo.get('remote', 'N/A')}`" if ginfo.get("remote") else "",
            f"- 初始化时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "## 1. 项目目标与核心模块",
            "- （待补充：用 3~5 句话说明这个仓库解决什么问题、主要目录分工）",
            "",
            "## 2. 技术栈与运行约定",
            "- 语言 / 框架：",
            "- 构建与测试命令：",
            "",
            "## 3. 架构红线与禁止事项",
            "- 修改方案必须指出具体文件路径与符号名，避免臆造不存在的 API。",
            "- 输出方案时请按「问题根因 → 改动清单（按文件）→ 边界与风险 → 验收步骤」结构化输出，便于本地 Agent 直接落地。",
            "",
        ]
        context_file.write_text("\n".join(x for x in lines if x is not None), encoding="utf-8")

    status_file = cloud_dir / "STATUS.md"
    if not status_file.exists():
        status_file.write_text(
            "\n".join(
                [
                    f"# {project_name} · 当前进度（STATUS）",
                    "",
                    f"- 更新时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
                    "- 当前阶段：初始化完成，已打通 AI Studio 云盘总线",
                    "- 当前待办：",
                    "  1. ",
                    "- 已知坑点：",
                    "  - ",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    symlink_status = "未创建（非必需，脚本直接读写云盘目录）"
    if repo_path:
        cfg = {
            "project": project_name,
            "cloud_dir": str(cloud_dir),
            "drive_root": str(drive_root),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        (repo_path / BRIDGE_MARKER).write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        git_excluded = ensure_git_exclude(repo_path, [BRIDGE_MARKER, ".ai/"])

        if args.symlink:
            link_path = repo_path / ".ai"
            if link_path.exists():
                symlink_status = f"已存在：{link_path}"
            else:
                res = subprocess.run(
                    ["cmd", "/c", "mklink", "/D", str(link_path), str(cloud_dir)],
                    capture_output=True,
                    text=True,
                )
                if res.returncode == 0:
                    symlink_status = f"已创建：{link_path} -> {cloud_dir}"
                else:
                    symlink_status = (
                        "创建失败（Windows 需开启「开发者模式」或管理员权限；不影响使用，"
                        "已写入 .ai-bridge.json 兜底）"
                    )
    else:
        git_excluded = False

    print(f"[OK] 项目总线已就绪：{cloud_dir}")
    print(f"  - CONTEXT.md : {context_file}")
    print(f"  - STATUS.md  : {status_file}")
    print(f"  - bundle/    : {cloud_dir / 'bundle'}")
    print(f"  - specs/     : {cloud_dir / 'specs'}")
    if repo_path:
        print(f"  - 本地绑定   : {repo_path / BRIDGE_MARKER} (git exclude: {'OK' if git_excluded else 'N/A'})")
        print(f"  - .ai 软链   : {symlink_status}")


def is_probably_binary(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            chunk = fh.read(4096)
        if b"\x00" in chunk:
            return True
        return False
    except Exception:
        return True


def matches_any_glob(rel_posix: str, name: str, globs: list[str]) -> bool:
    lower_rel = rel_posix.lower()
    lower_name = name.lower()
    for pat in globs:
        lp = pat.lower()
        if fnmatch.fnmatch(lower_name, lp) or fnmatch.fnmatch(lower_rel, lp):
            return True
    return False


def collect_repo_files(
    repo_path: Path,
    includes: list[str],
    extra_excludes: list[str],
    max_file_kb: int,
) -> tuple[list[Path], list[tuple[str, str]]]:
    """Collect text source files safely, returning (included_files, skipped_reasons)."""
    exclude_globs = list(DEFAULT_EXCLUDE_GLOBS) + list(extra_excludes)
    max_bytes = max_file_kb * 1024

    # Try git ls-files when no explicit include dirs are outside git, to honor .gitignore cleanly
    candidates: list[Path] = []
    used_git = False
    if (repo_path / ".git").exists():
        try:
            cmd = ["git", "-C", str(repo_path), "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
            if includes:
                cmd.append("--")
                cmd.extend(includes)
            res = subprocess.run(cmd, capture_output=True, timeout=15)
            if res.returncode == 0:
                used_git = True
                for raw in res.stdout.split(b"\x00"):
                    if not raw:
                        continue
                    rel = raw.decode("utf-8", errors="surrogateescape")
                    p = repo_path / rel
                    if p.is_file():
                        candidates.append(p)
        except Exception:
            used_git = False

    if not used_git:
        roots = [repo_path / inc for inc in includes] if includes else [repo_path]
        for r in roots:
            if r.is_file():
                candidates.append(r)
            elif r.is_dir():
                for dirpath, dirnames, filenames in os.walk(r):
                    dirnames[:] = [
                        d for d in dirnames if d not in DEFAULT_EXCLUDE_DIRS and not d.startswith(".git")
                    ]
                    for fn in filenames:
                        candidates.append(Path(dirpath) / fn)

    included: list[Path] = []
    skipped: list[tuple[str, str]] = []
    seen: set[Path] = set()

    for p in sorted(candidates):
        if p in seen:
            continue
        seen.add(p)
        try:
            rel_posix = p.relative_to(repo_path).as_posix()
        except ValueError:
            continue

        parts = set(p.relative_to(repo_path).parts[:-1])
        if parts & DEFAULT_EXCLUDE_DIRS:
            skipped.append((rel_posix, "excluded_dir"))
            continue
        if p.name == BRIDGE_MARKER or matches_any_glob(rel_posix, p.name, exclude_globs):
            skipped.append((rel_posix, "excluded_pattern_or_secret"))
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size == 0:
            continue
        if size > max_bytes:
            skipped.append((rel_posix, f"too_large({size // 1024}KB>{max_file_kb}KB)"))
            continue
        if is_probably_binary(p):
            skipped.append((rel_posix, "binary"))
            continue
        included.append(p)

    return included, skipped


def collect_git_ref_files(
    repo_path: Path,
    git_ref: str,
    includes: list[str],
    extra_excludes: list[str],
    max_file_kb: int,
) -> tuple[list[tuple[str, str, int]], list[tuple[str, str]]]:
    """List blob entries from a git ref without touching the working tree. Returns ([(rel, oid, size)], skipped)."""
    exclude_globs = list(DEFAULT_EXCLUDE_GLOBS) + list(extra_excludes)
    max_bytes = max_file_kb * 1024

    cmd = ["git", "-C", str(repo_path), "ls-tree", "-r", "-l", "-z", git_ref]
    if includes:
        cmd.append("--")
        cmd.extend(includes)
    res = subprocess.run(cmd, capture_output=True, timeout=30)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        raise SystemExit(f"[ERROR] 无法读取 git ref '{git_ref}'：{err}")

    included: list[tuple[str, str, int]] = []
    skipped: list[tuple[str, str]] = []
    seen: set[str] = set()

    for raw in res.stdout.split(b"\x00"):
        if not raw:
            continue
        tab_idx = raw.find(b"\t")
        if tab_idx < 0:
            continue
        meta = raw[:tab_idx].decode("utf-8", errors="replace").split()
        rel_posix = raw[tab_idx + 1 :].decode("utf-8", errors="replace")
        if len(meta) < 4 or meta[1] != "blob":
            continue
        oid = meta[2]
        try:
            size = int(meta[3])
        except ValueError:
            continue
        if rel_posix in seen:
            continue
        seen.add(rel_posix)

        p = Path(rel_posix)
        parts = set(p.parts[:-1])
        if parts & DEFAULT_EXCLUDE_DIRS:
            skipped.append((rel_posix, "excluded_dir"))
            continue
        if p.name == BRIDGE_MARKER or matches_any_glob(rel_posix, p.name, exclude_globs):
            skipped.append((rel_posix, "excluded_pattern_or_secret"))
            continue
        if size == 0:
            continue
        if size > max_bytes:
            skipped.append((rel_posix, f"too_large({size // 1024}KB>{max_file_kb}KB)"))
            continue
        included.append((rel_posix, oid, size))

    included.sort(key=lambda x: x[0])
    return included, skipped


def read_git_blobs_batch(repo_path: Path, oids: list[str]) -> dict[str, bytes]:
    """Read multiple git blob objects safely without pipe deadlock via `git cat-file --batch`."""
    if not oids:
        return {}
    payload = ("\n".join(oids) + "\n").encode("ascii")
    res = subprocess.run(
        ["git", "-C", str(repo_path), "cat-file", "--batch"],
        input=payload,
        capture_output=True,
        timeout=60,
    )
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        raise SystemExit(f"[ERROR] git cat-file --batch 失败：{err}")

    buf = io.BytesIO(res.stdout)
    blobs: dict[str, bytes] = {}
    for oid in oids:
        header = buf.readline()
        if not header:
            break
        parts = header.decode("utf-8", errors="replace").strip().split()
        if len(parts) < 3 or parts[1] == "missing":
            continue
        size = int(parts[2])
        data = buf.read(size)
        buf.read(1)  # trailing LF
        blobs[oid] = data
    return blobs


def cmd_pack(args: argparse.Namespace) -> None:
    project_name, cloud_dir, bound_repo = resolve_project_context(args)
    repo_path = Path(args.repo).resolve() if args.repo else bound_repo
    if repo_path is None or not repo_path.exists():
        raise SystemExit("[ERROR] 请通过 --repo 指定要打包的本地代码目录（或先运行 init 绑定）。")

    (cloud_dir / "bundle").mkdir(parents=True, exist_ok=True)
    git_ref = getattr(args, "git_ref", None)
    ginfo = git_info(repo_path, git_ref=git_ref)

    total_chars = 0
    max_total_chars = args.max_total_kb * 1024

    out_name = args.out or "repo-context.md"
    if not out_name.endswith(".md"):
        out_name += ".md"
    out_path = cloud_dir / "bundle" / out_name

    parts: list[str] = []
    parts.append(f"# Codebase Bundle: {project_name}")
    parts.append("")
    parts.append(f"- Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    parts.append(f"- Local Repo: `{repo_path}`")
    if ginfo:
        ref_label = f"{git_ref} ({ginfo.get('commit', '?')})" if git_ref else f"{ginfo.get('branch', '?')} @ {ginfo.get('commit', '?')}"
        parts.append(f"- Git Source: `{ref_label}`" + (f" — {ginfo['subject']}" if ginfo.get("subject") else ""))
    if args.include:
        parts.append(f"- Scope Filter: `{', '.join(args.include)}`")
    parts.append("")

    # Inline CONTEXT.md, STATUS.md, and optionally BOARD_SNAPSHOT.md if present
    meta_files = ["CONTEXT.md", "STATUS.md"]
    if getattr(args, "include_board", False):
        meta_files.append("BOARD_SNAPSHOT.md")
    for meta_name in meta_files:
        meta_file = cloud_dir / meta_name
        if meta_file.is_file():
            content = meta_file.read_text(encoding="utf-8", errors="replace").strip()
            if content:
                parts.append(f"## Project Doc: {meta_name}")
                parts.append("")
                parts.append(content)
                parts.append("")

    included_rels: list[str] = []
    body_blocks: list[str] = []
    truncated_files: list[str] = []
    skipped: list[tuple[str, str]] = []

    if git_ref:
        entries, skipped = collect_git_ref_files(
            repo_path=repo_path,
            git_ref=git_ref,
            includes=args.include or [],
            extra_excludes=args.exclude or [],
            max_file_kb=args.max_file_kb,
        )
        blobs = read_git_blobs_batch(repo_path, [oid for _, oid, _ in entries])
        file_texts: list[tuple[str, str]] = []
        for rel, oid, _ in entries:
            raw = blobs.get(oid, b"")
            if b"\x00" in raw[:4096]:
                skipped.append((rel, "binary"))
                continue
            file_texts.append((rel, raw.decode("utf-8", errors="replace")))
    else:
        files, skipped = collect_repo_files(
            repo_path=repo_path,
            includes=args.include or [],
            extra_excludes=args.exclude or [],
            max_file_kb=args.max_file_kb,
        )
        file_texts = []
        for f in files:
            rel = f.relative_to(repo_path).as_posix()
            try:
                file_texts.append((rel, f.read_text(encoding="utf-8", errors="replace")))
            except Exception as exc:
                skipped.append((rel, f"read_err:{exc}"))

    for rel, text in file_texts:
        if CONTENT_SECRET_RE.search(text):
            skipped.append((rel, "content_secret_detected"))
            print(f"  [SECURITY SKIP] 检测到私钥/凭据特征，已自动拦截不上云：{rel}")
            continue
        if total_chars + len(text) > max_total_chars:
            truncated_files.append(rel)
            continue
        total_chars += len(text)
        included_rels.append(rel)
        lang = LANG_BY_EXT.get(Path(rel).suffix.lower(), "")
        fence = "````" if "```" in text else "```"
        body_blocks.append(f"### `{rel}`\n\n{fence}{lang}\n{text.rstrip()}\n{fence}\n")

    parts.append(f"## Included Files ({len(included_rels)} files, ~{estimate_gemini_tokens(''.join(body_blocks)):,} est. Gemini tokens)")
    parts.append("")
    for rel in included_rels:
        parts.append(f"- `{rel}`")
    if truncated_files:
        parts.append("")
        parts.append(f"> Note: {len(truncated_files)} files omitted due to `--max-total-kb {args.max_total_kb}` cap.")
    parts.append("")
    parts.append("## Source Code")
    parts.append("")
    parts.extend(body_blocks)

    final_text = "\n".join(parts)
    out_path.write_text(final_text, encoding="utf-8")

    est_tok = estimate_gemini_tokens(final_text)
    print(f"[OK] 源码上下文已打包并写入云盘：{out_path}")
    print(f"  - 收录文件 : {len(included_rels)} 个（跳过 {len(skipped)} 个，超总上限截断 {len(truncated_files)} 个）")
    print(f"  - 文件体积 : {len(final_text.encode('utf-8')) / 1024:.1f} KB（真实 Gemini 估算约 {est_tok:,} tokens）")
    if est_tok > 850_000:
        print(f"  - [WARN] 单文件已接近 AI Studio 1M 上限，建议单独挂载或拆包，避免超出 1,048,576 tokens！")
    print(f"  - 云盘路径 : AI-Projects/{project_name}/bundle/{out_name}")
    print("  - 下一步   : 在 AI Studio 点「+ → 从 Google 云端硬盘添加」选中该文件，聊完点右上角 Save，再运行 `pull` 落盘。")


def parse_aistudio_chat(path: Path) -> dict[str, Any] | None:
    """Parse an AI Studio saved prompt JSON file. Returns None if not a valid chat."""
    if not path.is_file():
        return None
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".pdf", ".zip"}:
        return None
    try:
        if path.stat().st_size < 20 or path.stat().st_size > 80 * 1024 * 1024:
            return None
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception:
        return None
    if not isinstance(data, dict) or "chunkedPrompt" not in data:
        return None
    cp = data.get("chunkedPrompt")
    if not isinstance(cp, dict) or not isinstance(cp.get("chunks"), list):
        return None

    chunks = cp["chunks"]
    model_name = (data.get("runSettings") or {}).get("model", "unknown")

    def chunk_text(c: dict[str, Any]) -> str:
        t = c.get("text")
        if isinstance(t, str) and t.strip():
            return t
        parts = c.get("parts")
        if isinstance(parts, list):
            texts = [p.get("text", "") for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
            joined = "".join(texts)
            if joined.strip():
                return joined
        return ""

    # Group into turns; identify last model turn
    turns: list[dict[str, Any]] = []
    for c in chunks:
        if not isinstance(c, dict):
            continue
        role = c.get("role", "unknown")
        is_thought = bool(c.get("isThought", False))
        text = chunk_text(c)
        if not text.strip():
            continue
        turns.append(
            {
                "role": role,
                "is_thought": is_thought,
                "text": text,
                "create_time": c.get("createTime", ""),
            }
        )

    # Last non-thought model response block (all consecutive non-thought model chunks after last user chunk)
    last_user_idx = -1
    for idx, t in enumerate(turns):
        if t["role"] == "user":
            last_user_idx = idx
    tail_model = [t for t in turns[last_user_idx + 1 :] if t["role"] == "model" and not t["is_thought"]]
    if not tail_model:
        # Fallback: last non-thought model chunk anywhere
        non_thought_models = [t for t in turns if t["role"] == "model" and not t["is_thought"]]
        tail_model = non_thought_models[-1:] if non_thought_models else []

    last_reply = "\n\n".join(t["text"].strip() for t in tail_model).strip()
    mtime = datetime.fromtimestamp(path.stat().st_mtime)
    return {
        "path": path,
        "title": path.name,
        "mtime": mtime,
        "model": model_name,
        "turn_count": len([t for t in turns if not t["is_thought"]]),
        "turns": turns,
        "last_reply": last_reply,
    }


def list_aistudio_chat_entries(
    drive_root: Path,
    keyword: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Fast metadata-only scan of AI Studio saved chats (avoids triggering DriveFS cloud downloads)."""
    ai_dir = drive_root / AISTUDIO_DIRNAME
    if not ai_dir.is_dir():
        raise SystemExit(f"[ERROR] 未找到 AI Studio 目录: {ai_dir}")
    skip_exts = {
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".svg",
        ".mp4", ".mov", ".avi", ".mkv", ".webm", ".mp3", ".wav", ".m4a",
        ".pdf", ".zip", ".7z", ".rar", ".tar", ".gz",
        ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".gdoc", ".gsheet", ".gslides", ".json", ".txt", ".md", ".csv",
    }
    kw = keyword.lower() if keyword else None
    entries: list[dict[str, Any]] = []
    with os.scandir(ai_dir) as it:
        for entry in it:
            if not entry.is_file():
                continue
            name = entry.name
            if name.startswith(".") or name == "applet_access_history.json":
                continue
            ext = Path(name).suffix.lower()
            if ext in skip_exts:
                continue
            if kw and kw not in name.lower():
                continue
            try:
                st = entry.stat()
            except OSError:
                continue
            entries.append(
                {
                    "path": Path(entry.path),
                    "title": name,
                    "mtime": datetime.fromtimestamp(st.st_mtime),
                    "size_bytes": st.st_size,
                }
            )
    entries.sort(key=lambda e: e["mtime"], reverse=True)
    return entries[:limit] if limit is not None else entries


def format_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    return f"{num_bytes / 1024:.1f} KB"


def cmd_list_chats(args: argparse.Namespace) -> None:
    drive_root = get_drive_root(args.drive_root)
    entries = list_aistudio_chat_entries(drive_root, keyword=args.filter, limit=args.limit)
    if not entries:
        print("[INFO] 未找到已保存的 AI Studio 对话（请确认在 AI Studio 网页端点了右上角 Save）。")
        return
    print(f"AI Studio 最新已保存对话（显示前 {len(entries)} 个，元数据直读零下载）：")
    for idx, e in enumerate(entries, 1):
        extra = ""
        if args.inspect:
            parsed = parse_aistudio_chat(e["path"])
            if parsed:
                extra = f" | {parsed['model']} | turns={parsed['turn_count']} | reply={len(parsed['last_reply'])} chars"
            else:
                extra = " | [非标准对话JSON]"
        print(f"  [{idx:>2}] {e['mtime'].strftime('%Y-%m-%d %H:%M')} | {format_size(e['size_bytes']):>8}{extra} | {e['title']}")


def cmd_pull(args: argparse.Namespace) -> None:
    drive_root = get_drive_root(args.drive_root)
    project_name, cloud_dir, _ = resolve_project_context(args)

    chosen: dict[str, Any] | None = None
    if args.chat is None:
        entries = list_aistudio_chat_entries(drive_root, limit=1)
        if not entries:
            raise SystemExit("[ERROR] Google AI Studio 目录下没有可提取的对话文件。")
        chosen = entries[0]
    elif args.chat.isdigit():
        idx = int(args.chat)
        if idx < 1:
            raise SystemExit("[ERROR] 对话序号必须 >= 1。")
        entries = list_aistudio_chat_entries(drive_root, limit=idx)
        if idx > len(entries):
            raise SystemExit(f"[ERROR] 对话序号超出范围：当前仅找到 {len(entries)} 个对话。")
        chosen = entries[idx - 1]
    else:
        entries = list_aistudio_chat_entries(drive_root, keyword=args.chat, limit=1)
        if not entries:
            raise SystemExit(f"[ERROR] 未找到标题包含 '{args.chat}' 的 AI Studio 对话。")
        chosen = entries[0]

    print(f"[INFO] 正在读取 AI Studio 对话：{chosen['title']} ({format_size(chosen['size_bytes'])})...", flush=True)
    target = parse_aistudio_chat(chosen["path"])
    if target is None:
        raise SystemExit(f"[ERROR] 文件「{chosen['title']}」不是有效的 AI Studio 对话 JSON。")

    if args.all_turns:
        blocks: list[str] = []
        for t in target["turns"]:
            if t["is_thought"] and not args.include_thoughts:
                continue
            label = "Model (Thought)" if t["is_thought"] else ("User" if t["role"] == "user" else "Model")
            blocks.append(f"## {label}\n\n{t['text'].strip()}")
        body = "\n\n---\n\n".join(blocks)
    else:
        body = target["last_reply"]
        if not body:
            raise SystemExit(f"[ERROR] 对话「{target['title']}」中没有可提取的 Model 回复正文。")

    specs_dir = cloud_dir / "specs"
    specs_dir.mkdir(parents=True, exist_ok=True)
    ts = target["mtime"].strftime("%Y%m%d-%H%M")
    filename = args.out if args.out else f"{ts}-{safe_slug(target['title'])}.md"
    if not filename.endswith(".md"):
        filename += ".md"
    out_path = specs_dir / filename

    header = "\n".join(
        [
            "---",
            f"source: Google AI Studio",
            f"chat_title: {target['title']}",
            f"model: {target['model']}",
            f"saved_at: {target['mtime'].strftime('%Y-%m-%d %H:%M:%S')}",
            f"extracted_at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"mode: {'all_turns' if args.all_turns else 'last_model_reply'}",
            "---",
            "",
        ]
    )

    if args.dry_run:
        print(f"[DRY-RUN] 选中对话：{target['title']} ({target['mtime'].strftime('%Y-%m-%d %H:%M')}, {target['model']})")
        print(f"  - 目标文件：{out_path}")
        print(f"  - 正文长度：{len(body)} chars")
        return

    out_path.write_text(header + body.strip() + "\n", encoding="utf-8")
    print(f"[OK] 已提取 AI Studio 回复并落盘：{out_path}")
    print(f"  - 来源对话：{target['title']} ({target['model']})")
    print(f"  - 正文长度：{len(body)} chars")


def redact_obvious_secrets(text: str) -> str:
    """Light safety redaction for exported board summaries."""
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{16,}\b", "[REDACTED_KEY]", text)
    text = re.sub(r"\bAIza[0-9A-Za-z_-]{20,}\b", "[REDACTED_GOOGLE_KEY]", text)
    text = re.sub(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b", "[REDACTED_GH_TOKEN]", text)
    return text


def export_board_snapshot(
    board_project: str,
    cloud_dir: Path,
    board_db: Path = DEFAULT_BOARD_DB,
    limit: int = 15,
    max_body_chars: int = 2400,
) -> Path | None:
    if not board_db.is_file():
        print(f"[WARN] 未找到 agent-board 数据库，跳过看板快照：{board_db}")
        return None
    uri = f"file:{board_db.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5.0)
    try:
        cur = con.cursor()
        rows = cur.execute(
            """
            SELECT id, status, kind, from_agent, to_agent, title, body, created_at, done_at, reply_to
            FROM messages
            WHERE project = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (board_project, limit),
        ).fetchall()
        total = cur.execute(
            "SELECT COUNT(*) FROM messages WHERE project = ?",
            (board_project,),
        ).fetchone()[0]
        unread = cur.execute(
            "SELECT COUNT(*) FROM messages WHERE project = ? AND status IN ('UNREAD', 'IN_PROGRESS', 'READ')",
            (board_project,),
        ).fetchone()[0]
    finally:
        con.close()

    lines = [
        f"# Agent-Board 只读快照：{board_project}",
        "",
        f"- 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 来源数据库：`{board_db}`（严格只读导出，不直接同步 SQLite）",
        f"- 统计：累计 {total} 条记录，当前活跃/未完结 {unread} 条，以下展示最新 {len(rows)} 条",
        "",
    ]
    for r in rows:
        mid, status, kind, frm, to, title, body, created_at, done_at, reply_to = r
        reply_tag = f" (reply #{reply_to})" if reply_to else ""
        lines.append(f"## #{mid} [{status}] ({kind}) {frm} → {to}{reply_tag} · {title}")
        lines.append(f"- 时间：`{created_at}`" + (f" → 完成：`{done_at}`" if done_at else ""))
        snippet = redact_obvious_secrets((body or "").strip())
        if len(snippet) > max_body_chars:
            snippet = snippet[:max_body_chars].rstrip() + "\n...(truncated)"
        if snippet:
            lines.append("")
            lines.append(snippet)
        lines.append("")

    out_path = cloud_dir / "BOARD_SNAPSHOT.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[OK] 看板只读快照已导出：{out_path}（{len(rows)} 条 / 共 {total} 条）")
    return out_path


def cmd_export_board(args: argparse.Namespace) -> None:
    project_name, cloud_dir, repo_path = resolve_project_context(args)
    _, cfg = find_bridge_config(repo_path or Path.cwd())
    board_project = args.board_project or (cfg.get("board_project") if cfg else None) or project_name
    cloud_dir.mkdir(parents=True, exist_ok=True)
    export_board_snapshot(
        board_project=board_project,
        cloud_dir=cloud_dir,
        board_db=Path(args.board_db) if args.board_db else DEFAULT_BOARD_DB,
        limit=args.limit,
    )


def cmd_sync(args: argparse.Namespace) -> None:
    project_name, cloud_dir, repo_path = resolve_project_context(args)
    if repo_path is None:
        raise SystemExit("[ERROR] `sync` 需要通过 --repo 或在已绑定的仓库目录下运行。")
    cfg_root, cfg = find_bridge_config(repo_path)
    if not cfg:
        raise SystemExit(f"[ERROR] 未找到 {BRIDGE_MARKER}，请先执行 `init`。")
    repo_root = cfg_root or repo_path
    cloud_dir.mkdir(parents=True, exist_ok=True)

    board_project = cfg.get("board_project")
    if board_project and not args.no_board:
        export_board_snapshot(
            board_project=str(board_project),
            cloud_dir=cloud_dir,
            limit=args.board_limit,
            max_body_chars=int(cfg.get("board_chars", 2400)),
        )

    profiles = cfg.get("profiles") or [
        {"name": "default", "out": "repo-context.md", "include": [], "exclude": [], "default": True}
    ]
    selected = []
    for prof in profiles:
        pname = prof.get("name", "unnamed")
        if args.only:
            if pname in args.only:
                selected.append(prof)
        elif args.all or prof.get("default", True):
            selected.append(prof)

    if not selected:
        raise SystemExit(f"[ERROR] 没有匹配到任何打包 profile（可用：{[p.get('name') for p in profiles]}）。")

    default_git_ref = args.git_ref or cfg.get("git_ref")
    for prof in selected:
        print(f"\n--- Profile: {prof.get('name')} -> bundle/{prof.get('out')} ---")
        pack_ns = argparse.Namespace(
            drive_root=args.drive_root,
            project=project_name,
            repo=str(repo_root),
            git_ref=prof.get("git_ref", default_git_ref),
            include=prof.get("include") or [],
            exclude=prof.get("exclude") or [],
            max_file_kb=int(prof.get("max_file_kb", 256)),
            max_total_kb=int(prof.get("max_total_kb", 2500)),
            out=prof.get("out", "repo-context.md"),
            include_board=bool(prof.get("include_board", False)),
        )
        cmd_pack(pack_ns)


def cmd_status(args: argparse.Namespace) -> None:
    drive_root = get_drive_root(args.drive_root)
    project_name, cloud_dir, repo_path = resolve_project_context(args)
    print(f"项目总线：{project_name}")
    print(f"  - 云盘目录：{cloud_dir} ({'存在' if cloud_dir.exists() else '未初始化'})")
    print(f"  - 绑定仓库：{repo_path or '未绑定'}")

    for sub in ("bundle", "specs"):
        d = cloud_dir / sub
        items = sorted(d.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True) if d.is_dir() else []
        print(f"  - {sub}/ ({len(items)} 个文件):")
        for it in items[:5]:
            ts = datetime.fromtimestamp(it.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            print(f"      * {ts} | {it.stat().st_size / 1024:6.1f} KB | {it.name}")

    entries = list_aistudio_chat_entries(drive_root, limit=5)
    print(f"  - 最新 AI Studio 可拉取对话（前 {len(entries)} 个）：")
    for idx, e in enumerate(entries, 1):
        print(f"      [{idx}] {e['mtime'].strftime('%Y-%m-%d %H:%M')} | {format_size(e['size_bytes']):>8} | {e['title']}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Google AI Studio <-> Local Repo Bridge (via Ultra Google Drive H:)")
    p.add_argument("--drive-root", help=f"Google Drive root path (default: {DEFAULT_DRIVE_ROOT})")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize H:\\我的云端硬盘\\AI-Projects\\<project> and bind local repo")
    p_init.add_argument("project", help="Project slug name under AI-Projects/")
    p_init.add_argument("--repo", help="Local repository path to bind (writes git-excluded .ai-bridge.json)")
    p_init.add_argument("--symlink", action="store_true", help="Also attempt creating local .ai -> cloud_dir symlink")
    p_init.set_defaults(func=cmd_init)

    p_pack = sub.add_parser("pack", help="Pack repo source code + CONTEXT/STATUS into cloud bundle/*.md")
    p_pack.add_argument("--project", help="Project name (auto-detected if .ai-bridge.json exists)")
    p_pack.add_argument("--repo", help="Local repo path (auto-detected if .ai-bridge.json exists)")
    p_pack.add_argument("--include", nargs="*", help="Optional subdirectories/files to include (relative to repo)")
    p_pack.add_argument("--exclude", nargs="*", help="Extra glob patterns to exclude")
    p_pack.add_argument("--max-file-kb", type=int, default=256, help="Skip single files larger than N KB (default: 256)")
    p_pack.add_argument("--max-total-kb", type=int, default=2500, help="Cap total bundled text size in KB (default: 2500)")
    p_pack.add_argument("--out", default="repo-context.md", help="Output filename inside bundle/ (default: repo-context.md)")
    p_pack.add_argument("--git-ref", help="Read directly from a git ref (e.g. origin/main) without touching working tree")
    p_pack.add_argument("--include-board", action="store_true", help="Also inline BOARD_SNAPSHOT.md into the bundle")
    p_pack.set_defaults(func=cmd_pack)

    p_board = sub.add_parser("export-board", help="Export read-only agent-board snapshot to BOARD_SNAPSHOT.md")
    p_board.add_argument("--project", help="Cloud project name")
    p_board.add_argument("--repo", help="Local repo path")
    p_board.add_argument("--board-project", help="Project name inside agent-board board.sqlite")
    p_board.add_argument("--board-db", help=f"Path to board.sqlite (default: {DEFAULT_BOARD_DB})")
    p_board.add_argument("--limit", type=int, default=15, help="Recent messages count (default: 15)")
    p_board.set_defaults(func=cmd_export_board)

    p_sync = sub.add_parser("sync", help="Export board snapshot + run configured bundle profiles from .ai-bridge.json")
    p_sync.add_argument("--project", help="Cloud project name")
    p_sync.add_argument("--repo", help="Local repo path")
    p_sync.add_argument("--git-ref", help="Override git ref for all profiles (e.g. origin/main)")
    p_sync.add_argument("--only", nargs="*", help="Only run named profiles")
    p_sync.add_argument("--all", action="store_true", help="Run all profiles including optional (default: false) ones")
    p_sync.add_argument("--no-board", action="store_true", help="Skip exporting BOARD_SNAPSHOT.md")
    p_sync.add_argument("--board-limit", type=int, default=15, help="Recent board messages count (default: 15)")
    p_sync.set_defaults(func=cmd_sync)

    p_list = sub.add_parser("list-chats", help="List saved chats in Google AI Studio folder")
    p_list.add_argument("--limit", type=int, default=15, help="Max chats to display")
    p_list.add_argument("--filter", help="Filter chat titles by substring")
    p_list.add_argument("--inspect", action="store_true", help="Parse each chat JSON to show model/turn count (slower on cloud files)")
    p_list.set_defaults(func=cmd_list_chats)

    p_pull = sub.add_parser("pull", help="Extract saved AI Studio chat response into project specs/*.md")
    p_pull.add_argument("--project", help="Target project name (auto-detected if .ai-bridge.json exists)")
    p_pull.add_argument("--repo", help="Local repo path (for auto-detecting project)")
    p_pull.add_argument("--chat", help="Chat index from list-chats (e.g. 1) or title keyword (default: latest)")
    p_pull.add_argument("--out", help="Custom output filename under specs/")
    p_pull.add_argument("--all-turns", action="store_true", help="Export full conversation instead of last model reply")
    p_pull.add_argument("--include-thoughts", action="store_true", help="Include model thought chunks with --all-turns")
    p_pull.add_argument("--dry-run", action="store_true", help="Inspect matched chat without writing file")
    p_pull.set_defaults(func=cmd_pull)

    p_status = sub.add_parser("status", help="Show cloud bus status and recent AI Studio chats")
    p_status.add_argument("--project", help="Project name")
    p_status.add_argument("--repo", help="Local repo path")
    p_status.set_defaults(func=cmd_status)

    return p


def main() -> None:
    configure_stdio()
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
