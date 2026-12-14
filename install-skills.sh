#!/usr/bin/env bash
# One-command cross-IDE Skill installer for zxyzx-obsidian-memory (Claude Code / Codex / Gemini / Cursor)
# Copies the self-contained skills/obsidian-memory/ folder (SKILL.md + scripts/ + templates/).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="all"
INSTALL_ROOT="${HOME}"
DRY_RUN=0
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET="$2"; shift 2 ;;
    --install-root) INSTALL_ROOT="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    *) echo "Usage: bash install-skills.sh [--target claude|agents|gemini|cursor|all] [--install-root PATH] [--dry-run]" >&2; exit 2 ;;
  esac
done

DIRS=()
case "$TARGET" in
  claude) DIRS=("${INSTALL_ROOT}/.claude/skills") ;;
  agents) DIRS=("${INSTALL_ROOT}/.agents/skills") ;;
  gemini) DIRS=("${INSTALL_ROOT}/.gemini/skills") ;;
  cursor) DIRS=("${INSTALL_ROOT}/.cursor/skills") ;;
  all)    DIRS=("${INSTALL_ROOT}/.claude/skills" "${INSTALL_ROOT}/.agents/skills" "${INSTALL_ROOT}/.gemini/skills" "${INSTALL_ROOT}/.cursor/skills") ;;
  *) echo "Unknown target: $TARGET" >&2; exit 2 ;;
esac

SKILL_NAME="obsidian-memory"
SRC="${REPO_ROOT}/skills/${SKILL_NAME}"
if [[ ! -d "$SRC" ]]; then
  echo "Source skill folder is missing: $SRC" >&2
  exit 1
fi

for dest in "${DIRS[@]}"; do
  dst="${dest}/${SKILL_NAME}"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[DRY-RUN] install self-contained ${SRC} -> ${dst}"
    continue
  fi

  mkdir -p "$dest"
  if [[ -d "$dst" ]]; then
    backup_root="${dest}/_backup"
    mkdir -p "$backup_root"
    backup="${backup_root}/${SKILL_NAME}-${TIMESTAMP}"
    mv "$dst" "$backup"
    echo "[BACKUP] ${dst} -> ${backup}"
  fi

  cp -R "$SRC" "$dst"
  echo "[INSTALLED] ${dst}"
done
