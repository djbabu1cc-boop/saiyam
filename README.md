# PDF Text & OCR Extractor (100% Offline)

A standalone Python desktop application (packaged as a Windows `.exe`) that extracts text from digital and scanned PDFs **100% offline**, automatically falling back to high-DPI OCR per page when needed, cleaning up formatting, and reporting low-confidence OCR pages for easy verification.

> **Privacy Guarantee:** This application contains **no network or cloud code**. Every step—PDF inspection, 300 DPI rendering, OCR (`RapidOCR` or `Tesseract`), formatting, and saving output files—runs strictly locally on your machine.

---

## Features

- **Per-Page Digital vs. OCR Detection**
  - Inspects every page individually for selectable text and character density.
  - Handles mixed PDFs (some digital pages, some scanned/image-only pages) per page rather than all-or-nothing.
- **Automatic High-DPI OCR Fallback**
  - Renders scanned or low-density pages at configurable DPI (default **300 DPI**) via `pypdfium2` (no Poppler binary required).
  - Supports two offline OCR backends:
    - **RapidOCR (`rapidocr-onnxruntime`)** — pure-Python ONNX Runtime backend bundled directly inside the `.exe` (works out of the box with zero extra installs).
    - **Tesseract OCR (`pytesseract`)** — automatically detected if installed locally on your system.
- **Clean Formatting & Structure Preservation**
  - Merges broken line wraps and repairs hyphenated words across line breaks.
  - Optionally strips recurring headers/footers and standalone page numbers.
  - Detects headings (`##`), basic pipe tables (`| col | col |`), and inserts `<!-- Page N -->` / `---` markers in Markdown.
  - Exports `.md`, `.txt`, `.json` (with per-page metadata, character density, and OCR flags), or formatted `.xlsx` (Excel workbook with `Summary` and `Pages` sheets), plus an optional `manifest.json` summary.
- **Desktop GUI & CLI**
  - Clean `tkinter`/`ttk` GUI with file/folder picker, output format selector, OCR DPI & low-confidence threshold controls, progress bar, live log, and a **Low-Confidence OCR Pages** report tab.
  - Minimal CLI mode for scripting and batch automation.

---

## Project Layout

```text
.
├── assets/                     # Application icon (icon.ico)
├── src/
│   ├── __init__.py             # App name & version
│   ├── __main__.py             # python -m src entry point
│   ├── cli.py                  # Command-line interface
│   ├── config.py               # AppConfig & optional .env loader
│   ├── extractor.py            # Per-page PDF extraction & OCR fallback
│   ├── formatter.py            # Cleanup, Markdown/TXT/JSON & manifest writer
│   ├── gui.py                  # Desktop GUI (tkinter/ttk)
│   ├── models.py               # PageResult & DocumentResult dataclasses
│   └── ocr.py                  # RapidOCR / Tesseract auto-detection & runner
├── tests/
│   └── test_pdf_ocr_app.py     # Unit tests
├── .github/workflows/
│   └── build-pdf-ocr-extractor.yml  # Automated Windows .exe build workflow
├── build.bat / build.ps1       # Local Windows PyInstaller build scripts
├── extractor.spec              # PyInstaller spec (bundles rapidocr models)
├── requirements.txt            # Runtime dependencies
├── run_extractor.py            # Top-level PyInstaller entry point
└── .env.example                # Optional TESSERACT_CMD configuration
```

---

## Quick Start (Download Prebuilt Windows `.exe`)

1. Open the **Actions** tab on GitHub and click the latest successful **Build PDF Text & OCR Extractor EXE** run.
2. Sign in to GitHub if prompted, scroll to **Artifacts**, and download **`PDFTextOCRExtractor-windows`**.
3. Extract the `.zip` archive and double-click **`PDFTextOCRExtractor.exe`**.

---

## Local Setup & Testing

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests/test_pdf_ocr_app.py -v
```

### Check Available OCR Backend

```bash
python -m src --check-ocr
```

### Optional: Installing Tesseract OCR on Windows

RapidOCR works out of the box with no external binary. If you also want to use Tesseract:
1. Download from https://github.com/UB-Mannheim/tesseract/wiki
2. Install and add `C:\Program Files\Tesseract-OCR` to `PATH` (or set `TESSERACT_CMD` in a local `.env` file).

---

## Usage

### Desktop GUI

```bash
python -m src --gui
```

1. Click **Pick PDF** or **Pick Folder** to select input files.
2. Choose your **Output Directory** and **Format** (`md`, `txt`, or `json`).
3. Adjust **Enable OCR** (checked by default; uncheck for fast digital-text-only extraction), **OCR Engine** (`auto`, `tesseract`, `rapidocr`), **OCR DPI** (default `300`), and **Low-Conf %** threshold (default `70`).
4. Toggle header/footer stripping, page number stripping, page markers, and `manifest.json`.
5. Click **Extract PDFs**. Watch the **Live Log** and inspect flagged scans in the **Low-Confidence OCR Pages** tab.

### Command-Line Interface (CLI)

```bash
# Extract a single PDF or folder to Markdown
python -m src --input path/to/pdfs --output extracted_output --format md

# Extract to JSON with custom DPI and confidence threshold
python -m src --input scan.pdf --output out --format json --dpi 300 --low-conf 75

# Extract to a formatted Excel workbook (.xlsx with Summary and Pages sheets)
python -m src --input path/to/pdfs --output out --format xlsx

# Keep recurring headers/footers and page numbers
python -m src --input doc.pdf --output out --no-strip-headers --no-strip-page-numbers

# Disable OCR (fast digital-text-only extraction)
python -m src --input doc.pdf --output out --no-ocr
```

---

## Building the Standalone Windows `.exe` Locally

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
# or:
.\build.bat
```

The compiled executable is written to:

```text
dist\PDFTextOCRExtractor.exe
```

`extractor.spec` automatically bundles `rapidocr_onnxruntime` (`config.yaml` and ONNX models) so offline OCR works out of the box on machines without Python installed.

---

## License

MIT License — see [LICENSE](LICENSE).
