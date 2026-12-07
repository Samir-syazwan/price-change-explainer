# Build the Windows installer by hand (the GitHub Actions workflow does the same on a v* tag).
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Version 1.0.0
# Needs: Python 3.12+ and Inno Setup 6 (https://jrsoftware.org/isdl.php). Run from the project folder.
param([string]$Version = "1.0.0")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install -q -r requirements-build.txt

# Never ship secrets or company data: stop if they would end up in the build inputs
if (Select-String -Path prompts\*, sample_data\* -Pattern 'sk-[A-Za-z0-9_-]{20,}' -List -ErrorAction SilentlyContinue) {
    throw "A key-like string was found in prompts or sample_data. Remove it before building."
}

Remove-Item -Recurse -Force build, dist\PriceChangeExplainer -ErrorAction SilentlyContinue
.\.venv\Scripts\python -m PyInstaller installer\PriceChangeExplainer.spec --noconfirm --distpath dist --workpath build

$iscc = @("$env:ProgramFiles(x86)\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
          "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { $iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source }
if (-not $iscc) { throw "Inno Setup 6 (ISCC.exe) not found. Install it, or use dist\PriceChangeExplainer\ as is." }
& $iscc "/DAppVersion=$Version" installer\PriceChangeExplainer.iss
Write-Host "Installer: dist\PriceChangeExplainer-Setup-$Version.exe"
