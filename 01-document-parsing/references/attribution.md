# Attribution — rules adopted from open-source work

This skill's code is original. Several *rules* are not invented here; this file records
which, so the provenance is auditable.

## document-processing

- Source: `neuromechanist/research-skills`, plugin skill `document-processing`
  (`references/pdf-tools.md`, `references/ocr-configuration.md`)
- What was taken: **rules and settings only** —
  - the extractor preference order (PyMuPDF for layout → pdfplumber for tables → pypdf →
    `pdftotext`), and the fact that only PyMuPDF returns per-block coordinates;
  - Tesseract guidance: `--psm 4` for a column, `--psm 3` joins columns, `--psm 7` for a
    caption, `--psm 11` for sparse text; `--oem 1` on clean scans;
  - preprocessing order (grayscale → contrast → sharpen → binarise → upscale → deskew) and
    the 300 dpi working resolution, PNG over JPEG.
- What was **not** taken: no code, no wording, no dependency. `scripts/layout.py` and
  `scripts/doc_parse.py` are independent stdlib implementations.
- Where it lands: `references/ocr-notes.md` (documented procedure), and the extractor chain
  already present in `doc_parse.read_pdf_pages`.

## Why re-implement

The evaluation image runs offline with a pinned Python and no third-party packages. Adding
`pdfplumber`, `pytesseract` or a MinerU/Mistral API key would make the skill fail at the first
import, and copying another project's code into this submission would misstate its licence.

## What this skill adds beyond upstream

Upstream documents *how to call* a parser. The failures this challenge scores are in the
layout reasoning after the call — column bands, spanning barriers, running heads, continuation
across a column break — and none of the adopted material addresses them. These modules are
this submission's own work:

| Module | Rule | Why upstream guidance is not enough |
| --- | --- | --- |
| `layout.py` | column detection by gap + population, on narrow blocks only | `pdftotext -layout` keeps horizontal spacing but not column semantics |
| `layout.py` | spanning block as an order barrier | a page-wide title or full-width caption otherwise lands after a whole column |
| `layout.py` | running head removal with a two-pass repeat count | a per-page heuristic deletes the real title on page 1 |
| `layout.py` | `unreadable` vs `sparse` page status | “no text” and “a figure with no words” are different failures |
| `tabledetect.py` | `rowspan`/`colspan` from PyMuPDF cell rectangles | a whitespace grid cannot tell a merged cell from a blank one |
| `tabledetect.py` | header detection from rule weight, bold text, label/number split | no upstream rule for when a first row *is* a header, and guessing is worse than `header not detected` |
| `mathrecover.py` | scripts from span flags and baseline shift; Symbol-font map; equation number split | text extraction flattens `mc²` to `mc2`; recovering it needs the span geometry upstream never mentions |
| `tools.py` | probe the declared platform tools, accept an invocation only on usable output | upstream lists tool names, not how to fall back when one is absent |

## Other standard practice used here

- **PyMuPDF `find_tables()`** is a documented library API; the span inference built on top of its
  cell rectangles is this submission's own.
- **Symbol-font mapping** (ASCII code → Greek letter) follows the well-known Adobe Symbol
  encoding; the table here covers the characters that would otherwise be silently wrong.

Nothing here reproduces another project's corpus, answer key or case output.