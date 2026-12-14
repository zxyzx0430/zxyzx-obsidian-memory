# zxyzx-obsidian-memory (v2.1)

> 用纯文本 Obsidian + `.ai-index` 256 分桶 IDF 本地索引 + 5 项防蠢体检 + Git，把所有 AI（Claude Code / Codex / Gemini / Cursor）变成你的外脑。

零第三方依赖（纯 Python 3 标准库）、自包含 Agent Skill 目录（完整支持 `npx skills add`）、Windows / macOS / Linux 跨平台 UTF-8 兼容，脱敏提炼自作者日常运行中的 **3,652 篇** Obsidian 私有知识库。

## 核心亮点

- **生产级 IDF 256 分桶索引（防爆 Token）**：`doc_id = SHA256(path)[:16]`、`bucket = SHA1(keyword)[:2]`、`IDF = log((N + 1) / (df + 1)) + 1`，字段加权 `tags ×5, title ×4, headings ×3, path ×2, body ×1`，配合 `aliases.json`（权重 `0.65`）同义词扩展与 `[[双链]]` 双向关联返回。查询只读命中的几个桶，绝不扫全库。
- **真能跑的 5 项防变蠢体检（`lint`）**：一键抓出临时进度/草稿词泄漏、超保鲜期未复核笔记、末尾打补丁小节、超长膨胀笔记、断链双链与同名重复笔记。
- **跨项目全局桥接（`link`）**：一键生成或写入 2 行全局入口到 `~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md`，换任何项目文件夹新开对话都能自动找到你的记忆库。
- **防密钥泄露 Git 备份（`backup`）**：提交前自动扫描常见 API Key / Token / 私钥前缀，命中直接拦截并报错行号，防止把私密凭据误推到 GitHub。

## 最快上手：一句话发给你的 AI

不想折腾脚本，直接把下面这段完整总指令发给你的 AI 工具即可：

> 帮我在本地建一个 Obsidian 知识库，作为所有 AI 共用的长期记忆。先建一份 `AGENTS.md` 当总规矩，并把目录分成三块：入口区放总规矩和我的个人档案（身份、偏好、雷区）；工作区放正在推的项目摘要、拍板决策和踩坑记录；归档区放已结束的老方案和旧草稿，默认移出检索。给全库建一层本地分桶索引（按标签、标题、小节、正文加权检索），以后每次开工前，必须先读 `AGENTS.md` 和个人档案，查资料时先搜索引，只按需读取命中的两三篇原文，禁止一次性加载全库。干完活，只把我明确拍板的决定、真跑通的结果更新进对应笔记，随口聊的草稿和会变的实时进度一律不写进长期记忆（实时进度直接去代码库或看板现查）；发现旧规则有误直接改写原句，不在末尾追加补丁；每周做一次清理，合并重复笔记并把长记录压缩成摘要，最后用 Git 同步到我的 GitHub 私有仓库留底。

## 一键安装 Skill

### 方式一：通过 `skills.sh`（兼容 40+ AI 客户端，推荐）
```bash
npx skills add zxyzx0430/zxyzx-obsidian-memory
```
（`skills/obsidian-memory/` 目录完全自包含 `SKILL.md`、`scripts/` 和 `templates/`，装完即用。）

### 方式二：本地脚本安装（无需 Node.js）
**macOS / Linux：**
```bash
git clone https://github.com/zxyzx0430/zxyzx-obsidian-memory.git
cd zxyzx-obsidian-memory
bash install-skills.sh
```

**Windows (PowerShell)：**
```powershell
git clone https://github.com/zxyzx0430/zxyzx-obsidian-memory.git
cd zxyzx-obsidian-memory
powershell -ExecutionPolicy Bypass -File .\install-skills.ps1
```

## 统一 CLI 用法（Windows 用 `python`，macOS/Linux 用 `python3`）

可先设置环境变量 `OBSIDIAN_VAULT_PATH` 省去每次传 `--vault`：

```bash
CLI="skills/obsidian-memory/scripts/memory_cli.py"

# 1. 无损初始化三块目录 + 同义词表 + 首建索引（绝不覆盖已有笔记）
python3 "$CLI" init "/path/to/your/ObsidianVault"

# 2. 跨项目全局桥接（打印 2 行配置；加 --apply 自动写入 Claude/Codex/Gemini 全局规则）
python3 "$CLI" link "/path/to/your/ObsidianVault"
python3 "$CLI" link "/path/to/your/ObsidianVault" --apply

# 3. IDF + 同义词 + 双链检索（不扫全库）
python3 "$CLI" --vault "/path/to/your/ObsidianVault" search "翻车" --top 5

# 4. 一键 5 项防变蠢体检
python3 "$CLI" lint "/path/to/your/ObsidianVault"

# 5. 已结束项目一键移入 99-归档/YYYY-MM/ 并移出默认搜索
python3 "$CLI" --vault "/path/to/your/ObsidianVault" archive "旧项目.md"

# 6. 密钥安全扫描 + Git 本地备份（推送前请确认远程为 Private 私有仓库）
python3 "$CLI" --vault "/path/to/your/ObsidianVault" backup
```

## 诚实边界与隐私提醒
- 它不是什么后台自动读心的魔法，只在你与 AI 协作干活时按 `AGENTS.md` 规矩读写。
- 涉及个人隐私的记忆库请**务必托管为 GitHub 私有仓库（Private）**，切勿误设为公开。

## 运行自动化测试
```bash
python3 tests/test_obsidian_memory.py
```

## License
MIT License © 2026 zxyzx0430
