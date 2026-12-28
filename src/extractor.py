"""Per-page PDF text extraction with automatic high-DPI OCR fallback."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .models import DocumentResult, PageResult
from .ocr import OCREngine

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int, str], None]  # (current_page, total_pages, message)


def _page_area_thousand_sq_pt(page: object) -> float:
    """Compute approximate page area in thousands of square PDF points."""
    try:
        box = page.mediabox  # type: ignore[attr-defined]
        width = float(box.width)
        height = float(box.height)
        area = abs(width * height) / 1000.0
        return area if area > 0 else 480.0
    except Exception:
        # Fallback: US Letter (~612 x 792 pt = 484.7k sq pt)
        return 484.7


def _extract_digital_text(page: object) -> str:
    """Extract selectable text preserving basic reading order / layout where supported."""
    try:
        text = page.extract_text(extraction_mode="layout")  # type: ignore[attr-defined]
        if text and text.strip():
            return text
    except (TypeError, ValueError, Exception):
        pass
    try:
        return page.extract_text() or ""  # type: ignore[attr-defined]
    except Exception:
        return ""


def _render_page_image(pdf_path: Path, page_index: int, dpi: int) -> object:
    """Render a single PDF page (0-indexed) to a PIL Image using pypdfium2.

    Uses pypdfium2 so Poppler is NOT required on Windows.
    """
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        page = doc[page_index]
        scale = dpi / 72.0
        bitmap = page.render(scale=scale)
        pil_image = bitmap.to_pil()
        page.close()
        return pil_image
    finally:
        doc.close()


class PDFExtractor:
    """Extracts text from PDFs with per-page digital vs. OCR detection."""

    def __init__(
        self,
        *,
        min_digital_chars: int = 40,
        min_char_density: float = 0.05,
        enable_ocr: bool = True,
        ocr_dpi: int = 300,
        ocr_engine: str = "auto",
        ocr_language: str = "eng",
        low_confidence_threshold: float = 70.0,
        tesseract_cmd: str = "",
    ) -> None:
        self.min_digital_chars = min_digital_chars
        self.min_char_density = min_char_density
        self.enable_ocr = enable_ocr
        self.ocr_dpi = ocr_dpi
        self.low_confidence_threshold = low_confidence_threshold
        self.ocr = OCREngine(
            preferred_engine=ocr_engine,
            language=ocr_language,
            tesseract_cmd=tesseract_cmd,
        )

    def extract(
        self,
        pdf_path: str | Path,
        progress_cb: ProgressCallback | None = None,
    ) -> DocumentResult:
        """Extract all pages from a PDF file with robust error handling."""
        path = Path(pdf_path)
        if not path.is_file():
            return DocumentResult(
                source_path=str(path),
                file_name=path.name,
                total_pages=0,
                digital_pages=0,
                ocr_pages=0,
                failed_pages=0,
                low_confidence_pages=[],
                pages=[],
                errors=[f"File not found: {path}"],
            )

        try:
            reader = PdfReader(str(path), strict=False)
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception as exc:
                    return DocumentResult(
                        source_path=str(path),
                        file_name=path.name,
                        total_pages=0,
                        digital_pages=0,
                        ocr_pages=0,
                        failed_pages=0,
                        low_confidence_pages=[],
                        pages=[],
                        errors=[f"PDF is password-protected and could not be decrypted: {exc}"],
                    )
        except (PdfReadError, OSError, Exception) as exc:
            return DocumentResult(
                source_path=str(path),
                file_name=path.name,
                total_pages=0,
                digital_pages=0,
                ocr_pages=0,
                failed_pages=0,
                low_confidence_pages=[],
                pages=[],
                errors=[f"Failed to open PDF (corrupt or unreadable): {exc}"],
            )

        total_pages = len(reader.pages)
        metadata: dict[str, str] = {}
        try:
            if reader.metadata:
                for key in ("/Title", "/Author", "/Subject", "/Creator"):
                    val = reader.metadata.get(key)
                    if val:
                        metadata[key.lstrip("/").lower()] = str(val)
        except Exception:
            pass

        pages: list[PageResult] = []
        digital_count = 0
        ocr_count = 0
        failed_count = 0
        low_conf_report: list[dict[str, object]] = []
        doc_errors: list[str] = []

        for idx in range(total_pages):
            page_num = idx + 1
            if progress_cb:
                progress_cb(page_num, total_pages, f"{path.name}: inspecting page {page_num}/{total_pages}")

            try:
                page = reader.pages[idx]
                raw_text = _extract_digital_text(page)
                stripped = raw_text.strip()
                char_count = len(stripped)
                area = _page_area_thousand_sq_pt(page)
                density = round(char_count / area, 4)

                needs_ocr = (char_count < self.min_digital_chars) or (density < self.min_char_density)

                if not needs_ocr or not self.enable_ocr:
                    digital_count += 1
                    warnings = (
                        ["OCR skipped (disabled by user)."]
                        if (needs_ocr and not self.enable_ocr)
                        else []
                    )
                    pages.append(
                        PageResult(
                            page_number=page_num,
                            text=raw_text,
                            method="digital",
                            char_count=char_count,
                            char_density=density,
                            warnings=warnings,
                        )
                    )
                    continue

                # Automatic OCR fallback for scanned / image-only / low-density page
                if progress_cb:
                    progress_cb(
                        page_num,
                        total_pages,
                        f"{path.name}: page {page_num} low digital text ({char_count} chars), running OCR @ {self.ocr_dpi} DPI...",
                    )

                if not self.ocr.is_available():
                    warn = "OCR needed for this page, but no OCR engine is available."
                    doc_errors.append(f"Page {page_num}: {warn}")
                    digital_count += 1 if char_count > 0 else 0
                    pages.append(
                        PageResult(
                            page_number=page_num,
                            text=raw_text,
                            method="digital" if char_count > 0 else "ocr",
                            char_count=char_count,
                            char_density=density,
                            low_confidence=True,
                            warnings=[warn],
                            error=None if char_count > 0 else self.ocr.status.message,
                        )
                    )
                    low_conf_report.append(
                        {
                            "file": path.name,
                            "page": page_num,
                            "confidence": 0.0,
                            "reason": warn,
                        }
                    )
                    if char_count == 0:
                        failed_count += 1
                    continue

                image = _render_page_image(path, idx, self.ocr_dpi)
                ocr_text, confidence, engine_name = self.ocr.run_ocr(image)
                ocr_chars = len(ocr_text.strip())
                ocr_density = round(ocr_chars / area, 4)
                is_low_conf = confidence is not None and confidence < self.low_confidence_threshold

                ocr_count += 1
                warnings: list[str] = []
                if is_low_conf:
                    warnings.append(
                        f"Low OCR confidence ({confidence:.1f}% < {self.low_confidence_threshold:.1f}%)"
                    )
                    low_conf_report.append(
                        {
                            "file": path.name,
                            "page": page_num,
                            "confidence": confidence,
                            "reason": warnings[-1],
                        }
                    )
                if ocr_chars == 0:
                    warnings.append("OCR produced no text on this page.")

                pages.append(
                    PageResult(
                        page_number=page_num,
                        text=ocr_text,
                        method="ocr",
                        char_count=ocr_chars,
                        char_density=ocr_density,
                        ocr_engine=engine_name,
                        ocr_confidence=confidence,
                        low_confidence=is_low_conf,
                        warnings=warnings,
                    )
                )

            except Exception as exc:
                failed_count += 1
                err_msg = f"Page {page_num} failed: {exc}"
                logger.exception(err_msg)
                doc_errors.append(err_msg)
                pages.append(
                    PageResult(
                        page_number=page_num,
                        text="",
                        method="error",
                        char_count=0,
                        char_density=0.0,
                        error=str(exc),
                    )
                )

        return DocumentResult(
            source_path=str(path),
            file_name=path.name,
            total_pages=total_pages,
            digital_pages=digital_count,
            ocr_pages=ocr_count,
            failed_pages=failed_count,
            low_confidence_pages=low_conf_report,
            pages=pages,
            errors=doc_errors,
            metadata=metadata,
        )
