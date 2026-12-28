"""Command-line interface for Offline PDF Text & OCR Extractor."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import AppConfig
from .extractor import PDFExtractor
from .formatter import write_document_output, write_manifest
from .ocr import detect_ocr_status


def collect_pdf_files(input_path: Path) -> list[Path]:
    """Return a sorted list of PDF files from a file or directory path."""
    if input_path.is_file():
        return [input_path]
    if input_path.is_dir():
        return sorted(p for p in input_path.rglob("*.pdf") if p.is_file())
    return []


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdf-ocr-extractor",
        description="Offline PDF text extractor with automatic per-page OCR fallback.",
    )
    parser.add_argument("--input", "-i", help="PDF file or folder containing PDFs.")
    parser.add_argument("--output", "-o", default="extracted_output", help="Output directory (default: extracted_output).")
    parser.add_argument("--format", "-f", choices=["md", "txt", "json", "xlsx"], default="md", help="Output format (default: md).")
    parser.add_argument("--dpi", type=int, default=300, help="OCR render DPI for scanned pages (default: 300).")
    parser.add_argument("--ocr-engine", choices=["auto", "tesseract", "rapidocr"], default="auto", help="OCR backend (default: auto).")
    parser.add_argument("--ocr-lang", default="eng", help="OCR language code for Tesseract (default: eng).")
    parser.add_argument("--min-chars", type=int, default=40, help="Min digital chars before OCR fallback (default: 40).")
    parser.add_argument("--low-conf", type=float, default=70.0, help="Low-confidence OCR threshold percent (default: 70.0).")
    parser.add_argument("--no-strip-headers", action="store_true", help="Keep recurring headers and footers.")
    parser.add_argument("--no-strip-page-numbers", action="store_true", help="Keep standalone page numbers.")
    parser.add_argument("--no-page-markers", action="store_true", help="Omit page markers in .md/.txt output.")
    parser.add_argument("--no-manifest", action="store_true", help="Skip generating manifest.json.")
    parser.add_argument("--check-ocr", action="store_true", help="Print OCR backend detection status and exit.")
    parser.add_argument("--gui", action="store_true", help="Force launch the desktop GUI.")
    return parser


def run_cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    cfg = AppConfig.from_env_and_file()

    if args.check_ocr:
        status = detect_ocr_status(args.ocr_engine, cfg.tesseract_cmd)
        print(status.message)
        return 0 if status.active_engine else 1

    if args.gui or not args.input:
        from .gui import launch_gui

        launch_gui()
        return 0

    input_path = Path(args.input)
    pdfs = collect_pdf_files(input_path)
    if not pdfs:
        print(f"ERROR: No PDF files found at: {input_path}", file=sys.stderr)
        return 2

    extractor = PDFExtractor(
        min_digital_chars=args.min_chars,
        min_char_density=cfg.min_char_density,
        enable_ocr=not args.no_ocr,
        ocr_dpi=args.dpi,
        ocr_engine=args.ocr_engine,
        ocr_language=args.ocr_lang,
        low_confidence_threshold=args.low_conf,
        tesseract_cmd=cfg.tesseract_cmd,
    )

    output_dir = Path(args.output)
    docs = []
    out_files: list[Path] = []
    low_conf_all = []

    for pdf in pdfs:
        print(f"Extracting: {pdf}")
        doc = extractor.extract(
            pdf,
            progress_cb=lambda cur, tot, msg: print(f"  [{cur}/{tot}] {msg}"),
        )
        docs.append(doc)
        if doc.errors:
            for err in doc.errors:
                print(f"  WARNING: {err}", file=sys.stderr)
        out_file = write_document_output(
            doc,
            output_dir,
            output_format=args.format,
            strip_headers_footers=not args.no_strip_headers,
            strip_page_numbers=not args.no_strip_page_numbers,
            include_page_markers=not args.no_page_markers,
        )
        out_files.append(out_file)
        low_conf_all.extend(doc.low_confidence_pages)
        print(
            f"  -> Wrote {out_file} "
            f"(pages={doc.total_pages}, digital={doc.digital_pages}, ocr={doc.ocr_pages}, failed={doc.failed_pages})"
        )

    if not args.no_manifest:
        manifest_path = write_manifest(docs, out_files, output_dir)
        out_files.append(manifest_path)
        print(f"  -> Wrote manifest: {manifest_path}")

    if low_conf_all:
        print(f"\nLow-confidence OCR pages ({len(low_conf_all)}):")
        for item in low_conf_all:
            print(f"  - {item['file']} p.{item['page']}: {item['confidence']}% ({item['reason']})")

    return 0


if __name__ == "__main__":
    raise SystemExit(run_cli())
