# Build standalone Windows .exe for PDF Text & OCR Extractor
# Usage:  powershell -ExecutionPolicy Bypass -File .\build.ps1

$ErrorActionPreference = "Stop"

Write-Host "=== PDF Text & OCR Extractor Build ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment (.venv)..." -ForegroundColor Yellow
    python -m venv .venv
}

$venvPython = ".\.venv\Scripts\python.exe"
$venvPip = ".\.venv\Scripts\pip.exe"

Write-Host "Installing dependencies..." -ForegroundColor Yellow
& $venvPip install --upgrade pip
& $venvPip install -r requirements.txt pyinstaller

Write-Host "Running PyInstaller..." -ForegroundColor Yellow
& $venvPython -m PyInstaller --clean --noconfirm extractor.spec

if (Test-Path "dist\PDFTextOCRExtractor.exe") {
    Write-Host "SUCCESS: Built dist\PDFTextOCRExtractor.exe" -ForegroundColor Green
    Write-Host "Note: Tesseract OCR is optional if RapidOCR is installed." -ForegroundColor Gray
    Write-Host "If using Tesseract, install it from https://github.com/UB-Mannheim/tesseract/wiki" -ForegroundColor Gray
} else {
    Write-Error "Build failed: dist\PDFTextOCRExtractor.exe not found."
}
