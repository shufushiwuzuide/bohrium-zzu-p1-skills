#!/usr/bin/env python3
"""Use the platform's own PDF tools when they exist, and say which one worked.

The challenge's resource list declares the tools the evaluation image provides:

    pdf-text-tool, pdf-render-tool, ocr-tool, latex-compiler, office-renderer,
    browser-automation, font-discovery, scientific-python, official-deepseek-harness

`doc_parse.read_pdf_pages` only knew PyMuPDF → pypdf → `pdftotext`. If the image ships
`pdf-text-tool` but not PyMuPDF, the old chain would fall to `pdftotext` and lose every
coordinate — which disables column detection and silently degrades 排得对.

This module probes for the declared tools and uses one only after its output proves usable.
It never assumes a flag syntax: a candidate invocation is accepted when it exits 0 **and**
returns text, and the accepted form is recorded so the run can be reproduced. If no platform
tool works, the caller falls back to the library chain unchanged.

Stdlib only; no network.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

PAGE_BREAK = "\f"
PROBE_TIMEOUT = 120

# Invocation shapes worth trying, in order. Each is a template where {pdf} is the input and
# {out} a directory for rendered pages. A shape is used only if it produces usable output.
TEXT_SHAPES = [
    ["{pdf}"],
    ["--input", "{pdf}"],
    ["text", "{pdf}"],
    ["-o", "-", "{pdf}"],
]
RENDER_SHAPES = [
    ["{pdf}", "{out}"],
    ["--input", "{pdf}", "--outdir", "{out}"],
    ["-o", "{out}", "{pdf}"],
]
OCR_SHAPES = [
    ["{img}"],
    ["--input", "{img}"],
    ["image", "{img}"],
]


def find_tool(*names: str) -> str | None:
    """Return the executable path for the first declared tool present on PATH."""
    for name in names:
        for candidate in (name, name.replace("-", "_"), name + ".exe"):
            found = shutil.which(candidate)
            if found:
                return found
    return None


def _run(cmd: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=PROBE_TIMEOUT)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def _looks_like_help(text: str) -> bool:
    head = (text or "")[:400].lower()
    return "usage" in head and ("--help" in head or "options" in head)


def _usable_text(text: str, source_bytes: int) -> bool:
    """A real extraction returns characters, and not the tool's own help page."""
    stripped = text.strip()
    if len(stripped) < 20 or _looks_like_help(stripped):
        return False
    return len(stripped.encode("utf-8")) <= max(4_000_000, source_bytes * 40)


def extract_text(path: Path) -> tuple[list[list[dict]], str] | None:
    """Try `pdf-text-tool`; return (pages, method) or None.

    Coordinates are not available from a plain text tool, so blocks are page-scoped lines and
    the caller must treat the layout as single-column. That limitation is recorded in the
    method string rather than hidden.
    """
    exe = find_tool("pdf-text-tool")
    if not exe:
        return None
    size = path.stat().st_size if path.exists() else 0
    for shape in TEXT_SHAPES:
        cmd = [exe] + [part.replace("{pdf}", str(path)) for part in shape]
        code, out, err = _run(cmd)
        candidate = out or err
        if code != 0 or not _usable_text(candidate, size):
            continue
        pages: list[list[dict]] = []
        for page_no, page_text in enumerate(candidate.split(PAGE_BREAK), start=1):
            blocks = [{"text": line.strip(), "x0": 0.0, "y0": float(i), "x1": 0.0, "y1": float(i + 1)}
                      for i, line in enumerate(page_text.splitlines()) if line.strip()]
            pages.append(blocks)
        if pages and sum(len(p) for p in pages):
            return pages, (f"pdf-text-tool ({' '.join(shape).replace('{pdf}', '<pdf>')}); "
                           "no coordinates: column detection disabled")
    return None


def render_pages(path: Path, outdir: Path, dpi: int = 300) -> tuple[list[Path], str] | None:
    """Render pages to images with `pdf-render-tool`, for the OCR path or a visual check."""
    exe = find_tool("pdf-render-tool")
    if not exe:
        return None
    outdir.mkdir(parents=True, exist_ok=True)
    for shape in RENDER_SHAPES:
        cmd = [exe] + [part.replace("{pdf}", str(path)).replace("{out}", str(outdir)) for part in shape]
        code, _out, _err = _run(cmd)
        if code != 0:
            continue
        images = sorted(p for p in outdir.iterdir()
                        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".tif", ".tiff"})
        if images:
            return images, f"pdf-render-tool ({' '.join(shape).replace('{pdf}', '<pdf>')})"
    return None


def ocr_image(image: Path) -> tuple[str, str] | None:
    """OCR one page image with `ocr-tool`; returns (text, method) or None."""
    exe = find_tool("ocr-tool")
    if not exe:
        return None
    for shape in OCR_SHAPES:
        cmd = [exe] + [part.replace("{img}", str(image)) for part in shape]
        code, out, err = _run(cmd)
        text = out or err
        if code == 0 and _usable_text(text, image.stat().st_size if image.exists() else 0):
            return text, f"ocr-tool ({' '.join(shape).replace('{img}', '<image>')})"
    return None


def ocr_document(path: Path, workdir: Path) -> tuple[list[list[dict]], str] | None:
    """Render then OCR, for a page with no text layer. Marks the result as OCR output."""
    rendered = render_pages(path, workdir / "pages")
    if not rendered:
        return None
    images, render_method = rendered
    pages: list[list[dict]] = []
    used = ""
    for image in images:
        result = ocr_image(image)
        if not result:
            return None
        text, used = result
        blocks = [{"text": line.strip(), "x0": 0.0, "y0": float(i), "x1": 0.0, "y1": float(i + 1)}
                  for i, line in enumerate(text.splitlines()) if line.strip()]
        pages.append(blocks)
    if not any(pages):
        return None
    return pages, f"{render_method} then {used}; OCR text, not the author's exact wording"


def describe_environment() -> dict:
    """Which declared tools are actually present, for `result.json` and the run log."""
    declared = ["pdf-text-tool", "pdf-render-tool", "ocr-tool", "latex-compiler",
                "office-renderer", "browser-automation", "font-discovery", "scientific-python"]
    return {name: bool(find_tool(name)) for name in declared}


def library_status() -> dict:
    """Record which Python PDF libraries the image has, so a failure is diagnosable."""
    status = {}
    for module in ("pymupdf", "fitz", "pypdf", "pdfplumber"):
        try:
            __import__(module)
            status[module] = True
        except ImportError:
            status[module] = False
    status["pdftotext"] = bool(shutil.which("pdftotext"))
    return status


if __name__ == "__main__":
    print(json.dumps({"tools": describe_environment(), "libraries": library_status()},
                     ensure_ascii=False, indent=2))