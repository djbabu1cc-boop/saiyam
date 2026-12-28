@echo off
setlocal
echo === PDF Text ^& OCR Extractor Build ===

if not exist .venv (
    echo Creating virtual environment (.venv)...
    python -m venv .venv
)

call .venv\Scripts\activate.bat
pip install --upgrade pip
pip install -r requirements.txt pyinstaller

pyinstaller --clean --noconfirm extractor.spec

if exist dist\PDFTextOCRExtractor.exe (
    echo SUCCESS: Built dist\PDFTextOCRExtractor.exe
) else (
    echo ERROR: Build failed.
    exit /b 1
)
