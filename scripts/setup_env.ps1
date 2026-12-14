Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoDir = Split-Path -Parent $PSScriptRoot
$VenvDir = Join-Path $RepoDir ".venv"
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip = Join-Path $VenvDir "Scripts\pip.exe"
$ReqFile = Join-Path $RepoDir "requirements.txt"

if (-not (Test-Path $VenvPy)) {
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv venv --seed --no-python-downloads "$VenvDir"
    } else {
        python -m venv "$VenvDir"
    }
}

if (Get-Command uv -ErrorAction SilentlyContinue) {
    uv pip install --python "$VenvPy" -r "$ReqFile" "mcp>=2.3" "boto3"
} else {
    & "$VenvPip" install --no-input -r "$ReqFile" "mcp>=2.3" "boto3"
}

if ((Get-Command npm -ErrorAction SilentlyContinue) -and -not (Get-Command wrangler -ErrorAction SilentlyContinue)) {
    npm install -g --no-fund --no-audit wrangler
}

if (-not (Get-Command gitleaks -ErrorAction SilentlyContinue)) {
    Write-Host "Note: gitleaks is not installed. Install with: winget install Gitleaks.Gitleaks"
}

Write-Host ""
Write-Host "Environment ready in $RepoDir"
Write-Host "Activate with: & `"$VenvDir\Scripts\Activate.ps1`""
Write-Host "Run tests with: python `"$RepoDir\run_tests.py`"; pytest"
