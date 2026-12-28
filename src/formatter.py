"""Text cleanup, structure preservation, and output rendering (.md, .txt, .json)."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .models import DocumentResult

_PAGE_NUM_RE = re.compile(
    r"^\s*(?:page\s+\d+(?:\s*(?:of|/)\s*\d+)?|\d+\s*(?:of|/)\s*\d+|-\s*\d+\s*-|\d+)\s*$",
    re.IGNORECASE,
)
_TABLE_COL_SPLIT_RE = re.compile(r"\s{2,}|\t+")


def _normalize_for_freq(line: str) -> str:
    """Normalize a line so recurring headers/footers with page numbers still match."""
    return re.sub(r"\d+", "#", line.strip().lower())


def detect_repeated_headers_footers(pages_text: list[str], min_pages: int = 3) -> set[str]:
    """Find normalized lines that appear at the very top or bottom of >=60% of pages."""
    if len(pages_text) < min_pages:
        return set()

    top_counts: Counter[str] = Counter()
    bottom_counts: Counter[str] = Counter()

    for text in pages_text:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue
        top_counts[_normalize_for_freq(lines[0])] += 1
        if len(lines) > 1:
            bottom_counts[_normalize_for_freq(lines[-1])] += 1

    threshold = max(min_pages, int(len(pages_text) * 0.6))
    repeated = {k for k, v in top_counts.items() if v >= threshold and k}
    repeated.update(k for k, v in bottom_counts.items() if v >= threshold and k)
    return repeated


def clean_page_text(
    text: str,
    *,
    strip_headers_footers: bool = True,
    strip_page_numbers: bool = True,
    repeated_lines: set[str] | None = None,
    markdown: bool = False,
) -> str:
    """Clean broken line wraps, optional headers/footers, and page numbers."""
    raw_lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").splitlines()]
    repeated = repeated_lines or set()

    filtered: list[str] = []
    for idx, line in enumerate(raw_lines):
        stripped = line.strip()
        if not stripped:
            filtered.append("")
            continue
        if strip_page_numbers and _PAGE_NUM_RE.match(stripped):
            # Only drop standalone page numbers near top or bottom of page
            if idx <= 2 or idx >= len(raw_lines) - 3:
                continue
        if strip_headers_footers and repeated and (idx <= 1 or idx >= len(raw_lines) - 2):
            if _normalize_for_freq(stripped) in repeated:
                continue
        filtered.append(line)

    # Collapse blocks into paragraphs / tables / headings
    blocks: list[list[str]] = []
    cur: list[str] = []
    for line in filtered:
        if not line.strip():
            if cur:
                blocks.append(cur)
                cur = []
        else:
            cur.append(line)
    if cur:
        blocks.append(cur)

    rendered_blocks: list[str] = []
    for block in blocks:
        if markdown and _looks_like_table(block):
            rendered_blocks.append(_format_markdown_table(block))
            continue

        if markdown and len(block) == 1 and _looks_like_heading(block[0]):
            heading = block[0].strip().rstrip(":")
            rendered_blocks.append(f"## {heading}")
            continue

        # Merge soft line wraps within a paragraph, keeping hyphenated words intact
        merged_lines: list[str] = []
        buf = ""
        for line in block:
            s = line.strip()
            if not buf:
                buf = s
            elif buf.endswith("-") and len(buf) > 1 and buf[-2].isalpha() and s and s[0].islower():
                buf = buf[:-1] + s
            elif _is_list_item(s):
                merged_lines.append(buf)
                buf = s
            else:
                buf = f"{buf} {s}"
        if buf:
            merged_lines.append(buf)
        rendered_blocks.append("\n".join(merged_lines))

    return "\n\n".join(rendered_blocks).strip()


def _is_list_item(line: str) -> bool:
    return bool(re.match(r"^(?:[-*•]\s+|\d+[.)]\s+)", line))


def _looks_like_heading(line: str) -> bool:
    s = line.strip()
    if len(s) < 3 or len(s) > 85:
        return False
    if s.endswith(".") and not s.isupper():
        return False
    if s.isupper() and any(ch.isalpha() for ch in s):
        return True
    if re.match(r"^(?:chapter|section|appendix|part)\s+\d+", s, re.IGNORECASE):
        return True
    return False


def _looks_like_table(block: list[str]) -> bool:
    if len(block) < 2:
        return False
    multi_col_rows = sum(1 for ln in block if len(_TABLE_COL_SPLIT_RE.split(ln.strip())) >= 2)
    return multi_col_rows >= 2 and multi_col_rows >= len(block) * 0.7


def _format_markdown_table(block: list[str]) -> str:
    rows = [[c.strip() for c in _TABLE_COL_SPLIT_RE.split(ln.strip())] for ln in block]
    col_count = max(len(r) for r in rows)
    if col_count < 2:
        return "\n".join(ln.strip() for ln in block)

    padded = [r + [""] * (col_count - len(r)) for r in rows]
    header = "| " + " | ".join(padded[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(r) + " |" for r in padded[1:]]
    return "\n".join([header, sep, *body])


def format_document(
    doc: DocumentResult,
    output_format: str = "md",
    *,
    strip_headers_footers: bool = True,
    strip_page_numbers: bool = True,
    include_page_markers: bool = True,
) -> str:
    """Format a DocumentResult into Markdown (.md), plain text (.txt), or JSON (.json)."""
    fmt = output_format.lower().lstrip(".")
    repeated = (
        detect_repeated_headers_footers([p.text for p in doc.pages])
        if strip_headers_footers
        else set()
    )

    if fmt == "json":
        payload = doc.to_dict(include_page_text=True)
        payload["generated_at"] = datetime.now(timezone.utc).isoformat()
        for page_dict, page_obj in zip(payload["pages"], doc.pages):
            page_dict["cleaned_text"] = clean_page_text(
                page_obj.text,
                strip_headers_footers=strip_headers_footers,
                strip_page_numbers=strip_page_numbers,
                repeated_lines=repeated,
                markdown=False,
            )
        return json.dumps(payload, indent=2, ensure_ascii=False)

    if fmt == "txt":
        parts: list[str] = []
        for p in doc.pages:
            cleaned = clean_page_text(
                p.text,
                strip_headers_footers=strip_headers_footers,
                strip_page_numbers=strip_page_numbers,
                repeated_lines=repeated,
                markdown=False,
            )
            if include_page_markers:
                flag = f" [OCR {p.ocr_confidence:.1f}%]" if p.method == "ocr" and p.ocr_confidence is not None else f" [{p.method.upper()}]"
                parts.append(f"===== Page {p.page_number}{flag} =====\n{cleaned}")
            else:
                parts.append(cleaned)
        return "\n\n".join(parts).strip() + "\n"

    # Default: Markdown
    title = doc.metadata.get("title") or Path(doc.file_name).stem
    lines = [
        f"# {title}",
        "",
        f"> Source: `{doc.file_name}` | Pages: {doc.total_pages} "
        f"(Digital: {doc.digital_pages}, OCR: {doc.ocr_pages}, Failed: {doc.failed_pages})",
        "",
    ]
    for p in doc.pages:
        cleaned = clean_page_text(
            p.text,
            strip_headers_footers=strip_headers_footers,
            strip_page_numbers=strip_page_numbers,
            repeated_lines=repeated,
            markdown=True,
        )
        if include_page_markers:
            ocr_note = ""
            if p.method == "ocr":
                conf_str = f"{p.ocr_confidence:.1f}%" if p.ocr_confidence is not None else "n/a"
                ocr_note = f" | OCR ({p.ocr_engine or 'unknown'}, conf: {conf_str})"
                if p.low_confidence:
                    ocr_note += " [LOW CONFIDENCE]"
            lines.append(f"<!-- Page {p.page_number}{ocr_note} -->")
            lines.append("")
        lines.append(cleaned if cleaned else "*[No text extracted on this page]*")
        lines.append("")
        if include_page_markers:
            lines.append("---")
            lines.append("")

    return "\n".join(lines).strip() + "\n"


def write_excel_output(
    doc: DocumentResult,
    out_path: Path,
    *,
    strip_headers_footers: bool = True,
    strip_page_numbers: bool = True,
    include_page_markers: bool = True,  # kept for signature symmetry
) -> Path:
    """Write extracted document data to a formatted Excel (.xlsx) workbook."""
    del include_page_markers
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    repeated = (
        detect_repeated_headers_footers([p.text for p in doc.pages])
        if strip_headers_footers
        else set()
    )

    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    warn_fill = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")

    # Summary sheet
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.append(["Field", "Value"])
    for cell in ws_sum[1]:
        cell.fill = header_fill
        cell.font = header_font
    summary_rows = [
        ("Source File", doc.file_name),
        ("Total Pages", doc.total_pages),
        ("Digital Pages", doc.digital_pages),
        ("OCR Pages", doc.ocr_pages),
        ("Failed Pages", doc.failed_pages),
        ("Low-Confidence OCR Pages", len(doc.low_confidence_pages)),
        ("Errors", "; ".join(doc.errors) if doc.errors else "None"),
    ]
    for label, value in summary_rows:
        ws_sum.append([label, value])
    ws_sum.column_dimensions["A"].width = 28
    ws_sum.column_dimensions["B"].width = 60

    # Pages sheet
    ws = wb.create_sheet(title="Pages")
    headers = [
        "Page",
        "Method",
        "Char Count",
        "Char Density",
        "OCR Engine",
        "OCR Confidence %",
        "Low Confidence",
        "Warnings",
        "Extracted Text",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center")

    for p in doc.pages:
        cleaned = clean_page_text(
            p.text,
            strip_headers_footers=strip_headers_footers,
            strip_page_numbers=strip_page_numbers,
            repeated_lines=repeated,
            markdown=False,
        )
        ws.append(
            [
                p.page_number,
                p.method,
                p.char_count,
                p.char_density,
                p.ocr_engine or "",
                p.ocr_confidence if p.ocr_confidence is not None else "",
                "YES" if p.low_confidence else "NO",
                "; ".join(p.warnings) if p.warnings else (p.error or ""),
                cleaned,
            ]
        )
        row_idx = ws.max_row
        ws.cell(row=row_idx, column=9).alignment = Alignment(wrap_text=True, vertical="top")
        if p.low_confidence or p.error:
            ws.cell(row=row_idx, column=7).fill = warn_fill

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:I{ws.max_row}"
    widths = {"A": 8, "B": 11, "C": 12, "D": 13, "E": 13, "F": 17, "G": 15, "H": 32, "I": 85}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width

    wb.save(str(out_path))
    return out_path


def write_document_output(
    doc: DocumentResult,
    output_dir: str | Path,
    output_format: str = "md",
    **format_kwargs: object,
) -> Path:
    """Write formatted extraction output to disk and return the created file path."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = output_format.lower().lstrip(".")
    out_path = out_dir / f"{Path(doc.file_name).stem}.{ext}"
    if ext == "xlsx":
        return write_excel_output(doc, out_path, **format_kwargs)  # type: ignore[arg-type]
    content = format_document(doc, output_format=ext, **format_kwargs)  # type: ignore[arg-type]
    out_path.write_text(content, encoding="utf-8")
    return out_path


def write_manifest(
    docs: list[DocumentResult],
    output_files: list[Path],
    output_dir: str | Path,
) -> Path:
    """Write a manifest.json summarizing all extracted documents and OCR warnings."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.json"
    entries = []
    for doc, out_file in zip(docs, output_files):
        entries.append(
            {
                "source_file": doc.file_name,
                "output_file": out_file.name,
                "total_pages": doc.total_pages,
                "digital_pages": doc.digital_pages,
                "ocr_pages": doc.ocr_pages,
                "failed_pages": doc.failed_pages,
                "low_confidence_count": len(doc.low_confidence_pages),
                "low_confidence_pages": doc.low_confidence_pages,
                "errors": doc.errors,
            }
        )
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_documents": len(entries),
        "documents": entries,
    }
    manifest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_path
