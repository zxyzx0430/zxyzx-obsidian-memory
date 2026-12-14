#!/usr/bin/env python3
"""Comprehensive automated test suite for zxyzx-obsidian-memory v2.1."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_ROOT = REPO_ROOT / "skills" / "obsidian-memory"
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from ai_index import build_index, read_stats, search_index  # noqa: E402
from init_vault import init_vault  # noqa: E402
from lint_vault import lint_vault  # noqa: E402
from memory_cli import apply_global_bridge, archive_item, backup_vault  # noqa: E402


class TestObsidianMemoryV21(unittest.TestCase):
    def test_self_contained_skill_layout(self):
        """Ensure npx skills add gets SKILL.md + scripts/ + templates/ inside skills/obsidian-memory/."""
        self.assertTrue((SKILL_ROOT / "SKILL.md").is_file())
        self.assertTrue((SKILL_ROOT / "scripts" / "memory_cli.py").is_file())
        self.assertTrue((SKILL_ROOT / "scripts" / "ai_index.py").is_file())
        self.assertTrue((SKILL_ROOT / "scripts" / "lint_vault.py").is_file())
        self.assertTrue((SKILL_ROOT / "templates" / "AGENTS.md").is_file())
        self.assertTrue((SKILL_ROOT / "templates" / ".ai-index" / "aliases.json").is_file())

    def test_init_vault_non_destructive_and_idf_ranking(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "IdfVault"
            init_vault(vault)

            # Create 10 generic notes mentioning "AI" and 1 rare note mentioning "分桶回滚" + "AI"
            for i in range(10):
                (vault / f"泛笔记{i}.md").write_text(
                    f"# 泛笔记{i}\n\nAI AI AI 日常通用记录 {i}。\n",
                    encoding="utf-8",
                )
            (vault / "精准笔记.md").write_text(
                "# 精准笔记\n\n使用 AI 做分桶回滚方案。\n",
                encoding="utf-8",
            )

            meta = build_index(vault)
            self.assertEqual(meta["alias_weight"], 0.65)
            self.assertEqual(meta["idf_formula"], "log((N + 1) / (df + 1)) + 1")

            # Rare keyword "分桶回滚" must outrank generic "AI" notes decisively
            hits = search_index(vault, "AI 分桶回滚", top_k=5)
            self.assertEqual(hits[0]["path"], "精准笔记.md")
            self.assertEqual(len(hits[0]["id"]), 16)

            # Re-running init_vault must not overwrite user edits
            custom = "# 保留我的真实档案\n"
            (vault / "01-我是谁.md").write_text(custom, encoding="utf-8")
            res2 = init_vault(vault)
            self.assertIn("01-我是谁.md", res2["skipped"])
            self.assertEqual((vault / "01-我是谁.md").read_text(encoding="utf-8"), custom)

    def test_aliases_wikilinks_and_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "GraphVault"
            init_vault(vault)

            # Synonym search via aliases.json: "翻车" -> expands to "踩坑/教训/避雷"
            hits = search_index(vault, "翻车", top_k=5)
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(hits[0]["path"], "03-踩坑.md")
            self.assertIn("AGENTS.md", hits[0]["related"])
            self.assertIn("02-项目状态.md", hits[0]["related"])

            # Archive excludes note from default search
            (vault / "旧火星计划.md").write_text("# 旧火星计划\n\n已交付的火星计划。\n", encoding="utf-8")
            build_index(vault)
            self.assertEqual(search_index(vault, "火星计划")[0]["path"], "旧火星计划.md")

            moved = archive_item(vault, "旧火星计划.md")
            self.assertTrue(moved["moved_to"].startswith("99-归档/"))
            self.assertEqual(search_index(vault, "火星计划", include_archive=False), [])
            archived_hits = search_index(vault, "火星计划", include_archive=True)
            self.assertEqual(len(archived_hits), 1)
            self.assertTrue(archived_hits[0]["archived"])

    def test_lint_all_five_rules_and_clean_starter_vault(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean = Path(tmp) / "CleanVault"
            init_vault(clean)
            self.assertEqual(lint_vault(clean)["issue_count"], 0)

            dirty = Path(tmp) / "DirtyVault"
            dirty.mkdir()
            big = "这是一段用来模拟超长膨胀笔记的重复测试内容。" * 150
            (dirty / "脏记忆.md").write_text(
                "---\ntags: [测试]\nupdated: 2025-01-01\nreview_days: 30\n---\n"
                "# 脏记忆\n\n目前待上线 WIP，关联 [[不存在笔记]]。\n\n## 更新记录\n补丁。\n\n"
                + big,
                encoding="utf-8",
            )
            (dirty / "sub").mkdir()
            (dirty / "sub" / "脏记忆.md").write_text("# 脏记忆\n\n重复标题。\n", encoding="utf-8")

            rules = set(lint_vault(dirty, today=date(2026, 12, 14))["summary_by_rule"].keys())
            for expected in (
                "ephemeral_status",
                "stale_note",
                "patch_section",
                "oversized_note",
                "broken_wikilink",
                "duplicate_title",
            ):
                self.assertIn(expected, rules)

    def test_global_bridge_link_idempotent_and_secret_guard_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "SafeVault"
            fake_home = Path(tmp) / "Home"
            init_vault(vault)

            # Global bridge link is idempotent (no duplicate blocks on re-run)
            apply_global_bridge(vault, ["claude", "codex", "gemini"], home_root=fake_home)
            apply_global_bridge(vault, ["claude", "codex", "gemini"], home_root=fake_home)
            claude_md = (fake_home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertEqual(claude_md.count("<!-- zxyzx-obsidian-memory:start -->"), 1)
            self.assertIn(str(vault.resolve()), claude_md)

            # Secret-leak guard blocks backup when an API key is present
            secret_note = vault / "测试密钥.md"
            secret_note.write_text("OPENAI_API_KEY=sk-proj-1234567890abcdefghij123456\n", encoding="utf-8")
            blocked = backup_vault(vault)
            self.assertTrue(blocked["blocked"])
            self.assertEqual(blocked["findings"][0]["path"], "测试密钥.md")

            # After removing secret, backup succeeds
            secret_note.unlink()
            subprocess.run(["git", "init", "-b", "main"], cwd=vault, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "tester"], cwd=vault, check=True)
            subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=vault, check=True)
            ok = backup_vault(vault, message="clean backup")
            self.assertFalse(ok["blocked"])
            self.assertTrue(ok["committed"])
            self.assertEqual(read_stats(vault)["bucket_count"], 256)

            # Installer dry-run works (PowerShell on Windows, bash on macOS/Linux)
            if sys.platform == "win32":
                cmd = [
                    "powershell",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(REPO_ROOT / "install-skills.ps1"),
                    "-DryRun",
                    "-InstallRoot",
                    tmp,
                ]
            else:
                cmd = ["bash", str(REPO_ROOT / "install-skills.sh"), "--dry-run", "--install-root", tmp]
            inst = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            )
            self.assertIn("obsidian-memory", inst.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
