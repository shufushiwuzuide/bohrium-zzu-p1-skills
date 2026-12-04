# Items for a human to confirm

1 change(s) carry no recorded basis, so the wording must be checked by the author before the file is used:

| file:line | kind | value | status | was |
| --- | --- | --- | --- | --- |
| `main-edited.tex:42` | number | `0.88` | added | — |

## Recorded uncertainties

- compile: unavailable
- no TeX engine and no platform compiler were found; see probes for the manifest paths and PATH entries that were checked
- engine search: looked for a resources manifest (resources.yaml, resources.yml, resources.yaml, resources.yaml); PATH latexmk=no, xelatex=no, lualatex=no, pdflatex=no, tectonic=no; wrappers latex-compiler=no, latex_compiler=no, latexcompile=no, latex-compile=no, latex compiler=no, tex-compiler=no
- No \section containing 'method'
- No \section containing 'result'

## Open findings that need a decision

| severity | where | code | message |
| --- | --- | --- | --- |
| warning | `method` | `missing_section` | No \section containing 'method' |
| warning | `result` | `missing_section` | No \section containing 'result' |
| warning | `main-edited.tex:42` | `claim_without_basis` | Number '0.88' is added but no basis is recorded; a correction must say what it was corrected to, an addition must say where the value comes from |
