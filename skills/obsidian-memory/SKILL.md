---
name: obsidian-memory
description: 用纯文本 Obsidian + .ai-index 256分桶IDF同义词双链索引 + 5项防蠢体检 + 跨项目全局桥接 + 密钥防护Git备份，给所有 AI（Claude Code / Codex / Gemini / Cursor）装上共用长期记忆。支持自然语言触发建库、查记忆、收工写回、体检、归档与私有仓库备份。
---

# Obsidian AI 长期记忆 Skill（v2.1 自包含版）

把所有 AI 变成你的纯文本外脑：Obsidian 管存，`.ai-index` 管精准找，`lint` 管防变蠢，`link` 管跨项目自动连上，Git 管云端存档与回滚。

> 运行命令前自动检测可用解释器：macOS/Linux 通常为 `python3`，Windows 通常为 `python`（以下示例以 `<py>` 表示）。脚本均在当前 Skill 目录的 `scripts/memory_cli.py` 内。

## 自然语言触发映射（无需背命令）

| 用户怎么说 | 执行动作 | 对应命令 |
| :--- | :--- | :--- |
| 「帮我建一个 Obsidian 长期记忆库」 | 无损初始化三块目录 + 同义词表 + 索引 | `<py> scripts/memory_cli.py init "<路径>"` |
| 「让所有 AI 换项目也能自动找到这个库」 | 生成或写入 2 行全局入口桥接（Claude/Codex/Gemini） | `<py> scripts/memory_cli.py link "<路径>" [--apply]` |
| 「查一下我之前怎么定/踩过什么坑」 | IDF + 同义词扩展 + 双链邻居检索，只读前 2–3 篇原文 | `<py> scripts/memory_cli.py --vault "<路径>" search "<关键词>" --top 5` |
| 「给我的记忆库做一次体检」 | 运行 5 项防变蠢巡检并汇报问题清单 | `<py> scripts/memory_cli.py lint "<路径>"` |
| 「收工 / 把今天拍板的决定记一下」 | 按两条写入红线更新笔记后重建索引 | 更新笔记后运行 `<py> scripts/memory_cli.py build "<路径>"` |
| 「这个项目做完了，帮我归档」 | 移入 `99-归档/YYYY-MM/` 并自动移出默认搜索 | `<py> scripts/memory_cli.py --vault "<路径>" archive "<相对路径>"` |
| 「帮我用 Git 备份一下记忆库」 | 扫描防 API Key 泄露后本地提交（推送前确认私有库） | `<py> scripts/memory_cli.py --vault "<路径>" backup` |

> 可设置环境变量 `OBSIDIAN_VAULT_PATH` 省去每次传 `--vault`。

## 1. 开工最小读取顺序（禁止一次性加载全库）
1. 先读 `AGENTS.md`（总规矩与写入红线）和 `01-我是谁.md`（身份、偏好、雷区）。
2. 再读 `02-项目状态.md` 摘要；需要查具体历史资料时，**必须先跑 `memory_cli.py search`**，只按需读取命中的 2–3 篇原文（可顺着返回的 `关联双链` 跳转）。
3. `99-归档/` 默认移出检索，只有用户明确要求翻旧账时才加 `--include-archive`。

## 2. 两条写入红线（防记忆越用越蠢）
只有满足以下任一条件才允许写回长期记忆：
1. **用户明确拍板的重要决定**（路线选择、长期偏好、原则变更）。
2. **经过真实测试、上线或验证的结果与踩坑记录**。

严禁写入：未确认的聊天草稿、闲聊过程，以及频繁变化的实时代码/任务进度（实时进度直接去代码库或看板现查）。

## 3. 修改、体检与安全边界
- **改原句不打补丁**：发现旧规则或结论过时，直接改写原句或删除，绝不在末尾追加补丁小节。
- **每周清理**：跑一次 `lint` 抓出临时进度词泄漏、过期笔记、末尾补丁、超长膨胀笔记和断链双链；合并重复笔记、压缩长记录、归档已完成项目，然后 `build` 重建索引。
- **隐私与诚实边界**：本 Skill 不是后台自动读心的魔法，只在协作干活时按规矩读写；`backup` 内置常见 API Key / Token / 私钥拦截，且涉及个人隐私的记忆库请务必托管为 **GitHub 私有仓库（Private）**。
