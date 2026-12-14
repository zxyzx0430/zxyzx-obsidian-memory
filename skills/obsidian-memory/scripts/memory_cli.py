#!/usr/bin/env python3
"""
Unified CLI for zxyzx-obsidian-memory (v2.1).

Commands:
  init     Initialize 3-zone vault + templates + aliases + .ai-index (non-destructive)
  build    Rebuild 256-bucket IDF .ai-index and [[wikilinks]] graph
  search   Search .ai-index (IDF + 0.65 aliases + wikilink neighbors)
  lint     Run 5-rule anti-rot health check
  archive  Move a finished note or folder into 99-归档/YYYY-MM/ and rebuild index
  link     Generate (or optionally --apply) 2-line global bridge for Claude/Codex/Gemini
  backup   Scan for leaked secrets, then Git commit (and optional push) with privacy check
  stats    Print .ai-index/meta.json summary
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from ai_index import build_index, iter_markdown_files, read_stats, search_index
from init_vault import init_vault
from lint_vault import format_report, lint_vault

BRIDGE_START = "<!-- zxyzx-obsidian-memory:start -->"
BRIDGE_END = "<!-- zxyzx-obsidian-memory:end -->"

SECRET_PATTERNS = [
    ("OpenAI / Anthropic API Key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_\-]{20,}")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{15,}")),
    ("Private Key Block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]


def resolve_vault(explicit: str | None) -> Path:
    raw = explicit or os.environ.get("OBSIDIAN_VAULT_PATH")
    if not raw:
        raise SystemExit(
            "请提供知识库路径（--vault PATH），或先设置环境变量 OBSIDIAN_VAULT_PATH。"
        )
    return Path(raw).expanduser().resolve()


def scan_vault_secrets(vault: Path) -> List[Dict[str, object]]:
    findings: List[Dict[str, object]] = []
    for full_path, rel_posix, _ in iter_markdown_files(vault):
        try:
            lines = full_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for lineno, line in enumerate(lines, 1):
            for label, pat in SECRET_PATTERNS:
                if pat.search(line):
                    findings.append({"path": rel_posix, "line": lineno, "type": label})
    return findings


def build_global_bridge_block(vault: Path) -> str:
    vault_str = str(vault.resolve())
    return (
        f"{BRIDGE_START}\n"
        f"## 个人 Obsidian 长期记忆库\n"
        f"- 知识库路径：`{vault_str}`\n"
        f"- 开工前先读取 `{vault_str}/AGENTS.md` 与 `{vault_str}/01-我是谁.md`；"
        f"查历史资料先跑 `.ai-index` 本地索引，禁止一次性加载全库。\n"
        f"{BRIDGE_END}\n"
    )


def apply_global_bridge(vault: Path, targets: List[str], home_root: Path | None = None) -> Dict[str, object]:
    home = (home_root or Path.home()).resolve()
    mapping = {
        "claude": home / ".claude" / "CLAUDE.md",
        "codex": home / ".codex" / "AGENTS.md",
        "gemini": home / ".gemini" / "GEMINI.md",
    }
    block = build_global_bridge_block(vault)
    updated: List[str] = []

    for name in targets:
        cfg_path = mapping[name]
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        existing = cfg_path.read_text(encoding="utf-8") if cfg_path.is_file() else ""
        if BRIDGE_START in existing and BRIDGE_END in existing:
            pattern = re.compile(
                re.escape(BRIDGE_START) + r".*?" + re.escape(BRIDGE_END) + r"\n?",
                re.DOTALL,
            )
            new_content = pattern.sub(lambda _: block, existing, count=1)
        else:
            sep = "\n\n" if existing and not existing.endswith("\n\n") else ""
            new_content = existing + sep + block
        cfg_path.write_text(new_content, encoding="utf-8")
        updated.append(str(cfg_path))

    return {"vault": str(vault.resolve()), "updated": updated, "snippet": block}


def archive_item(vault: Path, target_rel: str) -> dict:
    vault = vault.resolve()
    src = (vault / target_rel).resolve()
    if not str(src).startswith(str(vault)):
        raise ValueError("Target must be inside the vault directory.")
    if not src.exists():
        raise FileNotFoundError(f"Target not found in vault: {target_rel}")

    month_dir = vault / "99-归档" / datetime.now().strftime("%Y-%m")
    month_dir.mkdir(parents=True, exist_ok=True)
    dst = month_dir / src.name
    if dst.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dst = month_dir / f"{src.stem}-{stamp}{src.suffix}"

    shutil.move(str(src), str(dst))
    meta = build_index(vault)
    return {
        "moved_from": src.relative_to(vault).as_posix(),
        "moved_to": dst.relative_to(vault).as_posix(),
        "active_count": meta["active_count"],
        "archived_count": meta["archived_count"],
    }


def backup_vault(
    vault: Path,
    message: str | None = None,
    push: bool = False,
    allow_secrets: bool = False,
) -> dict:
    vault = vault.resolve()
    secrets_found = scan_vault_secrets(vault)
    if secrets_found and not allow_secrets:
        return {
            "vault": str(vault),
            "blocked": True,
            "reason": "检测到疑似密钥或私钥，已拦截提交以防泄露隐私。清理后重试，或确认为脱敏示例时加 --allow-secrets。",
            "findings": secrets_found,
        }

    if not (vault / ".git").is_dir():
        subprocess.run(["git", "init", "-b", "main"], cwd=vault, check=True, capture_output=True, text=True)

    subprocess.run(["git", "add", "."], cwd=vault, check=True)
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=vault, check=True, capture_output=True, text=True
    ).stdout.strip()

    committed = False
    commit_msg = message or f"memory: backup {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    if status:
        subprocess.run(["git", "commit", "-m", commit_msg], cwd=vault, check=True, capture_output=True, text=True)
        committed = True

    pushed = False
    remote_url = ""
    rem_proc = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=vault, capture_output=True, text=True
    )
    if rem_proc.returncode == 0:
        remote_url = rem_proc.stdout.strip()

    if push:
        if not remote_url:
            raise SystemExit("尚未配置 Git 远程仓库 origin，请先绑定你的 GitHub 私有仓库（Private）。")
        subprocess.run(["git", "push"], cwd=vault, check=True)
        pushed = True

    return {
        "vault": str(vault),
        "blocked": False,
        "committed": committed,
        "message": commit_msg if committed else "nothing to commit",
        "remote": remote_url or "(未绑定远程仓库)",
        "pushed": pushed,
        "privacy_reminder": "请确保远程仓库权限为 Private（私有），切勿将个人长期记忆推到公开仓库。",
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="zxyzx-obsidian-memory — Unified CLI for Obsidian AI Long-Term Memory (v2.1)"
    )
    parser.add_argument("--vault", help="Obsidian vault path (or set OBSIDIAN_VAULT_PATH)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize 3-zone vault & .ai-index")
    p_init.add_argument("path", nargs="?", help="Vault path (overrides --vault)")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing templates")

    p_build = sub.add_parser("build", help="Rebuild .ai-index")
    p_build.add_argument("path", nargs="?", help="Vault path")

    p_search = sub.add_parser("search", help="Search .ai-index (IDF + aliases + wikilinks)")
    p_search.add_argument("query", help="Search keywords")
    p_search.add_argument("--top", type=int, default=5)
    p_search.add_argument("--include-archive", action="store_true")
    p_search.add_argument("--json", action="store_true")

    p_lint = sub.add_parser("lint", help="Run 5-rule anti-rot health check")
    p_lint.add_argument("path", nargs="?", help="Vault path")
    p_lint.add_argument("--review-days", type=int, default=90)
    p_lint.add_argument("--max-bytes", type=int, default=4000)
    p_lint.add_argument("--json", action="store_true")

    p_arch = sub.add_parser("archive", help="Move finished note/folder into 99-归档/YYYY-MM/")
    p_arch.add_argument("target", help="Relative path inside vault to archive")

    p_link = sub.add_parser("link", help="Print or apply 2-line global bridge for Claude/Codex/Gemini")
    p_link.add_argument("path", nargs="?", help="Vault path")
    p_link.add_argument("--apply", action="store_true", help="Write bridge block into global agent config files")
    p_link.add_argument(
        "--targets",
        default="claude,codex,gemini",
        help="Comma-separated targets: claude,codex,gemini (default: all)",
    )
    p_link.add_argument("--home-root", help="Override HOME directory (useful for testing)")

    p_bak = sub.add_parser("backup", help="Secret-checked Git commit (and optional push)")
    p_bak.add_argument("-m", "--message", help="Commit message")
    p_bak.add_argument("--push", action="store_true", help="Push to configured remote")
    p_bak.add_argument("--allow-secrets", action="store_true", help="Bypass secret scan warning")

    p_stats = sub.add_parser("stats", help="Show .ai-index statistics")
    p_stats.add_argument("path", nargs="?", help="Vault path")

    args = parser.parse_args(argv)

    if args.cmd == "init":
        v = resolve_vault(args.path or args.vault)
        print(json.dumps(init_vault(v, force=args.force), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "build":
        v = resolve_vault(args.path or args.vault)
        print(json.dumps(build_index(v), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "search":
        v = resolve_vault(args.vault)
        hits = search_index(v, args.query, top_k=args.top, include_archive=args.include_archive)
        if args.json:
            print(json.dumps(hits, ensure_ascii=False, indent=2))
        elif not hits:
            print("未命中任何活跃笔记（可尝试换词或加 --include-archive 查归档）。")
        else:
            for idx, item in enumerate(hits, 1):
                tags_str = f"  [{', '.join(item['tags'][:5])}]" if item["tags"] else ""
                print(f"{idx}. [{item['score']}分] {item['path']} — {item['title']}{tags_str}")
                if item["related"]:
                    print(f"   关联双链: {', '.join(item['related'])}")
                if item["snippet"]:
                    print(f"   {item['snippet']}")
        return 0

    if args.cmd == "lint":
        v = resolve_vault(args.path or args.vault)
        report = lint_vault(v, default_review_days=args.review_days, max_bytes=args.max_bytes)
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_report(report))
        return 0

    if args.cmd == "archive":
        v = resolve_vault(args.vault)
        print(json.dumps(archive_item(v, args.target), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "link":
        v = resolve_vault(args.path or args.vault)
        if not args.apply:
            print(build_global_bridge_block(v))
            return 0
        valid = {"claude", "codex", "gemini"}
        chosen = [t.strip().lower() for t in args.targets.split(",") if t.strip().lower() in valid]
        home_override = Path(args.home_root) if args.home_root else None
        res = apply_global_bridge(v, chosen, home_root=home_override)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "backup":
        v = resolve_vault(args.vault)
        res = backup_vault(v, message=args.message, push=args.push, allow_secrets=args.allow_secrets)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 2 if res.get("blocked") else 0

    if args.cmd == "stats":
        v = resolve_vault(args.path or args.vault)
        print(json.dumps(read_stats(v), ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
