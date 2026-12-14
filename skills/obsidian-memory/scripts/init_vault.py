#!/usr/bin/env python3
"""
Non-destructive initializer for an Obsidian AI Long-Term Memory vault (v2.1).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from ai_index import build_index

DEFAULT_VAULT_GITIGNORE = """# Obsidian workspace & cache
.obsidian/workspace.json
.obsidian/workspace-mobile.json
.obsidian/cache
.trash/

# OS clutter
.DS_Store
Thumbs.db
"""


def find_templates_dir() -> Path:
    script_dir = Path(__file__).resolve().parent
    for cand in (script_dir.parent / "templates", script_dir / "templates"):
        if cand.is_dir():
            return cand
    raise FileNotFoundError("Could not locate templates/ directory next to scripts/.")


def init_vault(vault_path: Path, force: bool = False, build_idx: bool = True) -> dict:
    vault = vault_path.expanduser().resolve()
    vault.mkdir(parents=True, exist_ok=True)
    templates_dir = find_templates_dir()
    today_str = date.today().isoformat()

    created = []
    skipped = []

    for src in sorted(templates_dir.rglob("*")):
        if src.is_dir():
            continue
        rel = src.relative_to(templates_dir)
        dst = vault / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() and not force:
            skipped.append(rel.as_posix())
            continue
        if src.suffix.lower() == ".md":
            text = src.read_text(encoding="utf-8").replace("updated: 2026-01-01", f"updated: {today_str}")
            dst.write_text(text, encoding="utf-8")
        else:
            shutil.copy2(src, dst)
        created.append(rel.as_posix())

    gitignore = vault / ".gitignore"
    if not gitignore.exists() or force:
        gitignore.write_text(DEFAULT_VAULT_GITIGNORE, encoding="utf-8")
        created.append(".gitignore")
    else:
        skipped.append(".gitignore")

    meta = build_index(vault) if build_idx else None
    return {
        "vault": str(vault),
        "created": created,
        "skipped": skipped,
        "index_meta": meta,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Initialize a 3-zone Obsidian AI Long-Term Memory vault."
    )
    parser.add_argument("vault", help="Target directory for the Obsidian memory vault")
    parser.add_argument("--force", action="store_true", help="Overwrite existing template files")
    parser.add_argument("--no-index", action="store_true", help="Skip building initial .ai-index")
    args = parser.parse_args(argv)

    result = init_vault(Path(args.vault), force=args.force, build_idx=not args.no_index)
    print(f"Vault ready: {result['vault']}")
    if result["created"]:
        print(f"Created ({len(result['created'])}): {', '.join(result['created'])}")
    if result["skipped"]:
        print(f"Skipped existing ({len(result['skipped'])}): {', '.join(result['skipped'])}")
    if result["index_meta"]:
        m = result["index_meta"]
        print(
            f"Index built: {m['document_count']} docs "
            f"({m['active_count']} active, {m['archived_count']} archived), "
            f"{m['unique_keywords']} keywords across {m['bucket_count']} buckets."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
