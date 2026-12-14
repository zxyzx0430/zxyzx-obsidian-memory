#!/usr/bin/env python3
"""
Anti-rot health check (体检) for Obsidian AI Long-Term Memory vaults (v2.1).

Detects 5 real failure modes that make AI memory "越用越蠢":
  1. Ephemeral status / draft words leaking into long-term memory
  2. Stale notes exceeding freshness window (frontmatter `updated` / `review_days`)
  3. Trailing patch sections (`## 更新记录`, `## 补丁`, etc.) causing conflicting rules
  4. Oversized notes (> max_bytes, default 4000 bytes) bloating context
  5. Broken [[wikilinks]] and duplicate note titles
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from ai_index import WIKILINK_RE, iter_markdown_files, parse_frontmatter

EPHEMERAL_RE = re.compile(
    r"(待上线|待验收|正在做|进行中|暂定|未确认草稿|\bWIP\b|\bTODO\b|\bTBD\b)",
    re.IGNORECASE,
)
PATCH_HEADING_RE = re.compile(
    r"^#{1,4}\s*(更新记录|更新小节|补充说明|补丁|修改记录|Update\s+\d{4}|Changelog)\b",
    re.MULTILINE | re.IGNORECASE,
)


def parse_date_safe(val: object) -> date | None:
    if not val:
        return None
    s = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def lint_vault(
    vault: Path,
    default_review_days: int = 90,
    max_bytes: int = 4000,
    today: date | None = None,
) -> Dict[str, object]:
    vault = vault.resolve()
    if not vault.is_dir():
        raise FileNotFoundError(f"Vault directory not found: {vault}")

    ref_today = today or date.today()
    all_files = list(iter_markdown_files(vault))

    valid_targets = set()
    for full_path, rel_posix, _ in all_files:
        valid_targets.add(full_path.stem.lower())
        rel_no_ext = rel_posix[:-3] if rel_posix.lower().endswith(".md") else rel_posix
        valid_targets.add(rel_no_ext.lower())

    issues: List[Dict[str, object]] = []
    title_locations: Dict[str, List[str]] = defaultdict(list)
    checked_active = 0
    skipped_archive = 0

    for full_path, rel_posix, archived in all_files:
        if archived:
            skipped_archive += 1
            continue
        checked_active += 1

        try:
            raw = full_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        byte_size = len(raw.encode("utf-8"))
        fm, body = parse_frontmatter(raw)
        title_locations[full_path.stem.lower()].append(rel_posix)

        if full_path.name.lower() != "agents.md":
            ephemeral_hits = list(dict.fromkeys(m.group(0) for m in EPHEMERAL_RE.finditer(body)))
            if ephemeral_hits:
                issues.append(
                    {
                        "rule": "ephemeral_status",
                        "severity": "warn",
                        "path": rel_posix,
                        "detail": f"检测到疑似临时进度/草稿词：{', '.join(ephemeral_hits[:5])}（建议移去看板或代码库现查）",
                    }
                )

            patch_hits = [m.group(1) for m in PATCH_HEADING_RE.finditer(body)]
            if patch_hits:
                issues.append(
                    {
                        "rule": "patch_section",
                        "severity": "warn",
                        "path": rel_posix,
                        "detail": f"检测到末尾补丁小节：{', '.join(patch_hits[:3])}（建议直接改写原句，历史留给 Git）",
                    }
                )

        updated_date = parse_date_safe(fm.get("updated"))
        if updated_date is not None:
            try:
                review_days = int(fm.get("review_days") or default_review_days)
            except ValueError:
                review_days = default_review_days
            age_days = (ref_today - updated_date).days
            if age_days > review_days:
                issues.append(
                    {
                        "rule": "stale_note",
                        "severity": "warn",
                        "path": rel_posix,
                        "detail": f"已 {age_days} 天未复核（超过 {review_days} 天保鲜期，上次更新 {updated_date.isoformat()}）",
                    }
                )

        if byte_size > max_bytes:
            issues.append(
                {
                    "rule": "oversized_note",
                    "severity": "info",
                    "path": rel_posix,
                    "detail": f"单篇体积 {byte_size} 字节（超过 {max_bytes} 字节上限，建议压缩成摘要或拆出）",
                }
            )

        broken = []
        for target in WIKILINK_RE.findall(body):
            key = target.strip().lower()
            if key.endswith(".md"):
                key = key[:-3]
            if key and key not in valid_targets:
                broken.append(target.strip())
        if broken:
            issues.append(
                {
                    "rule": "broken_wikilink",
                    "severity": "warn",
                    "path": rel_posix,
                    "detail": f"断链双链：{', '.join(f'[[{b}]]' for b in dict.fromkeys(broken))}",
                }
            )

    for stem, paths in title_locations.items():
        if len(paths) > 1:
            issues.append(
                {
                    "rule": "duplicate_title",
                    "severity": "warn",
                    "path": paths[0],
                    "detail": f"存在同名笔记（{len(paths)} 处）：{', '.join(paths)}（建议每周清理合并）",
                }
            )

    summary_by_rule: Dict[str, int] = defaultdict(int)
    for item in issues:
        summary_by_rule[str(item["rule"])] += 1

    return {
        "vault": str(vault),
        "checked_active": checked_active,
        "skipped_archive": skipped_archive,
        "issue_count": len(issues),
        "summary_by_rule": dict(summary_by_rule),
        "issues": issues,
    }


def format_report(report: Dict[str, object]) -> str:
    lines = [
        f"体检完成：共扫描 {report['checked_active']} 篇活跃笔记（跳过 {report['skipped_archive']} 篇归档），发现 {report['issue_count']} 处问题。"
    ]
    if report["issue_count"] == 0:
        lines.append("全部健康，未发现临时进度泄漏、过期笔记、补丁冲突或断链。")
        return "\n".join(lines)
    for idx, item in enumerate(report["issues"], 1):
        lines.append(f"{idx}. [{item['rule']}] {item['path']} — {item['detail']}")
    return "\n".join(lines)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint an Obsidian AI Long-Term Memory vault.")
    parser.add_argument("vault", help="Path to Obsidian vault directory")
    parser.add_argument("--review-days", type=int, default=90)
    parser.add_argument("--max-bytes", type=int, default=4000)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = lint_vault(
        Path(args.vault),
        default_review_days=args.review_days,
        max_bytes=args.max_bytes,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
