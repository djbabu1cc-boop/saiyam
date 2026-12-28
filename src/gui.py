"""Desktop GUI (tkinter/ttk) for Offline PDF Text & OCR Extractor."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from . import __app_name__, __version__
from .cli import collect_pdf_files
from .config import AppConfig
from .extractor import PDFExtractor
from .formatter import write_document_output, write_manifest
from .ocr import detect_ocr_status


class ExtractorGUI(tk.Tk):
    """Main desktop window (100% offline — no network code)."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"{__app_name__} v{__version__} (Offline)")
        self.geometry("940x640")
        self.minsize(780, 540)

        self.cfg = AppConfig.from_env_and_file()
        self._msg_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._busy = False

        # Tk variables
        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar(value=self.cfg.output_dir)
        self.format_var = tk.StringVar(value=self.cfg.output_format)
        self.enable_ocr_var = tk.BooleanVar(value=self.cfg.enable_ocr)
        self.dpi_var = tk.IntVar(value=self.cfg.ocr_dpi)
        self.ocr_engine_var = tk.StringVar(value=self.cfg.ocr_engine)
        self.low_conf_var = tk.DoubleVar(value=self.cfg.low_confidence_threshold)
        self.strip_hf_var = tk.BooleanVar(value=self.cfg.strip_headers_footers)
        self.strip_pn_var = tk.BooleanVar(value=self.cfg.strip_page_numbers)
        self.page_markers_var = tk.BooleanVar(value=self.cfg.include_page_markers)
        self.manifest_var = tk.BooleanVar(value=self.cfg.generate_manifest)

        self._build_ui()
        self._refresh_ocr_status()
        self.after(100, self._poll_queue)

    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 4}
        root = ttk.Frame(self, padding=10)
        root.pack(fill="both", expand=True)

        # Header / OCR status bar
        header = ttk.Frame(root)
        header.pack(fill="x", pady=(0, 6))
        ttk.Label(header, text=__app_name__, font=("Segoe UI", 14, "bold")).pack(side="left")
        ttk.Label(header, text="  •  100% Offline Mode", foreground="#1b7f37", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(6, 0))
        self.ocr_status_lbl = ttk.Label(header, text="Checking OCR...", foreground="#555555")
        self.ocr_status_lbl.pack(side="right")

        # Input / Output frame
        io_frame = ttk.LabelFrame(root, text="1. Input & Output", padding=8)
        io_frame.pack(fill="x", **pad)
        io_frame.columnconfigure(1, weight=1)

        ttk.Label(io_frame, text="PDF File or Folder:").grid(row=0, column=0, sticky="w")
        ttk.Entry(io_frame, textvariable=self.input_var).grid(row=0, column=1, sticky="ew", padx=6)
        btn_box = ttk.Frame(io_frame)
        btn_box.grid(row=0, column=2, sticky="e")
        ttk.Button(btn_box, text="Pick PDF", command=self._pick_pdf).pack(side="left", padx=(0, 4))
        ttk.Button(btn_box, text="Pick Folder", command=self._pick_folder).pack(side="left")

        ttk.Label(io_frame, text="Output Directory:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(io_frame, textvariable=self.output_var).grid(row=1, column=1, sticky="ew", padx=6, pady=(6, 0))
        ttk.Button(io_frame, text="Browse...", command=self._pick_output).grid(row=1, column=2, sticky="e", pady=(6, 0))

        # Options frame
        opt_frame = ttk.LabelFrame(root, text="2. Extraction & Formatting Options", padding=8)
        opt_frame.pack(fill="x", **pad)

        row1 = ttk.Frame(opt_frame)
        row1.pack(fill="x")
        ttk.Label(row1, text="Format:").pack(side="left")
        ttk.Combobox(row1, textvariable=self.format_var, values=["md", "txt", "json", "xlsx"], width=7, state="readonly").pack(side="left", padx=(4, 14))
        ttk.Checkbutton(row1, text="Enable OCR", variable=self.enable_ocr_var).pack(side="left", padx=(0, 14))
        ttk.Label(row1, text="OCR Engine:").pack(side="left")
        ttk.Combobox(row1, textvariable=self.ocr_engine_var, values=["auto", "tesseract", "rapidocr"], width=10, state="readonly").pack(side="left", padx=(4, 14))
        ttk.Label(row1, text="OCR DPI:").pack(side="left")
        ttk.Spinbox(row1, from_=150, to=600, increment=50, textvariable=self.dpi_var, width=6).pack(side="left", padx=(4, 14))
        ttk.Label(row1, text="Low-Conf %:").pack(side="left")
        ttk.Spinbox(row1, from_=10, to=95, increment=5, textvariable=self.low_conf_var, width=6).pack(side="left", padx=(4, 0))

        row2 = ttk.Frame(opt_frame)
        row2.pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(row2, text="Strip recurring headers/footers", variable=self.strip_hf_var).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(row2, text="Strip page numbers", variable=self.strip_pn_var).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(row2, text="Include page markers", variable=self.page_markers_var).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(row2, text="Generate manifest.json", variable=self.manifest_var).pack(side="left")

        # Action bar
        act_frame = ttk.Frame(root)
        act_frame.pack(fill="x", **pad)
        self.extract_btn = ttk.Button(act_frame, text="Extract PDFs", command=self._start_extraction)
        self.extract_btn.pack(side="left", padx=(0, 8))
        ttk.Button(act_frame, text="Check OCR Setup", command=self._show_ocr_setup).pack(side="right")

        # Progress bar
        prog_frame = ttk.Frame(root)
        prog_frame.pack(fill="x", **pad)
        self.progress = ttk.Progressbar(prog_frame, mode="determinate", maximum=100)
        self.progress.pack(fill="x")
        self.status_lbl = ttk.Label(prog_frame, text="Ready.")
        self.status_lbl.pack(anchor="w", pady=(2, 0))

        # Tabs: Live Log & Low-Confidence OCR Report
        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, **pad)

        log_tab = ttk.Frame(notebook, padding=4)
        notebook.add(log_tab, text="Live Log")
        self.log_text = scrolledtext.ScrolledText(log_tab, wrap="word", height=12, state="disabled", font=("Consolas", 9))
        self.log_text.pack(fill="both", expand=True)

        report_tab = ttk.Frame(notebook, padding=4)
        notebook.add(report_tab, text="Low-Confidence OCR Pages")
        cols = ("file", "page", "confidence", "reason")
        self.report_tree = ttk.Treeview(report_tab, columns=cols, show="headings", height=10)
        self.report_tree.heading("file", text="PDF File")
        self.report_tree.heading("page", text="Page")
        self.report_tree.heading("confidence", text="Confidence %")
        self.report_tree.heading("reason", text="Reason")
        self.report_tree.column("file", width=260)
        self.report_tree.column("page", width=65, anchor="center")
        self.report_tree.column("confidence", width=105, anchor="center")
        self.report_tree.column("reason", width=400)
        self.report_tree.pack(fill="both", expand=True)

    def _pick_pdf(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")])
        if path:
            self.input_var.set(path)

    def _pick_folder(self) -> None:
        path = filedialog.askdirectory()
        if path:
            self.input_var.set(path)

    def _pick_output(self) -> None:
        path = filedialog.askdirectory()
        if path:
            self.output_var.set(path)

    def _refresh_ocr_status(self) -> None:
        status = detect_ocr_status(self.ocr_engine_var.get(), self.cfg.tesseract_cmd)
        color = "#1b7f37" if status.active_engine else "#b42318"
        self.ocr_status_lbl.configure(text=status.message.splitlines()[0], foreground=color)

    def _show_ocr_setup(self) -> None:
        status = detect_ocr_status(self.ocr_engine_var.get(), self.cfg.tesseract_cmd)
        self._refresh_ocr_status()
        messagebox.showinfo("OCR Setup Status", status.message)

    def _log(self, text: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.extract_btn.configure(state="disabled" if busy else "normal")

    def _start_extraction(self) -> None:
        if self._busy:
            return
        raw_in = self.input_var.get().strip()
        if not raw_in:
            messagebox.showwarning("Missing Input", "Please select a PDF file or folder.")
            return
        pdfs = collect_pdf_files(Path(raw_in))
        if not pdfs:
            messagebox.showwarning("No PDFs Found", f"No .pdf files found in:\n{raw_in}")
            return

        for row in self.report_tree.get_children():
            self.report_tree.delete(row)

        self._set_busy(True)
        self.progress["value"] = 0
        threading.Thread(target=self._worker_extract, args=(pdfs,), daemon=True).start()

    def _worker_extract(self, pdfs: list[Path]) -> None:
        out_dir = Path(self.output_var.get().strip() or "extracted_output")
        fmt = self.format_var.get()
        extractor = PDFExtractor(
            min_digital_chars=self.cfg.min_digital_chars,
            min_char_density=self.cfg.min_char_density,
            enable_ocr=self.enable_ocr_var.get(),
            ocr_dpi=int(self.dpi_var.get()),
            ocr_engine=self.ocr_engine_var.get(),
            ocr_language=self.cfg.ocr_language,
            low_confidence_threshold=float(self.low_conf_var.get()),
            tesseract_cmd=self.cfg.tesseract_cmd,
        )
        docs = []
        out_files: list[Path] = []
        total_pdfs = len(pdfs)

        try:
            for i, pdf in enumerate(pdfs, start=1):
                self._msg_queue.put(("log", f"[{i}/{total_pdfs}] Extracting {pdf.name} ..."))

                def on_prog(cur: int, tot: int, msg: str, idx: int = i) -> None:
                    overall = ((idx - 1) + (cur / max(tot, 1))) / total_pdfs * 100.0
                    self._msg_queue.put(("progress", (overall, msg)))

                doc = extractor.extract(pdf, progress_cb=on_prog)
                docs.append(doc)
                for err in doc.errors:
                    self._msg_queue.put(("log", f"  WARNING: {err}"))
                for lc in doc.low_confidence_pages:
                    self._msg_queue.put(("low_conf", lc))

                out_file = write_document_output(
                    doc,
                    out_dir,
                    output_format=fmt,
                    strip_headers_footers=self.strip_hf_var.get(),
                    strip_page_numbers=self.strip_pn_var.get(),
                    include_page_markers=self.page_markers_var.get(),
                )
                out_files.append(out_file)
                self._msg_queue.put(
                    (
                        "log",
                        f"  -> Wrote {out_file} "
                        f"(digital={doc.digital_pages}, ocr={doc.ocr_pages}, failed={doc.failed_pages})",
                    )
                )

            if self.manifest_var.get():
                mf = write_manifest(docs, out_files, out_dir)
                out_files.append(mf)
                self._msg_queue.put(("log", f"  -> Wrote manifest: {mf}"))

            self._msg_queue.put(("extract_done", out_files))
        except Exception as exc:
            self._msg_queue.put(("error", f"Extraction failed: {exc}"))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._msg_queue.get_nowait()
                if kind == "log":
                    self._log(str(payload))
                elif kind == "progress":
                    pct, msg = payload  # type: ignore[misc]
                    self.progress["value"] = pct
                    self.status_lbl.configure(text=str(msg))
                elif kind == "low_conf":
                    lc = payload  # type: ignore[assignment]
                    self.report_tree.insert(
                        "",
                        "end",
                        values=(lc["file"], lc["page"], f"{lc['confidence']:.1f}%", lc["reason"]),
                    )
                elif kind == "extract_done":
                    files = list(payload)  # type: ignore[arg-type]
                    self.progress["value"] = 100
                    self.status_lbl.configure(text=f"Done. Generated {len(files)} file(s).")
                    self._set_busy(False)
                elif kind == "error":
                    self._log(f"ERROR: {payload}")
                    self.status_lbl.configure(text="Error occurred. See log.")
                    self._set_busy(False)
                    messagebox.showerror("Error", str(payload))
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)


def launch_gui() -> None:
    app = ExtractorGUI()
    app.mainloop()
