# Layout and the two versions

## Shared rules

- One style file or stylesheet, used by both versions. Fonts, colors, and spacing change in one place.
- Single column, selectable text, links on nouns rather than bare URLs except in the contact line.
- Paper size by the JD's location: US Letter for the US and Canada, A4 elsewhere. Both versions use the same size.
- Contact line: email, GitHub, website, optionally LinkedIn and location or time zone. No phone number or address unless the user asks.
- Build LaTeX with XeLaTeX (`latexmk -xelatex`) so system fonts work. For Markdown sources, keep the user's renderer.

## Two-page version

- Body text 11 to 12 pt. Margins 1.6 to 1.9 cm.
- From page two on, a running header with the name and website and a page number. Page one has none.
- Every relevant role gets bullets. Projects, research, and speaking get their own sections.
- Page two must be at least half full. If it is not, move a section up or cut to one page instead of padding.

## One-page version

Cut from the two-page version in this order, and stop as soon as it fits:

1. Earlier roles become one line of prose each, then a single "Earlier roles" line.
2. Projects and research keep the three entries that match the requirements matrix best, one line each.
3. Bullets per role drop to the top two or three by matrix fit.
4. Speaking and education collapse into one line each.
5. Body text down to 10.5 pt and margins down to 1.4 cm. Do not go smaller.

Never cut the positioning line, the summary's proof, or an open-source growth line for a role that stays.

## Open-source growth line

Under each role or project with a `[[package]]` in the ledger, one muted line in small type:

> `@acme/sdk` npm downloads, 30 days: 12,400 (Mar 2023) to 3.1M (Jun 2025), 250×

`oss_growth.py` prints this line. Keep its dates. Do not round the multiple to a friendlier number.

## Checks

```bash
latexmk -xelatex -outdir=out cv-1p.tex cv-2p.tex
pdfinfo out/cv-1p.pdf | grep Pages          # Pages: 1
pdfinfo out/cv-2p.pdf | grep Pages          # Pages: 2
pdftoppm -png -r 80 out/cv-2p.pdf out/cv-2p # look at every page
pdftotext -layout out/cv-1p.pdf -           # text reads in order, no broken ligatures
```

The text extraction is what an applicant tracking system sees. Names, headings, dates, and links must survive it.

Without poppler, read the page count from the LaTeX log line `Output written on out/cv-2p.pdf (2 pages, ...)`, and extract text with pypdf:

```bash
uvx --with pypdf python -c "import sys, pypdf; print('\n'.join(p.extract_text() for p in pypdf.PdfReader(sys.argv[1]).pages))" out/cv-1p.pdf
```
