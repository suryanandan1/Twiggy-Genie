# Runs every lint check, test and build that CI runs, on your own machine.
#
# Usage (from the repository root, in Windows PowerShell):
#   powershell -ExecutionPolicy Bypass -File scripts\check.ps1
#
# Needs: backend\.venv with requirements-dev.txt installed, and
#        frontend\node_modules (run "npm install" in frontend\ once).
#        The browser tests also need Chromium: run
#        "npx playwright install chromium" in frontend\ once.

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot

function Invoke-Step {
    param([string]$Name, [scriptblock]$Command)
    Write-Host ""
    Write-Host "==> $Name" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "FAILED: $Name (exit code $LASTEXITCODE)"
    }
}

Push-Location (Join-Path $repoRoot 'backend')
try {
    $python = '.\.venv\Scripts\python.exe'
    Invoke-Step 'Backend: lint (ruff check)' { & $python -m ruff check . }
    Invoke-Step 'Backend: formatting (ruff format --check)' { & $python -m ruff format --check . }
    # The dataset is downloaded, not committed. Fetch it once with
    # "python scripts\fetch_dataset.py"; without it, its tests are skipped.
    if (Test-Path '..\data\raw\twiggy_genie_v1\dishes.json') {
        Invoke-Step 'Dataset: validate' { & $python scripts\validate_dataset.py }
    }
    else {
        Write-Host ""
        Write-Host "==> Dataset not downloaded: skipping validation (run python scripts\fetch_dataset.py)" -ForegroundColor Yellow
    }
    Invoke-Step 'Backend: tests (pytest)' { & $python -m pytest }
}
finally {
    Pop-Location
}

Push-Location (Join-Path $repoRoot 'frontend')
try {
    Invoke-Step 'Frontend: lint (eslint)' { npm run lint }
    Invoke-Step 'Frontend: formatting (prettier)' { npm run format:check }
    Invoke-Step 'Frontend: type-check (tsc)' { npm run typecheck }
    Invoke-Step 'Frontend: tests (vitest)' { npm test }
    Invoke-Step 'Frontend: production build (vite)' { npm run build }
    # They order from the official catalogue, on a temporary database.
    if (Test-Path '..\data\processed\dishes.json') {
        Invoke-Step 'Browser tests (playwright)' { npm run test:e2e }
    }
    else {
        Write-Host ""
        Write-Host "==> Dataset not prepared: skipping the browser tests (run python scripts\fetch_dataset.py, then prepare_dataset.py)" -ForegroundColor Yellow
    }
}
finally {
    Pop-Location
}

Write-Host ""
Write-Host "All checks passed." -ForegroundColor Green
