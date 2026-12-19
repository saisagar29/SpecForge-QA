# Prepares and pushes the local SpecForge QA repository to GitHub.
# No token is stored in this script. Authenticate first with: gh auth login
param(
  [string]$Owner,
  [string]$Repo = "specforge-qa",
  [switch]$Private,
  [switch]$SkipCommit
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  throw "git is not installed."
}

if (-not $Owner) {
  $Owner = Read-Host "GitHub username or organisation"
}
if (-not $Owner) { throw "Owner is required." }

$repoUrl = "https://github.com/$Owner/$Repo.git"
$repoWeb = "https://github.com/$Owner/$Repo"

# Point the website's GitHub links at the real repository.
$configPath = Join-Path $PSScriptRoot "site/config.js"
if (Test-Path $configPath) {
  $config = Get-Content $configPath -Raw
  $config = $config -replace 'window\.SPECFORGE_REPO\s*=\s*"[^"]*"', "window.SPECFORGE_REPO = `"$repoWeb`""
  Set-Content -Path $configPath -Value $config -NoNewline
}

if (-not $SkipCommit) {
  git add -A
  $pending = git status --porcelain
  if ($pending) {
    git commit -m "Site: configure GitHub links for $Owner/$Repo"
  }
}

$existing = git remote get-url origin 2>$null
if ($LASTEXITCODE -eq 0 -and $existing) {
  git remote set-url origin $repoUrl
} else {
  git remote add origin $repoUrl
}

if (Get-Command gh -ErrorAction SilentlyContinue) {
  $auth = gh auth status 2>&1
  if ($LASTEXITCODE -ne 0) {
    Write-Host "GitHub CLI is installed but not authenticated. Run: gh auth login" -ForegroundColor Yellow
  } else {
    $visibility = if ($Private) { "--private" } else { "--public" }
    gh repo create "$Owner/$Repo" $visibility --source=. --remote=origin --push 2>$null
    if ($LASTEXITCODE -eq 0) {
      Write-Host "Created and pushed $repoWeb" -ForegroundColor Green
      Write-Host "Next: Settings > Pages > Source: GitHub Actions" -ForegroundColor Green
      exit 0
    }
  }
}

Write-Host "Pushing to $repoUrl" -ForegroundColor Cyan
git branch -M main
git push -u origin main

Write-Host "Done. If the repository did not exist yet, create it first at https://github.com/new" -ForegroundColor Yellow
Write-Host "Then enable Settings > Pages > Source: GitHub Actions" -ForegroundColor Green
