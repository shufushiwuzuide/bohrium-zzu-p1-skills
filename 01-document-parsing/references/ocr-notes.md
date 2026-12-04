# OCR notes for scanned pages

Only used when `doc_parse.py` reports `status: unreadable` for a page. The rules below are
adopted from the open-source `document-processing` skill
(`neuromechanist/research-skills`, `references/ocr-configuration.md` and
`references/pdf-tools.md`); the choice of tool and the code here are this submission's.

## Tool order

| Situation | Tool | Why |
| --- | --- | --- |
| native PDF with a text layer | PyMuPDF `get_text("blocks")` | keeps per-block coordinates, which the column model needs |
| no PyMuPDF | pypdf, then `pdftotext -layout` | coordinates are lost, so `layout` reports `mode: single` and says so |
| table-heavy page | `pdfplumber.extract_tables()` if available | cell boundaries rather than whitespace runs |
| scanned page | render then OCR (below) | there is no text layer to read |

## Rendering and OCR

```bash
# 300 dpi is the working resolution for body text; 400 for small superscripts
pdftoppm -png -r 300 -f 7 -l 7 input.pdf page
tesseract page-07.png out -l eng+chi_sim --psm 4 --oem 1
```

- `--psm 4` ("single column of variable-size text") is right for a paper column;
  `--psm 3` (default) treats the page as one block and joins columns;
  `--psm 7` for a single caption or header line, `--psm 11` for sparse forms.
- `--oem 1` (LSTM only) is more accurate on clean scans; leave it at default on noisy scans.
- Preprocess before OCR: grayscale, contrast ×2, sharpen, binarise at 128, upscale to at least
  300 dpi, deskew. Each step must be recorded, because preprocessing changes the text.
- Use PNG, not JPEG: compression artefacts cost accuracy on small type.

## What must be reported

1. The page range OCR was run on, and the tool and its version.
2. Every character-level doubt: mark it as `da:turn uncertain` in the block text or list the
   page in `uncertainties`. Do not silently "fix" an OCR error into a plausible word.
3. That OCR text is **not** the author's exact wording: quote it as OCR output, and give the
   page number so a reader can check the scan.

A page that is a figure with no text at all is `status: sparse`, not `unreadable` — it has
content, just no words, and the figure itself belongs to the figure list, not the body text.