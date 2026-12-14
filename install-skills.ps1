<#
.SYNOPSIS
  One-command cross-IDE Skill installer for zxyzx-obsidian-memory (Claude Code / Codex / Gemini / Cursor).
  Copies the self-contained skills\obsidian-memory\ folder (SKILL.md + scripts\ + templates\).
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\install-skills.ps1
  powershell -ExecutionPolicy Bypass -File .\install-skills.ps1 -Target claude -DryRun
#>
param(
  [ValidateSet("claude", "agents", "gemini", "cursor", "all")]
  [string]$Target = "all",
  [string]$InstallRoot = $HOME,
  [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillName = "obsidian-memory"
$Src = Join-Path $RepoRoot "skills\$SkillName"
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"

if (-not (Test-Path $Src)) {
  throw "Source skill folder is missing: $Src"
}

$Dirs = switch ($Target) {
  "claude" { @((Join-Path $InstallRoot ".claude\skills")) }
  "agents" { @((Join-Path $InstallRoot ".agents\skills")) }
  "gemini" { @((Join-Path $InstallRoot ".gemini\skills")) }
  "cursor" { @((Join-Path $InstallRoot ".cursor\skills")) }
  "all" {
    @(
      (Join-Path $InstallRoot ".claude\skills"),
      (Join-Path $InstallRoot ".agents\skills"),
      (Join-Path $InstallRoot ".gemini\skills"),
      (Join-Path $InstallRoot ".cursor\skills")
    )
  }
}

foreach ($Dest in $Dirs) {
  $Dst = Join-Path $Dest $SkillName
  if ($DryRun) {
    Write-Host "[DRY-RUN] install self-contained $Src -> $Dst"
    continue
  }

  New-Item -ItemType Directory -Force -Path $Dest | Out-Null
  if (Test-Path $Dst) {
    $BackupRoot = Join-Path $Dest "_backup"
    New-Item -ItemType Directory -Force -Path $BackupRoot | Out-Null
    $BackupPath = Join-Path $BackupRoot "$SkillName-$Timestamp"
    Move-Item -Path $Dst -Destination $BackupPath
    Write-Host "[BACKUP] $Dst -> $BackupPath"
  }

  Copy-Item -Recurse -Force -Path $Src -Destination $Dst
  Write-Host "[INSTALLED] $Dst"
}
