#!/bin/sh
# Reproduce the build exactly as recorded.
set -e
cd "$(dirname "$0")"
pdflatex main-edited.tex
bibtex main-edited
pdflatex main-edited.tex
pdflatex main-edited.tex
echo 'built main-edited.pdf'
