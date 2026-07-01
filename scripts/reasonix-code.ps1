# reasonix-code.ps1 — Reasonix launcher with Claude memory sync
param(
    [string]$Target = "."
)

Write-Host ""
Write-Host "  ══════════════════════════════════════" -ForegroundColor Cyan
Write-Host "   Reasonix + Claude shared memory" -ForegroundColor Cyan
Write-Host "  ══════════════════════════════════════" -ForegroundColor Cyan
Write-Host ""

# git pull to sync latest memories from Claude/Codex
$repo = "$env:USERPROFILE\claude-memory"
if (Test-Path $repo) {
    Write-Host "  [sync] pulling latest memories..." -ForegroundColor DarkGray
    git -C $repo pull --rebase 2>&1 | Out-Null
    Write-Host "  [sync] done." -ForegroundColor DarkGray
}

Write-Host ""
Write-Host "  Tip: type /skill claude-memory to load shared knowledge" -ForegroundColor DarkYellow
Write-Host ""

reasonix code $Target
