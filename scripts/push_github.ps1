param(
  [string]$RemoteUrl = "https://github.com/nakulsmandhre/llm-reliability-security-sentinel.git",
  [string]$Branch = "main",
  [string]$Username = "nakulsmandhre"
)

$ErrorActionPreference = "Stop"

if (-not $env:GITHUB_TOKEN) {
  throw "Missing env var GITHUB_TOKEN (create a GitHub token with repo write access and set it for this shell)."
}

Set-Location (Resolve-Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) ".."))

if (-not (Test-Path .git)) {
  throw "No .git repo found. Run from the project root."
}

# Ensure remote exists
try { git remote get-url origin | Out-Null } catch { git remote add origin $RemoteUrl | Out-Null }
git remote set-url origin $RemoteUrl | Out-Null

# Ensure branch name
git branch -M $Branch | Out-Null

New-Item -ItemType Directory -Force -Path ".runtime" | Out-Null
$askpass = Resolve-Path ".runtime\\git_askpass.ps1"

@"
param([string]`$prompt)
if (`$prompt -match 'Username') { Write-Output '$Username' ; exit 0 }
Write-Output '$($env:GITHUB_TOKEN)'
"@ | Set-Content -Encoding utf8 $askpass

$env:GIT_ASKPASS = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$askpass`""
$env:GIT_TERMINAL_PROMPT = "0"

try {
  git push -u origin $Branch
} finally {
  Remove-Item -Force $askpass -ErrorAction SilentlyContinue
  Remove-Item -Force ".runtime\\git_askpass.ps1" -ErrorAction SilentlyContinue
  Remove-Item -Force ".runtime\\git_askpass.cmd" -ErrorAction SilentlyContinue
  Remove-Item -Force ".runtime\\git_askpass.bat" -ErrorAction SilentlyContinue
  Remove-Item -Force ".runtime\\git_askpass.sh" -ErrorAction SilentlyContinue
}

