"""OCR engine abstraction with auto-detection and actionable setup instructions."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class OCRStatus:
    """Availability report for configured OCR backends."""

    tesseract_available: bool
    tesseract_path: str | None
    rapidocr_available: bool
    active_engine: str | None
    message: str


def find_tesseract_binary(configured_path: str = "") -> str | None:
    """Locate the Tesseract executable across PATH and common Windows install paths."""
    candidates: list[str] = []
    if configured_path:
        candidates.append(configured_path)
    env_cmd = os.environ.get("TESSERACT_CMD", "").strip()
    if env_cmd:
        candidates.append(env_cmd)

    on_path = shutil.which("tesseract")
    if on_path:
        candidates.append(on_path)

    # Common Windows installation paths
    candidates.extend(
        [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            str(Path.home() / "AppData" / "Local" / "Programs" / "Tesseract-OCR" / "tesseract.exe"),
        ]
    )

    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def _is_rapidocr_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401

        return True
    except ImportError:
        return False


def _is_pytesseract_available() -> bool:
    try:
        import pytesseract  # noqa: F401

        return True
    except ImportError:
        return False


def detect_ocr_status(preferred_engine: str = "auto", tesseract_cmd: str = "") -> OCRStatus:
    """Check which OCR engines are installed and usable."""
    tess_bin = find_tesseract_binary(tesseract_cmd)
    tess_ok = bool(tess_bin and _is_pytesseract_available())
    rapid_ok = _is_rapidocr_available()

    active: str | None = None
    if preferred_engine == "tesseract":
        active = "tesseract" if tess_ok else None
    elif preferred_engine == "rapidocr":
        active = "rapidocr" if rapid_ok else None
    else:  # auto
        if tess_ok:
            active = "tesseract"
        elif rapid_ok:
            active = "rapidocr"

    if active == "tesseract":
        msg = f"OCR ready: Tesseract ({tess_bin})"
    elif active == "rapidocr":
        msg = "OCR ready: RapidOCR (ONNX Runtime, bundled pure-Python backend)"
    else:
        msg = get_ocr_setup_instructions(preferred_engine)

    return OCRStatus(
        tesseract_available=tess_ok,
        tesseract_path=tess_bin,
        rapidocr_available=rapid_ok,
        active_engine=active,
        message=msg,
    )


def get_ocr_setup_instructions(preferred_engine: str = "auto") -> str:
    """Return clear, actionable instructions for enabling OCR."""
    lines = [
        f"No usable OCR engine found (requested: '{preferred_engine}').",
        "Install one of the following:",
        "  1. Tesseract OCR (recommended for desktop):",
        "     - Windows: Download from https://github.com/UB-Mannheim/tesseract/wiki",
        "       and add C:\\Program Files\\Tesseract-OCR to PATH (or set TESSERACT_CMD).",
        "     - Linux:   sudo apt-get install tesseract-ocr",
        "     - macOS:   brew install tesseract",
        "     - Python:  pip install pytesseract",
        "  2. RapidOCR (no system binary required):",
        "     - Python:  pip install rapidocr-onnxruntime onnxruntime",
    ]
    return "\n".join(lines)


class OCREngine:
    """Runs OCR on PIL Images and returns (text, avg_confidence_0_to_100, engine_name)."""

    def __init__(
        self,
        preferred_engine: str = "auto",
        language: str = "eng",
        tesseract_cmd: str = "",
    ) -> None:
        self.preferred_engine = preferred_engine
        self.language = language
        self.tesseract_cmd = tesseract_cmd
        self.status = detect_ocr_status(preferred_engine, tesseract_cmd)
        self._rapid_instance: Any = None

    def is_available(self) -> bool:
        return self.status.active_engine is not None

    def run_ocr(self, image: Any) -> tuple[str, float | None, str]:
        """Run OCR on a PIL.Image object.

        Returns:
            (extracted_text, mean_confidence_0_100, engine_name)
        """
        engine = self.status.active_engine
        if not engine:
            raise RuntimeError(self.status.message)

        if engine == "tesseract":
            return self._run_tesseract(image)
        if engine == "rapidocr":
            return self._run_rapidocr(image)
        raise RuntimeError(f"Unsupported OCR engine: {engine}")

    def _run_tesseract(self, image: Any) -> tuple[str, float | None, str]:
        import pytesseract

        if self.status.tesseract_path:
            pytesseract.pytesseract.tesseract_cmd = self.status.tesseract_path

        # Convert to grayscale for cleaner OCR
        img = image.convert("L") if hasattr(image, "convert") else image
        data = pytesseract.image_to_data(
            img,
            lang=self.language,
            output_type=pytesseract.Output.DICT,
        )
        lines: dict[tuple[int, int, int], list[str]] = {}
        confidences: list[float] = []

        n = len(data.get("text", []))
        for i in range(n):
            word = str(data["text"][i]).strip()
            if not word:
                continue
            try:
                conf = float(data["conf"][i])
            except (ValueError, TypeError):
                conf = -1.0
            if conf >= 0:
                confidences.append(conf)
            key = (
                int(data["block_num"][i]),
                int(data["par_num"][i]),
                int(data["line_num"][i]),
            )
            lines.setdefault(key, []).append(word)

        text = "\n".join(" ".join(words) for _, words in sorted(lines.items()))
        avg_conf = round(sum(confidences) / len(confidences), 2) if confidences else None
        return text, avg_conf, "tesseract"

    def _run_rapidocr(self, image: Any) -> tuple[str, float | None, str]:
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR

        if self._rapid_instance is None:
            self._rapid_instance = RapidOCR()

        arr = np.array(image.convert("RGB"))
        result, _ = self._rapid_instance(arr)
        if not result:
            return "", 0.0, "rapidocr"

        # Sort roughly top-to-bottom, left-to-right
        lines_out: list[str] = []
        confidences: list[float] = []
        for item in result:
            if len(item) >= 3:
                txt = str(item[1]).strip()
                try:
                    score = float(item[2]) * 100.0
                except (ValueError, TypeError):
                    score = 0.0
                if txt:
                    lines_out.append(txt)
                    confidences.append(score)

        avg_conf = round(sum(confidences) / len(confidences), 2) if confidences else None
        return "\n".join(lines_out), avg_conf, "rapidocr"
